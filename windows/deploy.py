"""Local Windows deployment. Default action is a read-only plan. No model calls."""
import argparse
from contextlib import ExitStack
import uuid
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tempfile

BASE = Path(__file__).resolve().parent
NAME = "codex-research-collab"
PS = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
MARK = "<!-- codex-research-collab:begin -->"
END = "<!-- codex-research-collab:end -->"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def integrity():
    items = json.loads((BASE/"sha256.json").read_text(encoding="utf-8"))
    for name, digest in items.items():
        path = (BASE/name).resolve(strict=True)
        require(path.is_relative_to(BASE) and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
                "安装包文件校验失败 " + name)
    actual = {p.relative_to(BASE).as_posix() for p in (BASE / NAME).rglob("*") if p.is_file()}
    require(actual == {k for k in items if k.startswith(NAME + "/")}, "技能文件清单不一致")
    return [Path(key) for key in items if key.startswith(NAME + "/")]


def config(python, skill):
    return dict(display_name="科研协作断点检查", description="仅在本机启动时检查已授权待办，无待办立即退出。",
                command=str(python), args=["-I","-B","-S","-X","utf8",str(skill/"scripts/startup.py")],
                restart_policy="never")


def plan(home, local, root):
    shared = home/".agents/skills"
    link = shared/NAME
    if root:
        target = Path(root).resolve()/NAME
    elif shared.exists() and shared.resolve() != shared:
        target = shared.resolve()/NAME
    else:
        target = local/"AgentSkills"/NAME
    if link.resolve() == target.resolve():
        target = link
    for place in (local, shared, target):
        require(place.is_absolute() and not str(place.resolve()).startswith("\\\\"),
                "仅支持本机非同步目录")
    require(not target.resolve().is_relative_to(BASE), "请在解压目录之外安装")
    cfg = home/".gemini/config/sidecars/codex-research-resume/sidecar.json"
    rules = [(home/".gemini/GEMINI.md", "antigravity.md"), (home/".codex/AGENTS.md", "codex.md")]
    return target, link, cfg, rules


def prepare_rules(rules):
    edits = []
    for path, snippet in rules:
        original = path.read_bytes() if path.exists() else None
        content = (original or b"").decode("utf-8-sig")
        require(NAME not in content and "仅当用户明确要求跨工具协作时" not in content,
                "已有协作规则，停止以免重复。请先核对 " + str(path))
        block = (BASE/snippet).read_text(encoding="utf-8").strip()
        extra = ("\n\n" if content else "") + MARK + "\n" + block + "\n" + END + "\n"
        edits.append((path, original, extra.encode("utf-8")))
    return edits


def fresh(path):
    require(not os.path.lexists(path), "已存在，未覆盖 " + str(path))


def powershell_env():
    # Windows PowerShell should discover its own modules, even when the
    # installer was launched by Python from a PowerShell 7 terminal.
    return {k:v for k,v in os.environ.items() if k.casefold()!="psmodulepath"}


def create_link(link, target):
    if target == link:
        return
    link.parent.mkdir(parents=True,exist_ok=True)
    env = dict(powershell_env(), COLLAB_DEST=str(target), COLLAB_LINK=str(link))
    subprocess.run([str(PS),"-NoProfile","-NonInteractive","-Command",
                    "$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:COLLAB_LINK -Target $env:COLLAB_DEST | Out-Null"],
                    env=env, check=True, timeout=30)
    require(link.samefile(target), "共享目录链接不匹配")


def desktop():
    result = subprocess.run(
        [str(PS), "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"
         "[Environment]::GetFolderPath('DesktopDirectory')"],
        env=powershell_env(), capture_output=True, timeout=20, check=True)
    path = Path(result.stdout.decode("utf-8-sig").strip())
    require(path.is_absolute() and path.is_dir(), "无法定位桌面")
    return path


