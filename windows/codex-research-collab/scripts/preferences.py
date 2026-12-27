"""Per-user defaults for new jobs only. Never store credentials here."""
import json
import os
from pathlib import Path
import re
import runpy
import uuid

FILE = Path(os.environ["LOCALAPPDATA"]) / "CodexResearchCollab" / "models.json"
DEFAULTS = {"codex": "auto", "effort": "medium", "gemini": "gemini-4-neon-high"}
EFFORTS = ("low", "medium", "high", "xhigh", "max")


def validate(options):
    if not isinstance(options, dict) or options.keys() != DEFAULTS.keys():
        raise ValueError("模型配置字段不正确")
    if not all(isinstance(v, str) for v in options.values()):
        raise ValueError("模型配置必须为字符串")
    if not re.fullmatch(r"auto|gpt-[a-z0-9][a-z0-9.-]{0,70}", options["codex"]):
        raise ValueError("请输入 auto 或有效的 GPT 模型 ID")
    if options["effort"] not in EFFORTS:
        raise ValueError("无效的 Codex 推理强度")
    if not re.fullmatch(r"gemini-(?:[0-9.]+-)?[a-z]+-(?:low|medium|high|xhigh)", options["gemini"]):
        raise ValueError("请输入含档位的 Gemini 模型 ID，如 gemini-4-neon-high")
    return options


def load():
    if not FILE.exists():
        return DEFAULTS.copy()
    return validate(json.loads(FILE.read_text(encoding="utf-8-sig")))


def save(options):
    validate(options)
    FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = FILE.with_suffix("." + uuid.uuid4().hex + ".tmp")
    with temp.open("x", encoding="utf-8") as out:
        json.dump(options, out, indent=2)
    os.replace(temp, FILE)


def codex_choices():
    # Only read the local model metadata. Never start a CLI when opening the UI.
    choices = {"auto": EFFORTS}
    cache = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "models_cache.json"
    try:
        policy = runpy.run_path(str(Path(__file__).with_name("model_policy.py")))
        rows = policy["catalog"](json.loads(cache.read_bytes())["models"], False)
        for name, row in rows.items():
            levels = tuple(e for e in EFFORTS if e in row["levels"])
            if (levels and row["visible"] and row["standard"]
                    and (name in policy["KNOWN"] or policy["rank"](name, rows))):
                choices[name] = levels
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        pass
    if len(choices) == 1:
        choices["gpt-6.3-astra"] = EFFORTS
    return choices
