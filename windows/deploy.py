"""Local Windows deployment. Default action is a read-only plan. No model calls."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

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
        default = Path("D:/AgentSkills")
        target = (default if default.is_dir() else local/"AgentSkills")/NAME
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


def install(paths, files, python, apply):
    target, link, cfg, rules = paths
    for path in (target, link, cfg.parent):
        fresh(path)
    edits = prepare_rules(rules)
    require(python.name.lower()=="python.exe" and "windowsapps" not in str(python).lower(),
            "请使用稳定安装的 python.exe，不使用商店占位符")
    require(shutil.which("git.exe") and PS.is_file(), "需要 Git 和 Windows PowerShell")
    print("Skill", target, "\n共享入口", link, "\nSidecar", cfg, "\nPython", python)
    for path, old, _ in edits:
        print("新增规则" if old is None else "先备份再追加", path)
    if not apply:
        print("只读预检完成。尚未安装，签名、登录和模型可用性由 --verify 单独检查。")
        return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for path, old, _ in edits:
        if old is not None:
            bak = path.with_name(path.name+".pre-collab-"+stamp+".bak")
            with bak.open("xb") as out:
                out.write(old)
            require(bak.read_bytes()==old, "备份核对失败")
            print("备份", bak)
    target.mkdir(parents=True, exist_ok=False)
    for src in files:
        out = target/src.relative_to(NAME)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("xb") as f:
            f.write((BASE/src).read_bytes())
    create_link(link, target)
    for path, original, extra in edits:
        path.parent.mkdir(parents=True,exist_ok=True)
        if original is None:
            with path.open("xb") as out:
                out.write(extra)
        else:
            with path.open("r+b") as out:
                require(out.read()==original, "规则刚发生变化，停止并保留备份")
                out.seek(0,2)
                out.write(extra)
    cfg.parent.mkdir(parents=True, exist_ok=False)
    with cfg.open("x",encoding="utf-8") as out:
        json.dump(config(python,link),out,indent=2,ensure_ascii=False)
    print("安装完成。运行 --verify，之后在方便时重新启动 Antigravity。")


def verify(paths, files):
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
    # Never run startup.py against a real index. Only run a preview on the synthetic fixture.
    cmd = [str(PS),"-NoProfile","-NonInteractive","-File"]
    scripts = link/"scripts"
    env = powershell_env()
    subprocess.run(cmd+[str(scripts/"check-codex.ps1")],check=True,timeout=90,cwd=BASE,env=env)
    result = subprocess.run(cmd+[str(scripts/"invoke-codex.ps1"),"-Project",str(BASE/"demo"),
        "-TaskFile",str(link/"templates/review.json"),"-Mode","review","-AllowNonGit"],
        capture_output=True,timeout=90,cwd=BASE,env=env)
    require(result.returncode==0, "只读预检失败，请检查 CLI 目录、执行策略和示例所在目录")
    report = json.loads(result.stdout.decode("utf-8-sig"))
    require(report["status"]=="preview" and report["billing"]=="not_checked" and not report["worker_started"]
            and report["effort"]=="high" and report["model_source"]=="auto", "预检回执不符")
    print("预检通过",report["model"],report["effort"],"未启动模型，未检查额度。")
    if not (Path.home()/".gemini/antigravity/bin/agentapi.bat").is_file():
        print("提示：缺少 agentapi.bat，启动和睡眠恢复时无法保证通知原会话。")


def main():
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--install",action="store_true")
    action.add_argument("--verify",action="store_true")
    parser.add_argument("--skills-root",help="Local parent folder for the shared skill")
    opt = parser.parse_args()
    require(os.name=="nt" and sys.version_info >= (3,10),"需要 Windows 和 Python 3.10+")
    files = integrity()
    paths = plan(Path.home(), Path(os.environ["LOCALAPPDATA"]), opt.skills_root)
    if opt.verify:
        verify(paths, files)
    else:
        install(paths, files, Path(sys.executable), opt.install)


if __name__=="__main__":
    try:
        main()
    except (OSError,KeyError,ValueError,subprocess.SubprocessError) as exc:
        sys.exit("停止。请按 README 核对依赖或已创建的文件。\n" + str(exc))