def shortcut(path, python, link):
    script = link / "scripts/collab_switch.py"
    env = dict(powershell_env(), COLLAB_SHORT=str(path), COLLAB_SCRIPT=str(script),
               COLLAB_PYW=str(python.with_name("pythonw.exe")))
    code = """$ErrorActionPreference='Stop'
    $lnk=(New-Object -ComObject WScript.Shell).CreateShortcut($env:COLLAB_SHORT)
    $lnk.TargetPath=$env:COLLAB_PYW
    $lnk.Arguments='-I -B -S -X utf8 "'+$env:COLLAB_SCRIPT+'"'
    $lnk.WorkingDirectory=Split-Path -LiteralPath $env:COLLAB_SCRIPT
    $lnk.Description='Antigravity x Codex v1.1.0'
    $lnk.IconLocation="$env:SystemRoot\\System32\\shell32.dll,21"
    $lnk.Save()"""
    subprocess.run([str(PS), "-NoProfile", "-NonInteractive", "-Command", code],
                   check=True, env=env, timeout=30)
    require(path.is_file(), "快捷方式创建失败")


def check_tree(target, manifest):
    expected = {key.split("/", 1)[1]: value for key, value in manifest.items()
                if key.startswith(NAME + "/")}
    actual = {}
    for path in target.rglob("*"):
        require(path.resolve() == path, "技能目录含链接，停止")
        if path.is_file():
            actual[path.relative_to(target).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    require(actual == expected, "安装内容不匹配。保留现有版本，请先核对本地定制和额外文件。")


def rule_block(folder, snippet):
    text = (folder / snippet).read_text(encoding="utf-8").strip()
    return (MARK + "\n" + text + "\n" + END).encode()


def changed_rules(rules, action):
    if action == "install":
        return [(p, old, (old or b"") + extra) for p, old, extra in prepare_rules(rules)]
    changes = []
    for path, snippet in rules:
        original = path.read_bytes()
        previous = rule_block(BASE / "migration", snippet)
        current = rule_block(BASE, snippet)
        if action == "rollback":
            previous, current = current, previous
        require(original.count(previous) == 1 and original.count(MARK.encode()) == 1
                and original.count(END.encode()) == 1, "协作段有改动，停止 " + str(path))
        changes.append((path, original, original.replace(previous, current)))
    return changes


def replace_bytes(path, old, new):
    path.parent.mkdir(parents=True, exist_ok=True)
    require((path.read_bytes() if path.exists() else None) == old, "文件已变化 " + str(path))
    if new is None:
        path.unlink()
        return
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".new")
    with tmp.open("xb") as out:
        out.write(new)
    os.replace(tmp, path)


