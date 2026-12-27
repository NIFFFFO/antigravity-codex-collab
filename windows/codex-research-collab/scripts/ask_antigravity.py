"""Codex to Antigravity. One text-only review via the signed local CLI."""
import argparse
import shutil
import re
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

BASE = Path(os.environ["LOCALAPPDATA"]) / "CodexResearchCollab" / "bidirectional"
preferences = runpy.run_path(str(Path(__file__).with_name("preferences.py")))
mode = runpy.run_path(str(Path(__file__).with_name("collab_switch.py")))["mode"]
public = runpy.run_path(str(Path(__file__).with_name("privacy.py")))["public"]
SETTINGS = {"toolPermission": "strict", "useG1Credits": False}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def guard():
    require(not os.getenv("CODEX_COLLAB_WORKER"), "nested_dispatch")
    require(mode() in ("reverse", "both"), "reverse_disabled")
    require(not any(os.getenv(k) for k in (
        "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS",
        "GOOGLE_GENAI_USE_VERTEXAI", "ANTIGRAVITY_API_KEY")), "billing_risk")


def verify_cli():
    """Check Google Authenticode before using an installed CLI."""
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    check = """$ErrorActionPreference='Stop'
    $sig=Get-AuthenticodeSignature -LiteralPath $env:COLLAB_AGY
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.GetNameInfo('SimpleName',$false) -ne 'Google LLC') { exit 2 }
    """
    paths = [BASE / "agy.exe", Path.home() / ".local/bin/agy.exe"]
    found = shutil.which("agy.exe", path=os.environ.get("PATH", ""))
    if found:
        paths.append(Path(found))
    for path in paths:
        if not path.is_absolute() or not path.is_file() or path.resolve().drive.startswith("\\\\"):
            continue
        env = {k: v for k, v in os.environ.items() if k.lower() != "psmodulepath"}
        env["COLLAB_AGY"] = str(path.resolve())
        result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", check],
                                capture_output=True, timeout=30, env=env)
        if result.returncode == 0:
            cli = path.resolve()
            help_result = subprocess.run([str(cli), "--help"], capture_output=True,
                                         timeout=20, cwd=os.environ["SystemRoot"])
            flags = (b"--no-server", b"--agent", b"--settings", b"--mode", b"--disable-slash-commands",
                     b"--input-format", b"--output-format", b"--print-timeout", b"--model")
            require(help_result.returncode == 0 and all(
                flag in help_result.stdout + help_result.stderr for flag in flags), "unsupported_agy")
            return cli
    raise ValueError("signed_google_agy_not_found")


def call(cli, model, args, data=None):
    guard()
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "LOCALAPPDATA", "APPDATA", "USERPROFILE",
        "TEMP", "TMP", "PATH", "COMSPEC", "PATHEXT", "HOMEDRIVE", "HOMEPATH",
        "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "USERNAME", "PROGRAMDATA",
        "PROGRAMFILES", "PROGRAMFILES(X86)", "SYSTEMDRIVE", "USERDOMAIN"}}
    env["CODEX_COLLAB_WORKER"] = "1"
    cmd = [str(cli), "--no-server", "--settings", json.dumps(SETTINGS),
           "--mode", "plan", "--model", model, "--disable-slash-commands", *args]
    # Spawn one primary CLI session in a private workspace, not a second subagent.
    BASE.mkdir(parents=True, exist_ok=True)
    # Windows can retain a child working-directory handle after CLI exit.
    # A delayed cleanup must not discard a paid-for reply or trigger a retry.
    with tempfile.TemporaryDirectory(dir=BASE, prefix="text-", ignore_cleanup_errors=True) as folder:
        if data is not None:
            name = "collab-text-review"
            definition = Path(folder) / ".agents" / "agents" / (name + ".md")
            definition.parent.mkdir(parents=True)
            shutil.copyfile(Path(__file__).with_name("text-review.md"), definition)
            cmd[1:1] = ["--agent", name]
        proc = subprocess.run(cmd, cwd=folder, input=data or b"",
                              capture_output=True, timeout=210 if data else 50,
                              creationflags=subprocess.CREATE_NO_WINDOW, env=env)
    require(proc.returncode == 0, "cli_failed_" + (args[0] if args else "review"))
    return proc.stdout.decode("utf-8-sig")


def check_quota(info, model):
    family = model.split("-")[-2]
    label = re.compile(r"\bGemini " + re.escape(family) + r"\b", re.I)
    require(info["status"] == "SUCCESS", "usage_unavailable")
    groups = [g for g in info["command"]["data"]["groups"]
              if g["name"] == "Gemini Models" and label.search(g["description"])]
    require(len(groups) == 1, "unknown_plan")
    buckets = groups[0]["buckets"]
    require(len(buckets) == 2 and {b["id"] for b in buckets} ==
            {"gemini-5h", "gemini-weekly"}, "unknown_windows")
    for bucket in buckets:
        fraction = bucket["remaining_fraction"]
        require(type(fraction) in (int, float) and 0 < fraction <= 1, "quota_blocked")


