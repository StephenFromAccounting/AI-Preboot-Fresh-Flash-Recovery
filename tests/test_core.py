"""AI Preboot Fresh Flash Recovery: tests. Run from the project root:
    python -m unittest discover tests
Everything here runs on any OS; Windows/Linux/Mac specifics use injected fakes."""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from wl import repairs, repairs_linux, repairs_mac  # noqa: E402
from wl.brain import Agent, build_tool_schemas  # noqa: E402
from wl.casefile import CaseFile  # noqa: E402
from wl.config import load_settings  # noqa: E402
from wl.parsers import smartctl_json  # noqa: E402
from wl.platform import load_platform  # noqa: E402
from wl.probes import crash_dumps, windows_installs  # noqa: E402
from wl.toolbox import Gatekeeper, ManifestError, Runner, load_manifest  # noqa: E402
from wl.util import clip  # noqa: E402

SAFETY = SimpleNamespace(confirm_risks=["change", "destructive"], destructive_phrase="I ACCEPT THE RISK")


def gate(answer="", secret=""):
    g = Gatekeeper(SAFETY, ask=lambda _p: answer, say=lambda *_: None)
    g.secret = lambda _p: secret
    return g


def write(folder: Path, name: str, body: str) -> Path:
    p = folder / name
    p.write_text(body, encoding="utf-8")
    return p