def change(paths, files, python, action, apply):
    target, link, cfg, rules = paths
    state = Path(os.environ["LOCALAPPDATA"]) / "CodexResearchCollab"
    mode = state / "collab-state-v1/collaboration.mode"
    require(not any(mode.parent.glob("*/*.pending.json")), "存在未完成任务，先处理原任务。")
    require(not mode.exists() or mode.read_bytes() == b"off", "请先切换到独立模式。")
    for path, _ in rules:
        require(not os.path.lexists(path) or (path.is_file() and path.resolve() == path
                and path.stat().st_nlink == 1), "规则文件不能是链接")
    require(python.name.lower() == "python.exe" and "windowsapps" not in str(python).lower()
            and python.with_name("pythonw.exe").is_file(), "需要本机 Python 和 pythonw")
    require(shutil.which("git.exe") and PS.is_file(), "需要 Git 和 Windows PowerShell")
    import tkinter  # Check GUI support before writing.
    panel = desktop() / "AI 协作开关.lnk"
    ag = Path.home() / ".gemini/config/skills" / NAME
    original = BASE / "migration"
    legacy = json.loads((original / "sha256.json").read_bytes())
    current = json.loads((BASE / "sha256.json").read_bytes())
    upgrading = action == "upgrade"
    reverting = action == "rollback"
    if action == "install":
        for path in (target, link, cfg.parent):
            fresh(path)
    else:
        require(link.is_dir() and cfg.is_file(), "未找到标准安装")
        target = link.resolve(strict=True)
        require(target.name == NAME and not target.drive.startswith("\\\\")
                and not target.is_relative_to(BASE), "异常安装目录")
        check_tree(target, current if reverting else legacy)
        require(json.loads(cfg.read_bytes()) == config(python, link),
                "Sidecar 配置不匹配，请使用原安装的 Python。")
    backup = target.with_name(NAME + ".backup-v1.0.0")
    record = state / "upgrade-v1.1.0.json"
    if upgrading:
        fresh(backup)
        fresh(record)
    add_ag = ag.resolve() != link.resolve() and ag.parent.resolve() != link.parent.resolve()
    if not reverting:
        fresh(panel)
        if add_ag:
            fresh(ag)
    else:
        require(backup.is_dir() and backup.resolve() == backup, "未找到升级备份")
        check_tree(backup, legacy)
        receipt = json.loads(record.read_bytes())
        require(receipt["target"] == str(target) and receipt["panel"] ==
                hashlib.sha256(panel.read_bytes()).hexdigest(), "桌面入口已变化，停止回退")
        require(ag.is_dir() and ag.samefile(target), "Antigravity 入口已变化")
        add_ag = receipt["added_link"]
        if add_ag:
            require(ag.parent.resolve() != link.parent.resolve() and ag.resolve() != ag,
                    "不移除用户目录")
    if not reverting:
        require(not os.path.lexists(ag) or ag.resolve() == link.resolve(), "已有同名技能")
    edits = changed_rules(rules, action)
    print("v1.1.0", action, "\nSkill", target, "\n桌面", panel, "\nSidecar", cfg)
    if not apply:
        print("仅检查安装计划，未写入。")
        return

    # Keep a copy of each rule file, and swap the skill directory on its own volume.
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    snapshot = state / "backups" / stamp
    snapshot.mkdir(parents=True, exist_ok=False)
    print("规则备份", snapshot)
    for path, old, _ in edits:
        if old is not None:
            (snapshot / path.name).write_bytes(old)
    if reverting:
        staged = backup
    else:
        staged = target.with_name(NAME + ".stage-" + stamp)
        staged.mkdir(parents=True, exist_ok=False)
        for src in files:
            out = staged / src.relative_to(NAME)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(BASE / src, out)
        check_tree(staged, current)
    with ExitStack() as undo:
        if action != "install":
            archived = backup if upgrading else target.with_name(NAME + ".saved-" + stamp)
            target.rename(archived)
            undo.callback(archived.rename, target)
        staged.rename(target)
        undo.callback(target.rename, staged)
        if action == "install":
            if link.parent.resolve() / NAME != target.resolve():
                create_link(link, target)
                undo.callback(link.rmdir)
            new_cfg = json.dumps(config(python, link), ensure_ascii=False, indent=2).encode()
            replace_bytes(cfg, None, new_cfg)
            undo.callback(cfg.parent.rmdir)
            undo.callback(replace_bytes, cfg, new_cfg, None)
        if not reverting and add_ag:
            create_link(ag, target)
            undo.callback(ag.rmdir)
        for path, old, new in edits:
            replace_bytes(path, old, new)
            undo.callback(replace_bytes, path, new, old)
        if reverting:
            if add_ag:
                ag.rmdir()
                undo.callback(create_link, ag, target)
            for path in (panel, record):
                data = path.read_bytes()
                (snapshot / path.name).write_bytes(data)
                replace_bytes(path, data, None)
                undo.callback(replace_bytes, path, None, data)
        else:
            shortcut(panel, python, link)
            undo.callback(panel.unlink)
            if upgrading:
                info = dict(target=str(target), added_link=add_ag,
                            panel=hashlib.sha256(panel.read_bytes()).hexdigest())
                replace_bytes(record, None, json.dumps(info).encode())
        undo.pop_all()
    print("已回退 v1.0.0" if reverting else "安装完成，当前为独立模式。请重开客户端。")


