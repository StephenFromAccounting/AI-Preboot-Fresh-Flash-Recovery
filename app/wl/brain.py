"""The brain: talks to any OpenAI-compatible chat endpoint. By default that is a
llama-server process started from the USB drive, so no internet or API key is needed."""

from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.error
import urllib.request

from .util import IS_WINDOWS

BASE_PROMPT = """You are Fresh Flash, the assistant in AI Preboot Fresh Flash Recovery: a calm, precise PC repair assistant working beside a \
technician. You run from a USB repair drive. {where}

How to work:
- Gather facts before giving advice. Use run_probe first; it is fast and always available.
- Use list_toolbox to see which extra tools are available. Only use tools marked installed.
- Prefer read-only steps. Anything marked change or destructive needs the technician's approval; \
the console asks them, not you. If they decline, suggest an alternative.
- GUI tools open on screen: if look_at_screen is available use it, otherwise ask the technician.
- {repair_rule}
- Back up customer data before any change to their disk.
- Record each confirmed problem with record_finding, and each fix with record_action.
- Never claim you fixed or verified something unless a tool result shows it.
- Keep replies short: what you found, what it means, the next step."""

PLATFORM_TEXT = {
    "windows": dict(
        where="Usually you are inside WinPE, so the customer's Windows install is offline on another drive letter.",
        repair_rule="offline_repair fixes the offline Windows install from outside it. Always run the "
                    "read-only check (component_store_scan, system_files_verify, filesystem_check) before a fix.",
        target_desc="Drive letter of the Windows install, e.g. D:",
    ),
    "mac": dict(
        where="You are running on a Mac that still starts macOS (Mac assist mode). Disks are identified "
              "like disk3s5 from run_probe disks.",
        repair_rule="offline_repair: always run verify_volume before repair_volume, and remember the "
                    "startup volume can only be repaired from macOS Recovery.",
        target_desc="Volume identifier from run_probe disks, e.g. disk3s5",
    ),
    "linux": dict(
        where="You are inside the FreshFlash Linux live system. The customer's disks are block devices "
              "like /dev/sda2 or /dev/nvme0n1p3; Windows partitions are not mounted until you ask.",
        repair_rule="offline_repair works on a partition from run_probe disks. Use ntfs_check before ntfs_fix, "
                    "and for a failing drive image it (image_disk) before anything else touches it.",
        target_desc="Block device from run_probe disks, e.g. /dev/sda2",
    ),
}


def system_prompt(platform: str) -> str:
    t = PLATFORM_TEXT[platform]
    return BASE_PROMPT.format(where=t["where"], repair_rule=t["repair_rule"])


def build_tool_schemas(probe_names, repair_actions, platform: str, vision: bool = False) -> list[dict]:
    target_desc = PLATFORM_TEXT[platform]["target_desc"]
    tools = [
        {"type": "function", "function": {
            "name": "run_probe",
            "description": "Run a built-in read-only check of this PC.",
            "parameters": {"type": "object", "properties": {
                "name": {"type": "string", "enum": sorted(probe_names)}},
                "required": ["name"]}}},
        {"type": "function", "function": {
            "name": "list_toolbox",
            "description": "List the repair tools available, with install status, risk and presets.",
            "parameters": {"type": "object", "properties": {}}}},
        {"type": "function", "function": {
            "name": "run_tool",
            "description": "Run a toolbox tool. For CLI tools pick a preset from list_toolbox; GUI tools use preset 'open'.",
            "parameters": {"type": "object", "properties": {
                "tool_id": {"type": "string"},
                "preset": {"type": "string"}},
                "required": ["tool_id"]}}},
        {"type": "function", "function": {
            "name": "offline_repair",
            "description": "Run a built-in repair or rescue action on the customer's disk.",
            "parameters": {"type": "object", "properties": {
                "action": {"type": "string", "enum": sorted(repair_actions)},
                "drive": {"type": "string", "description": target_desc}},
                "required": ["action", "drive"]}}},
        {"type": "function", "function": {
            "name": "record_finding",
            "description": "Save a confirmed problem to the job report, in one plain sentence.",
            "parameters": {"type": "object", "properties": {"text": {"type": "string"}},
                           "required": ["text"]}}},
        {"type": "function", "function": {
            "name": "record_action",
            "description": "Save a completed repair action to the job report, in one plain sentence.",
            "parameters": {"type": "object", "properties": {"text": {"type": "string"}},
                           "required": ["text"]}}},
    ]
    if vision:
        tools.append(VISION_SCHEMA)
    return tools


VISION_SCHEMA = {"type": "function", "function": {
    "name": "look_at_screen",
    "description": "Take a screenshot of the current screen (e.g. an open GUI tool) and look at it.",
    "parameters": {"type": "object", "properties": {
        "question": {"type": "string", "description": "What to look for in the screenshot."}}}}}

THINK_RE = re.compile(r"<think>.*?</think>", re.S)


class BrainError(RuntimeError):
    pass


