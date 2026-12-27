"""Local collaboration switch. Only the desktop controls change the setting."""
import os
import runpy
import sys
import uuid
from pathlib import Path


PREVIEW = __name__ == "__main__" and sys.argv[1:] == ["--preview"]
if PREVIEW:
    # Restrict any writes to a separate profile in this preview process.
    os.environ["LOCALAPPDATA"] = str(Path(os.environ["LOCALAPPDATA"]) / "CollabPanelPreview")

STATE = (Path(os.environ["LOCALAPPDATA"]) / "CodexResearchCollab"
         / "collab-state-v1" / "collaboration.mode")


def mode() -> str:
    try:
        data = STATE.read_bytes()
    except FileNotFoundError:
        return "off"
    except OSError:
        return "error"
    return {b"on": "on", b"off": "off", b"both": "both", b"reverse": "reverse"}.get(data, "error")


def enabled() -> bool:
    return mode() in ("on", "both")


def require_enabled() -> None:
    if not enabled():
        raise ValueError("Collaboration is off. Use the desktop AI switch first.")


def save_mode(value: str) -> None:
    if value not in ("on", "off", "reverse", "both"):
        raise ValueError("Invalid mode")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE.with_suffix(f".{uuid.uuid4().hex}.tmp")
    with temp.open("xb") as stream:
        stream.write(value.encode("ascii"))
    os.replace(temp, STATE)
    if mode() != value:
        raise OSError("无法确认开关状态，请重新打开窗口检查。")


