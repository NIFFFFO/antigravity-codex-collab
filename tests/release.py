"""Offline Windows acceptance tests. Run with -I -B -S. No installed profile required."""
import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "codex-research-collab"
LAB = Path(tempfile.mkdtemp(prefix="collab-测试-"))
PACKAGE = LAB / "release unpacked"
with zipfile.ZipFile(ROOT / "antigravity-codex-collab-windows.zip") as archive:
    archive.extractall(PACKAGE)
SCRIPTS = PACKAGE / NAME / "scripts"


def module(path):
    spec = importlib.util.spec_from_file_location("subject", path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


class Isolated(unittest.TestCase):
    def setUp(self):
        home = LAB / self._testMethodName
        home.mkdir()
        local = home / "Local"
        local.mkdir()
        env = patch.dict(os.environ, USERPROFILE=str(home), LOCALAPPDATA=str(local),
                         CODEX_HOME=str(home / ".codex"), HOME=str(home))
        env.start()
        self.addCleanup(env.stop)
        self.assertEqual(Path.home(), home)
        self.home = home
        self.local = local
        self.deploy = module(PACKAGE / "deploy.py")
        self.desktop = home / "Desktop"
        self.desktop.mkdir()
        self.deploy.desktop = lambda: self.desktop
        self.files = self.deploy.integrity()
        self.paths = self.deploy.plan(home, local, None)
        self.link = self.paths[1]
        self.original = b"\xef\xbb\xbf# Preserve me\r\n"
        for rule, _ in self.paths[-1]:
            rule.parent.mkdir(parents=True, exist_ok=True)
            rule.write_bytes(self.original)

    def change(self, operation):
        self.deploy.change(self.paths, self.files, Path(sys.executable), operation, True)

    def legacy(self):
        legacy = os.getenv("V100_DIR")
        if not legacy:
            self.skipTest("Set V100_DIR to the official v1.0.0 windows directory")
        previous = module(Path(legacy) / "deploy.py")
        paths = previous.plan(self.home, self.local, str(self.local / "old root"))
        previous.install(paths, previous.integrity(), Path(sys.executable), True)
        self.assertTrue(self.link.is_dir())
        return paths

    def test_clean_install(self):
        self.deploy.change(self.paths, self.files, Path(sys.executable), "install", False)
        self.assertFalse(self.link.exists())
        self.change("install")
        self.deploy.verify(self.paths, self.files, True)
        self.assertEqual(module(self.link / "scripts/collab_switch.py").mode(), "off")
        for rule, _ in self.paths[-1]:
            self.assertTrue(rule.read_bytes().startswith(self.original))
        with self.assertRaises(ValueError):
            self.change("install")
        self.assertEqual(len(list(self.desktop.glob("*.lnk"))), 1)

    def test_upgrade_rollback(self):
        old = self.legacy()
        old_bytes = {}
        for rule, _ in old[-1]:
            old_bytes[rule] = rule.read_bytes() + b"\n# keep my later edits\n"
            rule.write_bytes(old_bytes[rule])
        self.change("upgrade")
        self.deploy.verify(self.paths, self.files, True)
        self.change("rollback")
        self.deploy.check_tree(old[0], json.loads((PACKAGE / "migration/sha256.json").read_bytes()))
        for rule, body in old_bytes.items():
            self.assertEqual(rule.read_bytes(), body)
        self.assertFalse(list(self.desktop.glob("*.lnk")))
        self.assertTrue(self.link.samefile(old[0]))

    def test_modified_legacy(self):
        self.legacy()
        p = self.link / "SKILL.md"
        p.write_bytes(p.read_bytes() + b"\ncustom")
        with self.assertRaises(ValueError):
            self.change("upgrade")
        self.assertTrue(p.read_bytes().endswith(b"custom"))

    def test_failure_recovery(self):
        old = self.legacy()
        before = {p: p.read_bytes() for p, _ in old[-1]}
        with patch.object(self.deploy, "shortcut", side_effect=OSError("simulated")):
            with self.assertRaises(OSError):
                self.change("upgrade")
        for p, value in before.items():
            self.assertEqual(p.read_bytes(), value)
        self.assertTrue(self.link.samefile(old[0]))
        self.deploy.check_tree(old[0], json.loads((PACKAGE / "migration/sha256.json").read_bytes()))

    def test_preflight_does_not_touch_pending_jobs(self):
        mode = module(SCRIPTS / "collab_switch.py")
        mode.save_mode("off")
        task = mode.STATE.parent / "one" / "two.pending.json"
        task.parent.mkdir()
        task.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "未完成"):
            self.change("install")
        self.assertEqual(task.read_bytes(), b"{}")
        self.assertFalse(self.link.exists())

    def test_archive_integrity(self):
        manifest = json.loads((PACKAGE / "sha256.json").read_bytes())
        files = {f.relative_to(PACKAGE).as_posix() for f in PACKAGE.rglob("*") if f.is_file()}
        self.assertEqual(files, set(manifest) | {"sha256.json"})
        for key, digest in manifest.items():
            self.assertEqual(hashlib.sha256((PACKAGE / key).read_bytes()).hexdigest(), digest)
        self.assertNotIn("agy.exe", files)

    def test_fresh_install_failure(self):
        with patch.object(self.deploy, "shortcut", side_effect=OSError("simulated")):
            with self.assertRaises(OSError):
                self.change("install")
        self.assertFalse(os.path.lexists(self.link))
        self.assertFalse(self.paths[2].exists())
        for path, _ in self.paths[-1]:
            self.assertEqual(path.read_bytes(), self.original)

    def test_new_job_uses_preferences(self):
        prefs = module(SCRIPTS / "preferences.py")
        prefs.save(dict(codex="gpt-6.3-astra", effort="high", gemini="gemini-4-neon-low"))
        d = module(SCRIPTS / "dispatch.py")
        args = argparse.Namespace(run=False, check_usage=False, resume_checkpoint=None,
                                  quota_state="unknown", queue_if_blocked=False, timeout=90, project=self.home / "sample",
                                  user_named_mode=None, effort=None, suggested_effort=None, model=None,
                                  task=PACKAGE / NAME / "templates/review.json", mode="review",
                                  allow_non_git=True, audit=False, baseline_fingerprint=None,
                                  conversation_id="", task_role="core", codex_only=False, cli="mock")
        args.project.mkdir()
        (args.project / "src").mkdir()
        (args.project / "src/metrics.py").write_bytes(b"pass")
        report = {}
        with patch.dict(d.policy, resolve=lambda *a: {"high", "medium"}):
            self.assertEqual(d.dispatch(args, report), 0)
        self.assertEqual((report["status"], report["model"], report["effort"]),
                         ("preview", "gpt-6.3-astra", "high"))
        ag = module(SCRIPTS / "ask_antigravity.py")
        with patch.object(ag, "verify_cli"):
            self.assertEqual(ag.dispatch(args)["model"], "gemini-4-neon-low")

    def test_settings_and_window(self):
        sw = module(SCRIPTS / "collab_switch.py")
        prefs = module(SCRIPTS / "preferences.py")
        self.assertEqual(prefs.load()["codex"], "auto")
        prefs.save(dict(codex="gpt-6.3-astra", effort="high", gemini="gemini-4-neon-low"))
        self.assertEqual(prefs.load()["effort"], "high")
        with self.assertRaises(ValueError):
            prefs.save(dict(prefs.load(), effort="ultra"))
        with self.assertRaises(ValueError):
            prefs.save(dict(prefs.load(), gemini="--unsafe"))
        win = sw.window()
        win.withdraw()
        self.addCleanup(win.destroy)
        win.update_idletasks()
        print("panel", win.winfo_reqwidth(), win.winfo_reqheight())
        buttons = win.winfo_children()[0].winfo_children()[3].winfo_children()
        for button, value in zip(buttons, ["off", "on", "reverse", "both"], strict=True):
            button.invoke()
            self.assertEqual(sw.mode(), value)
            self.assertEqual(sw.enabled(), value in ("on", "both"))
        sw.STATE.write_bytes(b"broken")
        self.assertFalse(sw.enabled())
        self.assertTrue(module(SCRIPTS / "startup.py").run()["disabled"])

    def test_automatic_and_explicit_skills(self):
        d = module(SCRIPTS / "dispatch.py")
        job = json.loads((PACKAGE / NAME / "templates/review.json").read_bytes())
        for skill in ("training", "manual-only", NAME):
            p = self.home / ".agents/skills" / skill
            (p / "agents").mkdir(parents=True)
            (p / "SKILL.md").write_text(f"---\nname: {skill}\ndescription: Check ML\n---\nTest body")
            if skill == "manual-only":
                (p / "agents/openai.yaml").write_text("policy:\n  allow_implicit_invocation: false")
        report, _ = d.prepare_skills(job, d.SECRET)
        self.assertEqual(report["skill_candidates"], ["training"])
        for explicit in (dict(job, goal="$manual-only"), dict(job, skills=["manual-only"])):
            report, text = d.prepare_skills(explicit, d.SECRET)
            self.assertIn("Test body", text)
            self.assertEqual(report["skill_mode"], "manual")
        for invalid in [NAME, "../private", "absent-skill"]:
            with self.assertRaises(ValueError):
                d.prepare_skills(dict(job, skills=[invalid]), d.SECRET)

    def test_reverse_controls(self):
        ag = module(SCRIPTS / "ask_antigravity.py")
        sw = module(SCRIPTS / "collab_switch.py")
        opt = argparse.Namespace(run=True, check_usage=False, authorized=True, privacy_checked=True)
        for mode in ("off", "on"):
            sw.save_mode(mode)
            with self.assertRaisesRegex(ValueError, "reverse_disabled"):
                ag.dispatch(opt)
        sw.save_mode("both")
        with patch.dict(os.environ, CODEX_COLLAB_WORKER="1"):
            with self.assertRaisesRegex(ValueError, "nested_dispatch"):
                ag.dispatch(opt)
        opt.authorized = False
        with self.assertRaisesRegex(ValueError, "authorization_required"):
            ag.dispatch(opt)
        opt.authorized = True
        buckets = [dict(id=key, remaining_fraction=0.51) for key in ("gemini-weekly", "gemini-5h")]
        groups = [dict(name="Gemini Models", description="Gemini Neon", buckets=buckets)]
        usage = dict(status="SUCCESS", command=dict(data=dict(groups=groups)))
        ag.check_quota(usage, "gemini-4-neon-high")
        buckets[0]["remaining_fraction"] = 0
        with self.assertRaises(ValueError):
            ag.check_quota(usage, "gemini-4-neon-high")
        buckets[0]["remaining_fraction"] = 0.5
        with self.assertRaises(ValueError):
            ag.check_quota(usage, "gemini-carbon-high")
        result = json.dumps(dict(event="result", result=dict(status="SUCCESS", response="OK")))
        with self.assertRaises(ValueError):
            ag.parse_result('{"event":"tool_call"}\n' + result)
        with patch.object(ag, "verify_cli", return_value="mock"), \
             patch.object(ag, "call", side_effect=["gemini-4-neon-high", json.dumps(usage), result]), \
             patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"Review sample"))):
            self.assertEqual(ag.dispatch(opt)["reply"], "OK")

    def test_four_selectors_roundtrip(self):
        sw = module(SCRIPTS / "collab_switch.py")
        prefs = module(SCRIPTS / "preferences.py")
        prefs.save(dict(codex="auto", effort="medium", gemini="gemini-4-neon-high"))
        win = sw.window()
        win.withdraw()
        self.addCleanup(win.destroy)

        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)

        controls = {c.winfo_name(): c for c in descendants(win) if c.winfo_class() == "TCombobox"}
        self.assertEqual(set(controls), {"gemini", "gemini_effort", "codex", "codex_effort"})
        self.assertEqual(controls["gemini"].get(), "gemini-4-neon")
        self.assertEqual(controls["gemini_effort"].get(), "高")
        self.assertEqual(controls["codex_effort"].get(), "中")
        self.assertNotIn("最大", controls["gemini_effort"]["values"])
        controls["codex"].set("gpt-6.3-astra")
        controls["codex_effort"].set("高")
        controls["gemini"].set("gemini-helium")
        controls["gemini_effort"].set("中")
        save = next(c for c in descendants(win) if c.winfo_class() == "Button"
                    and c.cget("text") == "保存模型设置")
        save.invoke()
        self.assertEqual(prefs.load(), dict(codex="gpt-6.3-astra", effort="high",
                                            gemini="gemini-helium-medium"))
        self.assertEqual(sw.mode(), "off")

    def test_reverse_ticket(self):
        ag = module(SCRIPTS / "ask_antigravity.py")
        prefs = module(SCRIPTS / "preferences.py")
        prefs.save(dict(codex="auto", effort="medium", gemini="gemini-helium-medium"))
        module(SCRIPTS / "collab_switch.py").save_mode("reverse")
        task = PACKAGE / NAME / "templates/review.json"
        opt = argparse.Namespace(run=True, check_usage=False, authorized=True, privacy_checked=True,
                                 mode="research", task_file=task, project_root=PACKAGE / "demo")
        buckets = [dict(id=key, remaining_fraction=0.5) for key in ("gemini-weekly", "gemini-5h")]
        group = dict(name="Gemini Models", description="Gemini Helium", buckets=buckets)
        usage = dict(status="SUCCESS", command=dict(data=dict(groups=[group])))
        result = json.dumps(dict(event="result", result=dict(status="SUCCESS", response="OK")))
        with patch.object(ag, "verify_cli", return_value="mock"), patch.object(
                ag, "call", side_effect=["gemini-helium-medium", json.dumps(usage), result]) as call:
            reply = ag.dispatch(opt)
        self.assertEqual(reply["reply"], "OK")
        self.assertEqual(reply["inputs"], 1)
        self.assertEqual(call.call_args.args[1], "gemini-helium-medium")
        body = json.loads(call.call_args.args[3])["message"]["content"]
        self.assertIn("独立分析研究材料", body)
        self.assertIn("def masked_mean", body)
        self.assertNotIn(str(PACKAGE), body)

    def test_reverse_ticket_boundaries(self):
        ag = module(SCRIPTS / "ask_antigravity.py")
        job = json.loads((PACKAGE / NAME / "templates/review.json").read_bytes())
        task = self.home / "job.json"
        root = self.home / "demo"
        root.mkdir()
        for filename, content in (("large.txt", "x" * 65537), ("nul.txt", chr(0)),
                                  (".env", "secret"), ("AGENTS.md", "global")):
            (root / filename).write_text(content)
        for name in ("large.txt", "nul.txt", ".env", "AGENTS.md", "../job.json"):
            task.write_text(json.dumps(dict(job, context=[name])))
            with self.assertRaises(ValueError):
                ag.review_ticket(root, task, "review")
        task.write_text(json.dumps(dict(job, allow=["src/metrics.py"])))
        with self.assertRaises(ValueError):
            ag.review_ticket(PACKAGE / "demo", task, "research")

    def test_compact_routing(self):
        d = module(SCRIPTS / "dispatch.py")
        job = dict(goal="只输出结论。禁止调用任何工具。", checks=["简短"], allow=[], context=[])
        self.assertTrue(d.text_only(job, "review"))
        self.assertFalse(d.text_only(job, "implement"))
        for extra in [dict(context=["x.txt"]), dict(goal="Check code"),
                      dict(skills=["demo"]), dict(goal="$demo no tools")]:
            self.assertFalse(d.text_only(dict(job, **extra), "review"))
        self.assertNotIn("实际采用", d.prompt(job, "review", None).decode())
        args = argparse.Namespace(mode="review", model="gpt-6.3-astra", resolved_effort="medium",
                                  cli="codex", project=self.home)
        cmd = d.build_cmd(args, False, True)
        self.assertIn("shell_tool", cmd)
        self.assertIn("read-only", cmd)
        self.assertNotIn("shell_tool", d.build_cmd(args, False))
        self.assertNotIn("model_instructions_file", str(d.build_cmd(args, False)))

    def test_usage_capture(self):
        d = module(SCRIPTS / "dispatch.py")
        report = {}
        event = dict(type="turn.completed", usage=dict(input_tokens=11, output_tokens=7, private=99))
        d.parse_events(json.dumps(event).encode(), b"", 0, report)
        self.assertEqual(report["usage"], {"input_tokens": 11, "output_tokens": 7})
        ag = module(SCRIPTS / "ask_antigravity.py")
        report = dict(model="gemini-4-neon-high")
        rows = [dict(event="init", init=dict(model=report["model"], agent="collab-text-review")),
                dict(event="result", result=dict(status="SUCCESS", response="OK",
                     usage=dict(input_tokens=21, thinking_tokens=5, private="never")))]
        response = chr(10).join(map(json.dumps, rows))
        self.assertEqual(ag.parse_result(response, report), "OK")
        self.assertTrue(report["agent_confirmed"])
        self.assertEqual(report["usage"], {"input_tokens": 21, "thinking_tokens": 5})
        with self.assertRaises(ValueError):
            ag.parse_result(response, dict(model="different"))

    def test_google_text_profile(self):
        ag = module(SCRIPTS / "ask_antigravity.py")
        module(SCRIPTS / "collab_switch.py").save_mode("reverse")
        def capture(cmd, **kw):
            self.assertEqual(cmd[cmd.index("--agent") + 1], "collab-text-review")
            self.assertEqual(json.loads(cmd[cmd.index("--settings") + 1]),
                             dict(toolPermission="strict", useG1Credits=False))
            definition = Path(kw["cwd"]) / ".agents/agents/collab-text-review.md"
            self.assertIn("excludeDefaultComponents: true", definition.read_text(encoding="utf8"))
            self.assertIn("tools: []", definition.read_text(encoding="utf8"))
            return subprocess.CompletedProcess(cmd, 0, stdout=b"ok")
        with patch.object(ag.subprocess, "run", side_effect=capture):
            self.assertEqual(ag.call("mock", "gemini-4-neon-high", [], b"sample"), "ok")

    def test_forward_guards(self):
        sw = module(SCRIPTS / "collab_switch.py")
        for mode in ("off", "reverse"):
            sw.save_mode(mode)
            cmd = [self.deploy.PS, "-NoProfile", "-NonInteractive", "-File",
                   SCRIPTS / "invoke-codex.ps1", "-Project", PACKAGE / "demo",
                   "-TaskFile", PACKAGE / NAME / "templates/review.json", "-Run"]
            reply = subprocess.run(cmd, capture_output=True, timeout=15)
            self.assertEqual(reply.returncode, 2)
            self.assertIn(b"Collaboration is off", reply.stderr)


if __name__ == "__main__":
    print("Isolated lab", LAB)
    unittest.main(verbosity=2)

