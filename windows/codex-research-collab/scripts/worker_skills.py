"""Prepare a scoped skill catalog for a delegated Codex worker."""
import json
from pathlib import Path
import re
import stat


NAME = r"[a-z0-9]+(?:-[a-z0-9]+)*"
MENTION = re.compile(r"(?<![A-Za-z0-9_$\\])\$(" + NAME + r")(?![A-Za-z0-9_-])")


def regular(path: Path) -> bool:
    info = path.lstat()
    return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            and info.st_size <= 131072)


def catalog(secret):
    skills = {}
    for folder in (".agents", ".codex"):
        root = Path.home() / folder / "skills"
        if not root.is_dir() or root.resolve().drive.startswith("\\\\"):
            continue
        root = root.resolve()
        for entry in sorted(root.iterdir()):
            name = entry.name
            if not re.fullmatch(NAME, name) or name == "codex-research-collab":
                continue
            try:
                base = entry.resolve(strict=True)
                if base != entry:
                    continue
                path = base / "SKILL.md"
                if not regular(path):
                    continue
                body = path.read_text(encoding="utf-8-sig")
                header = body.split("\n---", 1)[0]
                if not re.search(rf"(?m)^name:[ \t]*['\"]?{re.escape(name)}['\"]?[ \t]*$", header):
                    continue
                if secret.search(body):
                    continue
                desc = re.search(r"(?m)^description:[ \t]*(.*(?:\n[ \t]+.*)*)", header)
                summary = " ".join(desc[1].split()).strip(">|- '\"") if desc else ""
                policy = base / "agents" / "openai.yaml"
                auto = True
                if policy.exists():
                    if policy.resolve() != policy or not regular(policy):
                        continue
                    auto = not re.search(r"allow_implicit_invocation\s*:\s*false\b",
                                         policy.read_text(encoding="utf-8-sig"), re.I)
                refs = base / "references"
                files = []
                if refs.is_dir() and refs.resolve() == refs:
                    files = sorted(f.name for f in refs.glob("*.md")
                                   if regular(f) and re.fullmatch(r"[\w.-]+\.md", f.name))
                if name in skills:
                    skills[name] = None  # Never guess which duplicate to use.
                else:
                    skills[name] = (folder, summary[:180], body, auto, files)
            except (OSError, RuntimeError, UnicodeError):
                continue
    return {k: v for k, v in skills.items() if v}


def prepare(obj, secret):
    requested = obj.get("skills", [])
    if not isinstance(requested, list) or not all(
        isinstance(x, str) and re.fullmatch(r"\$?" + NAME, x) for x in requested
    ):
        raise ValueError("skills must be a list of skill names")
    available = catalog(secret)
    names = [x.removeprefix("$") for x in requested]
    names.extend(n for n in MENTION.findall(obj["goal"]) if n in available or "-" in n)
    names = list(dict.fromkeys(names))
    if any(n not in available for n in names):
        raise ValueError("Explicit skill unavailable, unsafe, ambiguous or recursive")
    rows = []
    for name in names or sorted(available):
        folder, desc, body, auto, refs = available[name]
        if not names and not auto:
            continue
        row = dict(name=name, root=f"~/{folder}/skills/{name}")
        if refs:
            row["references"] = refs
        if names:
            row["instructions"] = body
        else:
            row["description"] = desc
        rows.append(row)
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
    if len(payload.encode()) > 196608:
        raise ValueError("Skill context too large, split this ticket")
    trigger = "manual" if names else "auto"
    rule = ("必须使用以下点名技能，正文已经附上，无需再读取正文：" +
            " ".join("$" + name for name in names) if names else
            "按工单目标与下列描述自动匹配技能，命中时先读取对应 root/SKILL.md，未命中不使用。")
    return dict(skill_mode=trigger, requested_skills=names,
                skill_candidates=[row["name"] for row in rows]), rule + "\n" + payload
