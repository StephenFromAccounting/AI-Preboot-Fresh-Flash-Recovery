"""Toolbox manifest: every external program the assistant may use is declared in
config/toolbox-<platform>.toml. The AI can only pick a tool id and one of its named presets;
it can never invent a path or pass free-form arguments."""

from __future__ import annotations

import shutil
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .parsers import PARSERS
from .util import IS_WINDOWS, clip, run_capture

RISKS = ("read", "change", "destructive")
KINDS = ("gui", "cli")


@dataclass
class Tool:
    id: str
    name: str
    category: str
    kind: str
    path: str
    risk: str
    description: str
    presets: dict[str, list[str]] = field(default_factory=dict)
    timeout: int = 300
    parser: str = ""
    license: str = ""
    license_note: str = ""
    full_path: Path | None = None

    @property
    def installed(self) -> bool:
        return self.full_path is not None and self.full_path.exists()

    def summary(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "kind": self.kind,
            "risk": self.risk,
            "installed": self.installed,
            "presets": sorted(self.presets) if self.kind == "cli" else ["open"],
            "description": self.description,
            "license": self.license,
            "license_note": self.license_note,
        }


class ManifestError(ValueError):
    pass


def load_manifest(manifest: Path, toolbox_dir: Path) -> dict[str, Tool]:
    with open(manifest, "rb") as fh:
        data = tomllib.load(fh)
    tools: dict[str, Tool] = {}
    for raw in data.get("tool", []):
        try:
            tool = Tool(
                id=raw["id"],
                name=raw["name"],
                category=raw.get("category", "Misc"),
                kind=raw["kind"],
                path=raw.get("path", ""),
                risk=raw.get("risk", "read"),
                description=raw.get("description", ""),
                presets={k: list(v) for k, v in raw.get("presets", {}).items()},
                timeout=int(raw.get("timeout", 300)),
                parser=raw.get("parser", ""),
                license=raw.get("license", ""),
                license_note=raw.get("license_note", ""),
            )
        except KeyError as exc:
            raise ManifestError(f"Tool entry missing field {exc}: {raw}") from None
        if tool.kind not in KINDS:
            raise ManifestError(f"{tool.id}: kind must be one of {KINDS}")
        if tool.risk not in RISKS:
            raise ManifestError(f"{tool.id}: risk must be one of {RISKS}")
        if tool.kind == "cli" and not tool.presets:
            raise ManifestError(f"{tool.id}: cli tools need at least one preset")
        if tool.parser and tool.parser not in PARSERS:
            raise ManifestError(f"{tool.id}: unknown parser '{tool.parser}'")
        if tool.id in tools:
            raise ManifestError(f"Duplicate tool id: {tool.id}")
        command = raw.get("command", "")
        if bool(command) == bool(tool.path):
            raise ManifestError(f"{tool.id}: set exactly one of 'path' (Toolbox file) or 'command' (system program)")
        if command:
            # System program built into the live OS, looked up on PATH. Bare names only.
            if "/" in command or "\\" in command:
                raise ManifestError(f"{tool.id}: 'command' must be a bare program name")
            found = shutil.which(command)
            tool.full_path = Path(found) if found else Path("/usr/bin") / command
        else:
            rel = Path(*tool.path.replace("\\", "/").split("/"))
            candidate = (toolbox_dir / rel).resolve()
            # Refuse paths that escape the toolbox folder.
            if toolbox_dir.resolve() not in candidate.parents:
                raise ManifestError(f"{tool.id}: path leaves the Toolbox folder")
            tool.full_path = candidate
        tools[tool.id] = tool
    return tools


class Gatekeeper:
    """Asks the human (never the model) before anything that changes the machine.

    Console mode uses ask/say. The web interface passes `approver`, a callable that takes a
    request dict and blocks until the technician answers in the browser (returns their text).
    """

    def __init__(self, safety, ask=input, say=print, approver=None):
        self.safety = safety
        self.ask = ask
        self.say = say
        self.approver = approver

    def allow(self, tool: Tool, preset: str) -> tuple[bool, str]:
        args = " ".join(tool.presets.get(preset, []))
        return self.allow_action(tool.name, tool.risk, tool.description, args)

    def allow_action(self, name: str, risk: str, description: str, command: str = "") -> tuple[bool, str]:
        if risk not in self.safety.confirm_risks:
            return True, "auto-approved (read-only)"
        phrase = self.safety.destructive_phrase
        try:
            if self.approver is not None:
                answer = self.approver({"kind": "approve", "name": name, "risk": risk,
                                        "description": description, "command": command,
                                        "phrase": phrase if risk == "destructive" else ""})
            else:
                self.say("")
                self.say(f"  !! APPROVAL NEEDED: {name} [{risk.upper()}]")
                self.say(f"  !! {description}")
                if command:
                    self.say(f"  !! Command: {command}")
                prompt = f"  Type '{phrase}' to continue: " if risk == "destructive" else "  Allow? [y/N]: "
                answer = self.ask(prompt)
        except EOFError:
            answer = ""
        answer = (answer or "").strip()
        ok = answer == phrase if risk == "destructive" else answer.lower() in ("y", "yes")
        return ok, "approved by technician" if ok else "declined by technician"

    def secret(self, prompt: str) -> str:
        """Ask the technician for something the AI must never see (e.g. a BitLocker key)."""
        try:
            if self.approver is not None:
                return (self.approver({"kind": "secret", "name": prompt}) or "").strip()
            import getpass
            return getpass.getpass(f"  {prompt}: ").strip()
        except (EOFError, KeyboardInterrupt):
            return ""


class Runner:
    def __init__(self, tools: dict[str, Tool], gate: Gatekeeper, output_limit: int, dry_run=False):
        self.tools = tools
        self.gate = gate
        self.output_limit = output_limit
        self.dry_run = dry_run

    def catalogue(self) -> list[dict]:
        return [t.summary() for t in self.tools.values()]

    def run(self, tool_id: str, preset: str = "open") -> dict:
        tool = self.tools.get(tool_id)
        if tool is None:
            return {"ok": False, "error": f"Unknown tool '{tool_id}'. Call list_toolbox first."}
        if not tool.installed:
            return {"ok": False, "error": f"{tool.name} is not on this drive (expected {tool.full_path})."}
        if tool.kind == "cli" and preset not in tool.presets:
            return {"ok": False, "error": f"Unknown preset '{preset}'. Valid: {sorted(tool.presets)}"}

        allowed, why = self.gate.allow(tool, preset)
        if not allowed:
            return {"ok": False, "error": f"Not run: {why}."}

        args = tool.presets.get(preset, [])
        cmd = [str(tool.full_path), *args]
        if self.dry_run:
            return {"ok": True, "dry_run": True, "would_run": cmd}

        if tool.kind == "gui":
            try:
                flags = subprocess.DETACHED_PROCESS if IS_WINDOWS else 0
                subprocess.Popen(cmd, cwd=str(tool.full_path.parent), creationflags=flags)
            except OSError as exc:
                return {"ok": False, "error": f"{tool.name} would not start here: {exc}"}
            return {"ok": True, "launched": tool.name,
                    "note": "GUI opened on screen; ask the technician what it shows."}

        code, out = run_capture(cmd, timeout=tool.timeout, cwd=str(tool.full_path.parent))
        result = {"ok": code == 0, "exit_code": code}
        if tool.parser:
            summary = PARSERS[tool.parser](out)
            if summary.get("parsed"):
                result["summary"] = summary
                # smartctl uses bit flags in its exit code; a parsed report is still a result
                result["ok"] = True
                return result
        result["output"] = clip(out, self.output_limit)
        return result
