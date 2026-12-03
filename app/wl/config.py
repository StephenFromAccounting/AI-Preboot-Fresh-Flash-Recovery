"""Settings. Everything is relative to the FreshFlash folder on the USB drive.

Drive layout (see README):
    <USB>/FreshFlash/   app, config, engine/<os>, models, runtime
    <USB>/Toolbox/<os>/  third-party tools for that OS
    <USB>/Cases/         one folder per job
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# llama-server build folder and file name per platform
ENGINE_DEFAULTS = {
    "windows": r"engine\windows-x64\llama-server.exe",
    "linux": "engine/linux-x64/llama-server",
    "mac": "engine/macos-arm64/llama-server",
}


@dataclass
class BrainSettings:
    mode: str = "local"                      # local | remote | off
    local_port: int = 8080
    remote_endpoint: str = ""                # e.g. http://192.168.1.50:8080/v1
    remote_vision: bool = False              # true if the remote model accepts images
    server_exe: str = ""                     # empty = ENGINE_DEFAULTS for this platform
    model_file: str = "models/MODEL_PLACEHOLDER.gguf"
    mmproj_file: str = ""                    # vision projector .gguf; empty = text only
    context: int = 8192
    threads: int = 0                         # 0 = let llama-server decide
    temperature: float = 0.6
    max_tool_rounds: int = 6
    startup_timeout: int = 240               # seconds to wait for the model to load
    extra_server_args: list[str] = field(default_factory=list)


@dataclass
class SafetySettings:
    confirm_risks: list[str] = field(default_factory=lambda: ["change", "destructive"])
    destructive_phrase: str = "I ACCEPT THE RISK"
    dry_run: bool = False


@dataclass
class UISettings:
    port: int = 8765
    listen: str = "127.0.0.1"                # "0.0.0.0" lets a phone on the same network connect
    open_browser: bool = True


@dataclass
class Settings:
    root: Path
    toolbox_dir: Path
    cases_dir: Path
    manifest: Path
    brain: BrainSettings
    safety: SafetySettings
    ui: UISettings
    platform: str = "windows"
    output_limit: int = 6000                 # chars of tool output handed to the model
    repair_source: str = ""                  # e.g. E:\Boot\win11\sources\install.wim:1

    def resolve(self, rel: str) -> Path:
        p = Path(rel.replace("\\", "/").replace("/", os.sep))
        return p if p.is_absolute() else self.root / p


def _split_per_os(section: dict, platform: str) -> dict:
    """[x.linux] / [x.windows] / [x.mac] tables override the shared [x] values."""
    raw = dict(section)
    per_os = {k: raw.pop(k) for k in ("linux", "windows", "mac") if isinstance(raw.get(k), dict)}
    raw.update(per_os.get(platform, {}))
    return raw


def load_settings(root: Path, overrides: dict | None = None, platform: str | None = None) -> Settings:
    from .platform import current_platform, load_platform

    platform = platform or current_platform()
    cfg_path = root / "config" / "settings.toml"
    data: dict = {}
    if cfg_path.exists():
        with open(cfg_path, "rb") as fh:
            data = tomllib.load(fh)
    overrides = overrides or {}

    brain = BrainSettings(**_split_per_os(data.get("brain", {}), platform))
    if not brain.server_exe:
        brain.server_exe = ENGINE_DEFAULTS[platform]
    safety = SafetySettings(**data.get("safety", {}))
    ui = UISettings(**_split_per_os(data.get("ui", {}), platform))
    paths = data.get("paths", {})

    drive_top = root.parent
    toolbox = Path(paths.get("toolbox", str(drive_top / "Toolbox"))) / platform
    cases = Path(paths.get("cases", str(drive_top / "Cases")))

    s = Settings(
        root=root,
        toolbox_dir=toolbox,
        cases_dir=cases,
        manifest=root / "config" / load_platform(platform).MANIFEST,
        brain=brain,
        safety=safety,
        ui=ui,
        platform=platform,
        output_limit=int(data.get("output_limit", 6000)),
        repair_source=str(data.get("repair_source", "")),
    )
    if overrides.get("mode"):
        s.brain.mode = overrides["mode"]
    if overrides.get("remote"):
        s.brain.mode = "remote"
        s.brain.remote_endpoint = overrides["remote"]
    if overrides.get("dry_run"):
        s.safety.dry_run = True
    if overrides.get("listen"):
        s.ui.listen = overrides["listen"]
    if overrides.get("no_browser"):
        s.ui.open_browser = False
    return s