def window():
    import ctypes
    import subprocess
    import threading
    from queue import Queue
    import tkinter as tk
    from tkinter import messagebox, ttk
    prefs = runpy.run_path(str(Path(__file__).with_name("preferences.py")))

    ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    root.title("AI 协作开关   ·   v1.1.0 RC3")
    root.resizable(False, False)
    root.configure(bg="#f3f5fa")
    font = "Microsoft YaHei UI"
    body = tk.Frame(root, bg="white", padx=26, pady=22)
    body.pack(padx=14, pady=14)

    def label(text, size, color, bold=False):
        widget = tk.Label(body, text=text, anchor="w", justify="left",
                          bg="white", fg=color, font=(font, size, "bold" if bold else "normal"))
        widget.pack(fill="x", pady=4)
        return widget

    label("Antigravity   ×   Codex" + ("   ·   隔离预览" if PREVIEW else ""), 11, "#52627a", True)
    title = label("", 19, "#183053", True)
    hint = label("", 10, "#334155")
    row = tk.Frame(body, bg="white")
    row.pack(fill="x", pady=14)

    options = {
        "off": ("独立使用", "关闭两个方向的新派单，保留独立使用。"),
        "on": ("Antigravity 主导", "仅允许 Antigravity 向 Codex 派单。"),
        "reverse": ("Codex 主导", "Codex 可请 Gemini 审查代码或分析材料。"),
        "both": ("双向协作", "从任一端发起，执行端不能继续派单。"),
    }

    def refresh():
        current = mode()
        name, detail = options.get(current, ("状态异常", "已阻止所有协作。"))
        title.configure(text=name, fg="#183053" if current == "off" else "#08745c")
        hint.configure(text=detail)
        for value, button in buttons.items():
            selected = current == value
            button.configure(text=("✓  " if selected else "") + options[value][0],
                             bg="#08745c" if selected else "#edf2f7",
                             fg="white" if selected else "#183053")

    def change(value):
        try:
            save_mode(value)
        except OSError as exc:
            messagebox.showerror("未能保存设置", str(exc), parent=root)
        refresh()

    buttons = {}
    for idx, value in enumerate(options):
        btn = tk.Button(row, font=(font, 10, "bold"), relief="flat", width=20,
                        activebackground="#cfebe5", activeforeground="#183053",
                        pady=10, command=lambda v=value: change(v))
        btn.grid(row=idx // 2, column=idx % 2, padx=4, pady=4, sticky="ew")
        buttons[value] = btn
    label("模式立即生效，仅在你明确要求协作时派单。", 9, "#596b80")
    ttk.Separator(body).pack(fill="x", pady=10)
    label("新工单默认模型", 11, "#183053", True)
    try:
        settings = prefs["load"]()
    except (OSError, ValueError):
        settings = prefs["DEFAULTS"]
        label("原配置不可读，下方显示默认值。请确认后保存。", 9, "#b45309")
    form = tk.Frame(body, bg="white")
    form.pack(fill="x", pady=5)
    # The CLI uses a combined Gemini ID. Preserve the original on-disk schema.
    gemini, gemini_effort = settings["gemini"].rsplit("-", 1)
    codex_models = prefs["codex_choices"]()
    codex_models.setdefault(settings["codex"], prefs["EFFORTS"])
    gemini_models = tuple(dict.fromkeys(("gemini-4-neon", "gemini-helium", gemini)))
    captions = {"low": "低", "medium": "中", "high": "高", "xhigh": "极高", "max": "最大"}
    strengths = {v: k for k, v in captions.items()}
    for col, header in enumerate(("执行端", "模型", "推理强度")):
        tk.Label(form, text=header, font=(font, 9), bg="white", fg="#596b80").grid(
            row=0, column=col, sticky="w", padx=4)
    selectors = {}
    for idx, (key, name, model, level, choices) in enumerate((
            ("codex", "Codex", settings["codex"], settings["effort"], tuple(codex_models)),
            ("gemini", "Antigravity", gemini, gemini_effort, gemini_models)), 1):
        tk.Label(form, text=name, font=(font, 10, "bold"), bg="white", fg="#183053").grid(
            row=idx, column=0, sticky="w", padx=4, pady=7)
        model_box = ttk.Combobox(form, name=key, values=choices, width=22, font=("Consolas", 10))
        model_box.set(model)
        model_box.grid(row=idx, column=1, sticky="ew", padx=4)
        effort_box = ttk.Combobox(form, name=key + "_effort", state="readonly",
                                  width=7, font=(font, 10), values=tuple(captions.values())[:4])
        effort_box.set(captions[level])
        effort_box.grid(row=idx, column=2, sticky="ew", padx=4)
        selectors[key] = model_box, effort_box
    form.columnconfigure(1, weight=1)
    status = label("模型可手填，实际支持的档位以派单预检为准。", 9, "#596b80")

    def sync_codex(event=None):
        model_box, effort_box = selectors["codex"]
        levels = codex_models.get(model_box.get().strip(), prefs["EFFORTS"])
        effort_box.configure(values=[captions[level] for level in levels])
        if event and strengths.get(effort_box.get()) not in levels:
            effort_box.set("")
            status.configure(text="请为所选 Codex 模型重新选择强度。", fg="#b45309")

    selectors["codex"][0].bind("<<ComboboxSelected>>", sync_codex)
    selectors["codex"][0].bind("<FocusOut>", sync_codex)
    sync_codex()

    def save_models():
        try:
            codex, effort = (widget.get().strip() for widget in selectors["codex"])
            google, intensity = (widget.get().strip() for widget in selectors["gemini"])
            if strengths.get(effort) not in codex_models.get(codex, prefs["EFFORTS"]):
                raise ValueError("请为 Codex 选择支持的推理强度")
            prefs["save"]({"codex": codex, "effort": strengths[effort],
                           "gemini": google + "-" + strengths[intensity]})
        except (ValueError, OSError) as exc:
            messagebox.showerror("配置未保存", str(exc), parent=root)
            return
        status.configure(text="两端设置已保存。仅影响新工单。", fg="#08745c")

    results = Queue()

    def check():
        # Run discovery in a background thread, never call Tk outside the UI thread.
        folder = Path(__file__).resolve().parent
        ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        tests = {
            "Codex": [ps, "-NoProfile", "-NonInteractive", "-File", folder / "check-codex.ps1", "-AsObject"],
            "Gemini": [sys.executable, "-I", "-B", "-S", "-X", "utf8", folder / "ask_antigravity.py"],
        }
        lines = []
        for name, cmd in tests.items():
            try:
                result = subprocess.run(cmd, capture_output=True, timeout=60,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
                ok = result.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                ok = False
            lines.append(name + (" 可用" if ok else " 未通过"))
        results.put("  ·  ".join(lines))

    def poll():
        if results.empty():
            root.after(150, poll)
            return
        status.configure(text=results.get() + "（仅 CLI 检查）", fg="#334155")
        check_button.configure(state="normal")

    def start_check():
        check_button.configure(state="disabled")
        status.configure(text="正在检查本机 CLI 签名和参数…", fg="#334155")
        threading.Thread(target=check, daemon=True).start()
        root.after(150, poll)

    actions = tk.Frame(body, bg="white")
    actions.pack(fill="x", pady=5)
    check_button = tk.Button(actions, text="检查环境", font=(font, 10), relief="flat",
                             command=start_check, bg="#edf2f7", fg="#183053", pady=6)
    check_button.pack(side="left", expand=True, fill="x", padx=(0, 5))
    tk.Button(actions, text="保存模型设置", font=(font, 10, "bold"), relief="flat",
              command=save_models, bg="#183053", fg="white", pady=6).pack(
                  side="left", expand=True, fill="x", padx=(5, 0))
    note = ("仅保存预览设置，不影响已安装的版本。" if PREVIEW else
            "此设置对当前用户的所有项目生效。关闭不会中断已开始的任务。")
    label(note, 9, "#596b80")
    root.bind("<FocusIn>", lambda event: refresh() if event.widget == root else None)
    root.bind("<Escape>", lambda event: root.destroy())
    refresh()
    return root


if __name__ == "__main__":
    if sys.argv[1:] == ["--status"]:
        print(mode())
    elif PREVIEW or len(sys.argv) == 1:
        window().mainloop()
    else:
        sys.exit("Use --status or open the desktop switch.")