class ConfigTests(unittest.TestCase):
    def test_all_three_manifests_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            for plat, minimum in (("windows", 20), ("linux", 12), ("mac", 5)):
                tools = load_manifest(ROOT / "config" / load_platform(plat).MANIFEST, Path(tmp))
                self.assertGreaterEqual(len(tools), minimum, plat)
                self.assertTrue(all(t.license for t in tools.values()), f"{plat}: every tool states a licence")

    def test_windows_manifest_flags_noncommercial_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            tools = load_manifest(ROOT / "config" / "toolbox-windows.toml", Path(tmp))
            self.assertIn("non-commercial", tools["hwinfo64"].license)
            self.assertNotIn("wiztree", tools)

    def test_settings_per_platform(self):
        for plat in ("windows", "linux", "mac"):
            s = load_settings(ROOT, platform=plat)
            self.assertEqual(s.platform, plat)
            self.assertTrue(s.manifest.name.endswith(f"{plat}.toml"))
            self.assertEqual(s.toolbox_dir.name, plat)
        self.assertIn("-ngl", load_settings(ROOT, platform="linux").brain.extra_server_args)
        self.assertEqual(load_settings(ROOT, platform="windows").brain.extra_server_args, [])
        self.assertTrue(load_settings(ROOT, platform="windows").brain.server_exe.endswith("llama-server.exe"))

    def test_rejects_path_escaping_toolbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = write(Path(tmp), "t.toml", "[[tool]]\nid='bad'\nname='Bad'\nkind='gui'\npath='..\\\\..\\\\x.exe'\nlicense='x'\n")
            with self.assertRaises(ManifestError):
                load_manifest(m, Path(tmp) / "Toolbox")

    def test_command_must_be_bare(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = write(Path(tmp), "t.toml", "[[tool]]\nid='x'\nname='X'\nkind='gui'\ncommand='/bin/sh'\n")
            with self.assertRaises(ManifestError):
                load_manifest(m, Path(tmp))


class GateTests(unittest.TestCase):
    def test_levels(self):
        self.assertTrue(gate().allow_action("t", "read", "d")[0])
        self.assertFalse(gate("n").allow_action("t", "change", "d")[0])
        self.assertTrue(gate("y").allow_action("t", "change", "d")[0])
        self.assertFalse(gate("y").allow_action("t", "destructive", "d")[0])
        self.assertTrue(gate("I ACCEPT THE RISK").allow_action("t", "destructive", "d")[0])

    def test_web_approver_gets_structured_request(self):
        seen = []
        g = Gatekeeper(SAFETY, approver=lambda req: seen.append(req) or "I ACCEPT THE RISK")
        self.assertTrue(g.allow_action("wipe", "destructive", "erases", "cmd x")[0])
        self.assertEqual(seen[0]["phrase"], "I ACCEPT THE RISK")
        self.assertEqual(seen[0]["command"], "cmd x")


@unittest.skipIf(os.name == "nt", "uses POSIX shell scripts as fake tools")
class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.toolbox = base / "Toolbox"
        (self.toolbox / "Drives").mkdir(parents=True)
        report = {"model_name": "Fake SSD", "smart_status": {"passed": True},
                  "temperature": {"current": 41}, "power_on_time": {"hours": 1234},
                  "ata_smart_attributes": {"table": [{"id": 5, "raw": {"value": 8}}, {"id": 199, "raw": {"value": 3}}]}}
        exe = self.toolbox / "Drives" / "fake_smart"
        exe.write_text("#!/bin/sh\ncat <<'EOF'\n" + json.dumps(report) + "\nEOF\nexit 4\n")
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
        echo = self.toolbox / "Drives" / "echoargs"
        echo.write_text('#!/bin/sh\necho "$@" > "$(dirname "$0")/args.txt"\n')
        echo.chmod(echo.stat().st_mode | stat.S_IEXEC)
        self.manifest = write(base, "t.toml", """
[[tool]]
id = "smart"
name = "SMART"
kind = "cli"
path = 'Drives\\fake_smart'
parser = "smartctl_json"
[tool.presets]
full = ["-a", "-j"]

[[tool]]
id = "gui"
name = "GUI with args"
kind = "gui"
path = "Drives/echoargs"
risk = "destructive"
[tool.presets]
open = ["-e", "testdisk"]
""")

    def tearDown(self):
        self.tmp.cleanup()

    def test_cli_output_is_parsed(self):
        res = Runner(load_manifest(self.manifest, self.toolbox), gate(), 6000).run("smart", "full")
        self.assertTrue(res["ok"])
        flags = " ".join(res["summary"]["flags"])
        self.assertIn("reallocated_sectors=8", flags)
        self.assertIn("cable", flags)

    def test_gui_gets_open_args_after_approval(self):
        r = Runner(load_manifest(self.manifest, self.toolbox), gate("I ACCEPT THE RISK"), 6000)
        self.assertTrue(r.run("gui")["ok"])
        args = self.toolbox / "Drives" / "args.txt"
        for _ in range(50):
            if args.exists():
                break
            time.sleep(0.05)
        self.assertEqual(args.read_text().strip(), "-e testdisk")

    def test_declined_and_bad_presets(self):
        r = Runner(load_manifest(self.manifest, self.toolbox), gate("y"), 6000)
        self.assertIn("declined", r.run("gui")["error"])
        self.assertFalse(r.run("smart", "rm -rf")["ok"])
        self.assertFalse(r.run("nope")["ok"])


class ParserTests(unittest.TestCase):
    def test_nvme_wear_and_spare(self):
        out = smartctl_json(json.dumps({"smart_status": {"passed": True}, "nvme_smart_health_information_log": {
            "critical_warning": 0, "percentage_used": 95, "available_spare": 5,
            "available_spare_threshold": 10, "media_errors": 0}}))
        self.assertEqual(out["verdict"], "attention")
        self.assertEqual(smartctl_json(json.dumps({"smart_status": {"passed": True}}))["verdict"], "no red flags")
        self.assertFalse(smartctl_json("not json")["parsed"])

    def test_clip(self):
        c = clip("A" * 5000 + "Z" * 5000, 1000)
        self.assertTrue(c.startswith("A") and c.endswith("Z") and "trimmed" in c)


class WindowsRepairTests(unittest.TestCase):
    def test_install_detection_and_dumps(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "D"
            (d / "Windows/System32/config").mkdir(parents=True)
            (d / "Windows/System32/config/SYSTEM").write_bytes(b"x")
            (d / "Windows/Minidump").mkdir()
            (d / "Windows/Minidump/1.dmp").write_bytes(b"x" * 4096)
            (d / "Users/josiah").mkdir(parents=True)
            (d / "Users/Public").mkdir()
            self.assertEqual(windows_installs([d])["data"][0]["user_profiles"], ["josiah"])
            self.assertEqual(crash_dumps([d])["count"], 1)

    def test_targets_and_commands(self):
        mk = lambda **kw: repairs.Repairer(gate("y"), 6000, dry_run=True, backup_dir="/cases/job/backup",
                                           installs_fn=lambda: {"D:": Path("D:/")}, **kw)
        self.assertFalse(mk().run("filesystem_check", "C:")["ok"])
        sfc = mk().run("system_files_repair", "d:")["would_run"]
        self.assertIn("/offwindir=D:\\Windows", sfc)
        backup = mk().run("backup_user_files", "D:")["would_run"]
        self.assertEqual(backup[0], "robocopy.exe")
        self.assertIn("AppData", backup)
        r = mk(repair_source=r"E:\src\install.wim:1")
        self.assertIn("/LimitAccess", r.run("component_store_repair", "D:")["would_run"])
        self.assertNotIn("/LimitAccess", r.run("component_store_scan", "D:")["would_run"])


class LinuxRepairTests(unittest.TestCase):
    DEVICES = {
        "/dev/sda": {"path": "/dev/sda", "type": "disk", "fstype": None},
        "/dev/sda3": {"path": "/dev/sda3", "type": "part", "fstype": "ntfs"},
        "/dev/nvme0n1p3": {"path": "/dev/nvme0n1p3", "type": "part", "fstype": "BitLocker"},
    }

    def mk(self, answer="y", secret="", dry=True):
        return repairs_linux.Repairer(gate(answer, secret), 6000, dry_run=dry,
                                      devices_fn=lambda: self.DEVICES, backup_dir=tempfile.gettempdir())

    def test_target_rules(self):
        self.assertIn("not a detected", self.mk().run("ntfs_check", "/dev/sdz1")["error"])
        self.assertIn("whole disk", self.mk().run("image_disk", "/dev/sda3")["error"])
        self.assertIn("ntfs only", self.mk().run("ntfs_fix", "/dev/sda")["error"])
        img = self.mk().run("image_disk", "/dev/sda")["would_run"]
        self.assertEqual(img[:3], ["ddrescue", "-n", "/dev/sda"])

    def test_bitlocker_key_never_in_preview_or_output(self):
        res = self.mk().run("unlock_bitlocker", "/dev/nvme0n1p3")
        self.assertIn("-p<hidden>", res["would_run"])
        self.assertFalse(any("123456" in a for a in res["would_run"]))


class MacRepairTests(unittest.TestCase):
    def test_volume_rules(self):
        vols = {"disk3s5": {"id": "disk3s5", "type": "volume", "mount": "/System/Volumes/Data"}}
        r = repairs_mac.Repairer(gate("y"), 6000, dry_run=True, volumes_fn=lambda: vols)
        self.assertEqual(r.run("verify_volume", "/dev/disk3s5")["would_run"], ["diskutil", "verifyVolume", "disk3s5"])
        self.assertFalse(r.run("repair_volume", "disk9")["ok"])


class FakeModel(BaseHTTPRequestHandler):
    script: list = []
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeModel.seen.append(body)
        data = json.dumps({"choices": [{"message": FakeModel.script.pop(0)}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class AgentTests(unittest.TestCase):
    def test_tool_round_trip_vision_and_think_stripping(self):
        FakeModel.script = [
            {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function",
             "function": {"name": "look_at_screen", "arguments": "{\"question\": \"errors?\"}"}}]},
            {"role": "assistant", "content": "<think>hmm</think>Drive D: has 8 reallocated sectors."},
        ]
        FakeModel.seen = []
        srv = HTTPServer(("127.0.0.1", 0), FakeModel)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        calls = []

        def dispatch(name, args):
            calls.append(name)
            return {"ok": True, "_image_message": {"role": "user", "content": [{"type": "text", "text": "img"}]}}

        settings = SimpleNamespace(brain=SimpleNamespace(temperature=0.5, max_tool_rounds=4))
        agent = Agent(f"http://127.0.0.1:{srv.server_port}/v1", settings, dispatch, log=lambda *_: None,
                      vision=True, platform="linux")
        reply = agent.ask("check the screen")
        srv.shutdown()
        srv.server_close()
        self.assertEqual(reply, "Drive D: has 8 reallocated sectors.")
        self.assertEqual(calls, ["look_at_screen"])
        second = FakeModel.seen[1]["messages"]
        self.assertEqual([m["role"] for m in second][-2:], ["tool", "user"])
        self.assertIn("Linux live system", FakeModel.seen[0]["messages"][0]["content"])

    def test_schemas_follow_platform(self):
        for plat in ("windows", "linux", "mac"):
            p = load_platform(plat)
            tools = build_tool_schemas(list(p.PROBES), list(p.ACTIONS), plat)
            enum = tools[3]["function"]["parameters"]["properties"]["action"]["enum"]
            self.assertEqual(sorted(enum), sorted(p.ACTIONS))
            self.assertIn("backup_user_files", enum)


class WebTests(unittest.TestCase):
    """Drives the real web server against a dry-run session on this machine's platform."""

    def setUp(self):
        from wl.server import WebApp
        from wl.session import Session
        self.tmp = tempfile.TemporaryDirectory()
        settings = load_settings(ROOT, {"mode": "off", "dry_run": True})
        settings.cases_dir = Path(self.tmp.name)
        self.app = WebApp(settings, lambda approver, log: Session(settings, label="Web test", approver=approver, log=log))
        self.app.serve("127.0.0.1", 0)
        self.base = f"http://127.0.0.1:{self.app.httpd.server_address[1]}"

    def tearDown(self):
        self.app.shutdown()
        self.tmp.cleanup()

    def call(self, path, body=None, token=True):
        req = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json",
                                              **({"X-Token": self.app.token} if token else {})})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())

    def wait_for(self, kind, after=0, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            for ev in self.call(f"/api/events?after={after}")["events"]:
                if ev["kind"] == kind:
                    return ev
            time.sleep(0.05)
        self.fail(f"no {kind} event")

    def test_page_and_token(self):
        with urllib.request.urlopen(self.base + "/", timeout=5) as r:
            self.assertIn(b"Fresh Flash", r.read())
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.call("/api/state", token=False)
        self.assertEqual(cm.exception.code, 403)
        st = self.call("/api/state")
        self.assertEqual(st["brain"], "off")
        self.assertTrue(st["probes"] and st["repairs"] and st["tools"])

    def test_chat_without_ai_and_notes(self):
        self.call("/api/chat", {"text": "hello"})
        ev = self.wait_for("assistant")
        self.assertIn("isn't running", ev["text"])
        self.call("/api/note", {"text": "Fan clogged", "kind": "finding"})
        self.assertEqual(self.call("/api/state")["case"]["findings"], ["Fan clogged"])

    def test_approval_round_trip_through_browser(self):
        session = self.app.session
        repairer = session.repairer
        target = {"windows": "D:", "linux": "/dev/sda", "mac": "disk3s5"}[session.s.platform]
        fakes = {"windows": ("installs_fn", lambda: {"D:": Path("D:/")}),
                 "linux": ("devices_fn", lambda: {"/dev/sda": {"path": "/dev/sda", "type": "disk", "fstype": None}}),
                 "mac": ("volumes_fn", lambda: {"disk3s5": {"id": "disk3s5", "type": "volume", "mount": "/"}})}
        attr, fn = fakes[session.s.platform]
        setattr(repairer, attr, fn)
        action = "image_disk" if session.s.platform == "linux" else "backup_user_files"
        self.call("/api/repair", {"action": action, "target": target})
        ev = self.wait_for("approval")
        self.call("/api/answer", {"id": ev["request"]["id"], "answer": "yes"})
        res = self.wait_for("result", after=ev["id"])
        self.assertTrue(res["result"]["ok"], res)
        self.assertTrue(res["result"]["dry_run"])


class CaseFileTests(unittest.TestCase):
    def test_report_written_and_escaped(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = CaseFile(Path(tmp), "Smith <laptop>")
            c.add_finding("Drive has <8> bad sectors")
            page = c.write_report().read_text(encoding="utf-8")
            self.assertIn("&lt;8&gt;", page)
            self.assertIn("Fresh Flash", page)


if __name__ == "__main__":
    unittest.main()