def _http_json(url: str, payload: dict | None = None, timeout: float = 30) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class LocalServer:
    """Starts and stops llama-server from the drive."""

    def __init__(self, settings, log=print):
        self.s = settings
        self.log = log
        self.proc: subprocess.Popen | None = None

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.s.brain.local_port}"

    def healthy(self) -> bool:
        try:
            with urllib.request.urlopen(self.base + "/health", timeout=3) as r:
                return r.status == 200
        except (urllib.error.URLError, OSError):
            return False

    def start(self) -> str:
        b = self.s.brain
        exe = self._runnable(self.s.resolve(b.server_exe))
        model = self.s.resolve(b.model_file)
        if not exe.exists():
            raise BrainError(f"llama-server not found at {exe}")
        if not model.exists():
            raise BrainError(f"Model file not found at {model}")
        if self.healthy():
            return self.base + "/v1"
        cmd = [str(exe), "-m", str(model), "--jinja", "--host", "127.0.0.1",
               "--port", str(b.local_port), "-c", str(b.context)]
        if b.threads:
            cmd += ["-t", str(b.threads)]
        if b.mmproj_file:
            mmproj = self.s.resolve(b.mmproj_file)
            if mmproj.exists():
                cmd += ["--mmproj", str(mmproj)]
            else:
                self.log(f"[brain] Vision projector not found ({mmproj}); continuing text-only.")
        cmd += list(b.extra_server_args)
        log_path = self.s.root / "engine" / "server.log"
        flags = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0
        try:
            logf = open(log_path, "ab")
        except OSError:
            logf = subprocess.DEVNULL
        self.proc = subprocess.Popen(cmd, stdout=logf, stderr=logf, creationflags=flags)
        self.log(f"[brain] Loading model {model.name} (this can take a minute)...")
        deadline = time.time() + b.startup_timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise BrainError(f"llama-server exited early (code {self.proc.returncode}); see {log_path}")
            if self.healthy():
                return self.base + "/v1"
            time.sleep(2)
        self.stop()
        raise BrainError("Model did not finish loading in time.")

    def _runnable(self, exe):
        """USB sticks are often exFAT/FAT32 where the execute bit can't be trusted on Linux/macOS.
        If the engine isn't executable in place, copy its folder to a temp dir and chmod it."""
        import os
        import shutil
        import stat
        import tempfile
        from pathlib import Path
        if IS_WINDOWS or not exe.exists() or os.access(exe, os.X_OK):
            return exe
        dest = Path(tempfile.gettempdir()) / "freshflash-engine"
        shutil.copytree(exe.parent, dest, dirs_exist_ok=True)
        for f in dest.iterdir():
            if f.is_file():
                f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return dest / exe.name

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


class Agent:
    """Runs the chat + tool-call loop."""

    def __init__(self, endpoint: str, settings, dispatch, log=print, model="local", vision=False,
                 platform: str = "windows", probe_names=None, repair_actions=None):
        self.endpoint = endpoint.rstrip("/")
        self.vision = vision
        if probe_names is None or repair_actions is None:
            from .platform import load_platform
            plat = load_platform(platform)
            probe_names, repair_actions = list(plat.PROBES), list(plat.ACTIONS)
        self.tools = build_tool_schemas(probe_names, repair_actions, platform, vision)
        self.s = settings
        self.dispatch = dispatch          # callable(name, args) -> dict
        self.log = log
        self.model = model
        self.messages: list[dict] = [{"role": "system", "content": system_prompt(platform)}]

    def _complete(self) -> dict:
        payload = {
            "model": self.model,
            "messages": self.messages,
            "tools": self.tools,
            "temperature": self.s.brain.temperature,
            "stream": False,
        }
        try:
            reply = _http_json(self.endpoint + "/chat/completions", payload, timeout=600)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:500]
            raise BrainError(f"Model server error {exc.code}: {body}") from None
        except (urllib.error.URLError, OSError) as exc:
            raise BrainError(f"Cannot reach the model at {self.endpoint}: {exc}") from None
        try:
            return reply["choices"][0]["message"]
        except (KeyError, IndexError):
            raise BrainError(f"Unexpected reply from model server: {str(reply)[:300]}") from None

    def ask(self, text: str | None, preloaded: dict | None = None) -> str:
        if preloaded is not None:
            self.messages.append(preloaded)
        else:
            self.messages.append({"role": "user", "content": text})
        for _ in range(self.s.brain.max_tool_rounds):
            pending_images: list[dict] = []
            msg = self._complete()
            calls = msg.get("tool_calls") or []
            self.messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
            if not calls:
                return THINK_RE.sub("", msg.get("content") or "").strip() or "(no reply)"
            for call in calls:
                fn = call.get("function", {})
                name = fn.get("name", "")
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                self.log(f"  -> {name} {json.dumps(args) if args else ''}".rstrip())
                result = self.dispatch(name, args)
                image = result.pop("_image_message", None) if isinstance(result, dict) else None
                if image:
                    pending_images.append(image)
                self.messages.append({
                    "role": "tool",
                    "tool_call_id": call.get("id", name),
                    "content": json.dumps(result, ensure_ascii=False, default=str),
                })
            # Tool messages are text-only in the OpenAI format, so images follow as a user turn.
            self.messages.extend(pending_images)
        return "I hit my step limit for this question. Tell me which result to dig into next."