def parse_result(output, report=None):
    results = []
    for line in output.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        require(event["event"] not in ("tool_call", "tool_use", "error"), "review_incomplete")
        if event["event"] == "init" and report is not None:
            init = event.get("init", {})
            if init.get("model"):
                require(init["model"] == report["model"], "unexpected_model")
                report["observed_model"] = init["model"]
            report["agent_confirmed"] = init.get("agent") == "collab-text-review"
        if event["event"] == "result":
            results.append(event["result"])
    require(len(results) == 1 and results[0]["status"] == "SUCCESS", "review_incomplete")
    text = results[0]["response"]
    require(isinstance(text, str) and text.strip(), "empty_reply")
    usage = results[0].get("usage")
    if report is not None and isinstance(usage, dict):
        report["usage"] = {k: usage[k] for k in ("input_tokens", "output_tokens",
                           "thinking_tokens", "cache_read_tokens", "total_tokens")
                           if type(usage.get(k)) is int}
    return public(text)


def review_ticket(root, path, kind):
    """Validate a read-only ticket and snapshot only explicitly listed UTF-8 inputs."""
    rules = runpy.run_path(str(Path(__file__).with_name("dispatch.py")))
    root = root.resolve(strict=True)
    require(root.is_dir() and root != root.parent and root != Path.home()
            and not root.drive.startswith(chr(92) * 2), "invalid_project")
    job = rules["ticket"](path.resolve(strict=True), root, kind, inspect=False)
    require(not job.get("skills"), "reverse_skills_not_supported")
    parts = [job["goal"], *job["checks"]]
    files = {}
    total = 0
    for name in job["context"]:
        require(all(part.casefold() not in {".agents", "agents.md", "gemini.md"}
                    for part in name.split("/")), "private_input")
        source = rules["safe_file"](root, name)
        total += source.stat().st_size
        require(total <= 65536, "invalid_input_size")
        content = source.read_bytes().decode("utf-8-sig")
        require(chr(0) not in content, "invalid_text")
        parts.extend([name, content])
        files[name] = content
    require(all(public(part) == part and not rules["SECRET"].search(part)
                for part in parts), "privacy_review_required")
    packet = {"objective": parts[0], "criteria": job["checks"]}
    if files:
        packet["files"] = files
    text = json.dumps(packet, ensure_ascii=False, separators=(",", ":"))
    require(len(text.encode()) <= 65536, "invalid_input_size")
    return job["id"], text, len(job["context"])


def dispatch(args):
    require(not os.getenv("CODEX_COLLAB_WORKER"), "nested_dispatch")
    model = preferences["load"]()["gemini"]
    report = dict(model=model, mode=mode(), access="text_only", worker_started=False)
    kind = getattr(args, "mode", "review")
    task = getattr(args, "task_file", None)
    root = getattr(args, "project_root", None)
    require(bool(task) == bool(root), "provide_project_and_task_together")
    report.update(task_mode=kind, effort=model.rsplit("-", 1)[1])
    if args.run or args.check_usage:
        guard()
        require(args.authorized and args.privacy_checked, "authorization_required")
    if task and not args.check_usage:
        job_id, text, count = review_ticket(root, task, kind)
        report.update(id=job_id, inputs=count)
    if not args.run and not args.check_usage:
        verify_cli()
        return dict(report, status="preview", billing="not_checked")
    if args.run and not task:
        text = sys.stdin.buffer.read(65537)
        require(0 < len(text) <= 65536, "invalid_input_size")
        text = text.decode("utf-8-sig").strip()
        require(text and public(text) == text, "privacy_review_required")
    cli = verify_cli()
    models = call(cli, model, ["models"])
    require(any(row.split()[:1] == [model] for row in models.splitlines()), "model_unavailable")
    check_quota(json.loads(call(cli, model, ["usage", "--json"])), model)
    if args.check_usage:
        return dict(report, status="usage_only", billing="included_available")
    role = "审查材料。" if kind == "review" else "独立分析研究材料。"
    prompt = ("只读，不用工具、不联网、不转派，不披露隐私。严格遵守目标的输出格式，"
              "只要求答案时不得附加说明。未指定格式时才简要" + role +
              "没有附文件时直接按题意回答。\n" + text)
    data = json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
    output = call(cli, model, ["--input-format", "stream-json", "--output-format", "stream-json",
                   "--print-timeout", "180s"], data.encode())
    report.update(status="received", worker_started=True, reply=parse_result(output, report))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("review", "research"), default="review")
    parser.add_argument("--project", dest="project_root", type=Path)
    parser.add_argument("--task", dest="task_file", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", action="store_true")
    action.add_argument("--check-usage", action="store_true")
    parser.add_argument("--authorized", action="store_true")
    parser.add_argument("--privacy-checked", action="store_true")
    try:
        print(json.dumps(dispatch(parser.parse_args()), ensure_ascii=False))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError) as exc:
        reason = str(exc) if type(exc) is ValueError else "invalid_or_unavailable_cli_response"
        print(json.dumps(dict(status="blocked", reason=reason, retry=False)))
        sys.exit(2)
