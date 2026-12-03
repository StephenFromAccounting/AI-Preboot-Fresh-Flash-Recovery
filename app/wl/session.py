"""One repair job: settings, toolbox, repairs, case file and (optionally) the AI.
Both the console and the web interface drive the same Session."""

from __future__ import annotations

import threading

from .brain import Agent, BrainError, LocalServer
from .casefile import CaseFile
from .platform import load_platform
from .toolbox import Gatekeeper, Runner, load_manifest
from .vision import capture_screen, image_message


class Session:
    def __init__(self, settings, label: str = "", approver=None, log=print, ask=input, say=print):
        self.s = settings
        self.log = log
        self.plat = load_platform(settings.platform)
        self.case = CaseFile(settings.cases_dir, label)
        self.gate = Gatekeeper(settings.safety, ask=ask, say=say, approver=approver)
        self.tools = load_manifest(settings.manifest, settings.toolbox_dir)
        self.runner = Runner(self.tools, self.gate, settings.output_limit, settings.safety.dry_run)
        self.repairer = self.plat.Repairer.make(settings, self.gate, self.case)
        self.agent: Agent | None = None
        self.server: LocalServer | None = None
        self.brain_status = "off"
        self.lock = threading.Lock()       # one AI conversation turn at a time

    # ---- AI -----------------------------------------------------------------------
    def wake_ai(self) -> str:
        b = self.s.brain
        try:
            if b.mode == "local":
                self.brain_status = "loading"
                self.server = LocalServer(self.s, log=self.log)
                endpoint = self.server.start()
                vision = bool(b.mmproj_file) and self.s.resolve(b.mmproj_file).exists()
            elif b.mode == "remote":
                endpoint, vision = b.remote_endpoint, b.remote_vision
            else:
                self.brain_status = "off"
                return self.brain_status
            self.agent = Agent(endpoint, self.s, self.dispatch, log=self.log, vision=vision,
                               platform=self.s.platform, probe_names=list(self.plat.PROBES),
                               repair_actions=list(self.plat.ACTIONS))
            self.brain_status = "ready"
        except BrainError as exc:
            self.log(f"[brain] {exc}")
            self.brain_status = f"unavailable: {exc}"
            self.agent = None
        return self.brain_status

    def ask(self, text: str | None, image_path: str | None = None) -> str:
        if self.agent is None:
            return "The AI isn't running. Use the checks, repairs and tools directly."
        with self.lock:
            self.case.log("tech", text or f"[image] {image_path}")
            try:
                if image_path:
                    from pathlib import Path
                    msg, err = image_message(Path(image_path), text or "What does this image show that matters for the repair?")
                    if msg is None:
                        return f"[vision] {err}"
                    reply = self.agent.ask(None, preloaded=msg)
                else:
                    reply = self.agent.ask(text)
            except BrainError as exc:
                reply = f"[brain error] {exc}"
            self.case.log("assistant", reply)
            return reply

    # ---- direct actions (also used by the AI through dispatch) ------------------------
    def probe(self, name: str) -> dict:
        result = self.plat.run_probe(name)
        self.case.log("probe", {"name": name, "ok": result.get("ok")})
        return result

    def tool(self, tool_id: str, preset: str = "open") -> dict:
        result = self.runner.run(tool_id, preset or "open")
        tool = self.tools.get(tool_id)
        if result.get("ok") and not result.get("dry_run") and tool and tool.risk != "read":
            self.case.add_action(f"Ran {tool.name} ({preset or 'open'})")
        self.case.log("tool", {"id": tool_id, "preset": preset, "ok": result.get("ok")})
        return result

    def repair(self, action: str, target: str) -> dict:
        result = self.repairer.run(action, target)
        if result.get("ok") and not result.get("dry_run"):
            self.case.add_action(f"{action} on {target}")
        self.case.log("repair", {"action": action, "target": target, "ok": result.get("ok")})
        return result

    def dispatch(self, name: str, args: dict) -> dict:
        if name == "run_probe":
            return self.probe(str(args.get("name", "")))
        if name == "list_toolbox":
            return {"ok": True, "tools": self.runner.catalogue()}
        if name == "run_tool":
            return self.tool(str(args.get("tool_id", "")), str(args.get("preset") or "open"))
        if name == "offline_repair":
            return self.repair(str(args.get("action", "")), str(args.get("drive", "")))
        if name == "record_finding":
            self.case.add_finding(str(args.get("text", "")).strip())
            return {"ok": True}
        if name == "record_action":
            self.case.add_action(str(args.get("text", "")).strip())
            return {"ok": True}
        if name == "look_at_screen":
            shot, err = capture_screen(self.case.folder / "screens")
            if shot is None:
                return {"ok": False, "error": err}
            q = str(args.get("question") or "Describe what this screen shows that matters for the repair.")
            msg, err = image_message(shot, f"Screenshot {shot.name}. {q}")
            if msg is None:
                return {"ok": False, "error": err}
            return {"ok": True, "saved": str(shot), "_image_message": msg}
        return {"ok": False, "error": f"No such function '{name}'."}

    def state(self) -> dict:
        return {
            "platform": self.s.platform,
            "brain": self.brain_status,
            "vision": bool(self.agent and self.agent.vision),
            "dry_run": self.s.safety.dry_run,
            "case": {"label": self.case.label, "folder": str(self.case.folder), "saving": self.case.saving,
                     "findings": self.case.findings, "actions": self.case.actions},
            "probes": [{"name": k, "description": v[1]} for k, v in self.plat.PROBES.items()],
            "repairs": self.repairer.catalogue(),
            "tools": self.runner.catalogue(),
        }

    def close(self):
        if self.server:
            self.server.stop()
        return self.case.write_report()