def verify(paths, files, offline):
    _, link, cfg, rules = paths
    data = json.loads(cfg.read_text(encoding="utf-8-sig"))
    py = Path(data["command"])
    require(py.is_file() and data==config(py,link), "Sidecar 路径或配置已变化")
    for src in files:
        require((link/src.relative_to(NAME)).read_bytes()==(BASE/src).read_bytes(),
                "技能文件与部署包不同 " + str(src))
    for path, snippet in rules:
        require((BASE/snippet).read_text(encoding="utf-8").strip() in path.read_text(encoding="utf-8-sig"),
                "请核对规则 " + str(path))
    check_tree(link.resolve(), json.loads((BASE / "sha256.json").read_bytes()))
    require((Path.home()/".gemini/config/skills"/NAME).samefile(link), "技能入口不同")
    require((desktop() / "AI 协作开关.lnk").is_file(), "缺少桌面开关")
    print("安装文件及规则核对通过")
    if offline:
        return
    # Never run startup.py against a real index. Only run a preview on the synthetic fixture.
    cmd = [str(PS),"-NoProfile","-NonInteractive","-File"]
    scripts = link/"scripts"
    env = powershell_env()
    subprocess.run(cmd+[str(scripts/"check-codex.ps1")],check=True,timeout=90,cwd=BASE,env=env)
    # A checkout has a parent .git; the synthetic fixture needs a standalone root.
    with tempfile.TemporaryDirectory(prefix="collab-demo-") as tmp:
        demo = Path(tmp) / "demo"
        (demo / "src").mkdir(parents=True)
        shutil.copyfile(BASE / "demo/src/metrics.py", demo / "src/metrics.py")
        result = subprocess.run(cmd+[str(scripts/"invoke-codex.ps1"),"-Project",str(demo),
            "-TaskFile",str(link/"templates/review.json"),"-Mode","review","-AllowNonGit"],
            capture_output=True,timeout=90,cwd=tmp,env=env)
    require(result.returncode==0, "只读预检失败，请检查 CLI 目录、执行策略和示例所在目录")
    report = json.loads(result.stdout.decode("utf-8-sig"))
    require(report["status"]=="preview" and report["billing"]=="not_checked" and not report["worker_started"]
            and report.get("model") and report.get("effort") and report["model_source"]=="default", "预检回执不符")
    print("预检通过",report["model"],report["effort"],"未启动模型，未检查额度。")
    if not (Path.home()/".gemini/antigravity/bin/agentapi.bat").is_file():
        print("提示：缺少 agentapi.bat，启动和睡眠恢复时无法保证通知原会话。")


def main():
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--install",action="store_true")
    for flag in ("verify", "verify-files", "upgrade", "rollback"):
        action.add_argument("--" + flag, action="store_true")
    parser.add_argument("--skills-root",help="Local parent folder for the shared skill")
    opt = parser.parse_args()
    require(os.name=="nt" and sys.version_info >= (3,10),"需要 Windows 和 Python 3.10+")
    files = integrity()
    paths = plan(Path.home(), Path(os.environ["LOCALAPPDATA"]), opt.skills_root)
    if opt.verify or opt.verify_files:
        verify(paths, files, opt.verify_files)
    else:
        operation = "rollback" if opt.rollback else "upgrade" if opt.upgrade else "install"
        change(paths, files, Path(sys.executable), operation, opt.install or opt.upgrade or opt.rollback)


if __name__=="__main__":
    try:
        main()
    except (ImportError,OSError,KeyError,ValueError,subprocess.SubprocessError) as exc:
        sys.exit("停止。请按 README 核对依赖或已创建的文件。\n" + str(exc))
