#!/usr/bin/env python3
"""Lay out and fill a Ventoy USB stick for AI Preboot Fresh Flash Recovery.
Works on Windows, macOS and Linux with any Python 3.11+.

    python prepare_drive.py --drive E:\\                        (Windows)
    python3 prepare_drive.py --drive /Volumes/Ventoy            (macOS)
    python3 prepare_drive.py --drive /media/$USER/Ventoy        (Linux)

Add any of these to install components (all optional, run again any time to update):
    --python-windows  python-3.x-embed-amd64.zip                (python.org)
    --python-mac      cpython-3.x-aarch64-apple-darwin-install_only.tar.gz  (python-build-standalone)
    --engine-windows  llama-bXXXX-bin-win-cpu-x64.zip           (llama.cpp releases)
    --engine-linux    llama-bXXXX-bin-ubuntu-vulkan-x64.tar.gz
    --engine-mac      llama-bXXXX-bin-macos-arm64.tar.gz
    --model           Qwen3.5-4B-Q4_K_M.gguf
    --mmproj          mmproj file matching the model (turns on vision)
    --iso-pe          FreshFlash-PE.iso       --iso-linux  FreshFlash-Linux.iso

Your edited config files, tools and cases are never overwritten.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
CATEGORIES = ["Inspect", "Drives", "Rescue", "Defend", "Connect", "Workshop"]
ENGINE_NAMES = {"windows-x64": "llama-server.exe", "linux-x64": "llama-server", "macos-arm64": "llama-server"}


def say(msg: str) -> None:
    print(f"==> {msg}")


def extract(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
    else:
        with tarfile.open(archive) as t:
            t.extractall(dest, filter="data")


def install_engine(archive: Path, target: Path, exe_name: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        extract(archive, Path(tmp))
        found = next(Path(tmp).rglob(exe_name), None)
        if found is None:
            sys.exit(f"{exe_name} not found inside {archive}")
        target.mkdir(parents=True, exist_ok=True)
        for item in found.parent.iterdir():
            dest = target / item.name
            if item.is_dir():
                shutil.copytree(item, dest, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dest)


def install_python_mac(archive: Path, target: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        extract(archive, Path(tmp))
        py = next(Path(tmp).rglob("bin/python3"), None)
        if py is None:
            sys.exit(f"bin/python3 not found inside {archive}")
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(py.parent.parent, target, symlinks=True)


def set_setting(settings: Path, key: str, value: str) -> None:
    text = settings.read_text(encoding="utf-8")
    text, n = re.subn(rf"(?m)^{key} = .*$", f'{key} = "{value}"', text, count=1)
    if n:
        settings.write_text(text, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Prepare a Fresh Flash USB stick")
    ap.add_argument("--drive", required=True, help="the Ventoy data partition (drive letter or mount point)")
    for opt in ("python-windows", "python-mac", "engine-windows", "engine-linux", "engine-mac",
                "model", "mmproj", "iso-pe", "iso-linux"):
        ap.add_argument(f"--{opt}", type=Path)
    ap.add_argument("--replace-ventoy-config", action="store_true",
                    help="overwrite an existing ventoy/ventoy.json")
    a = ap.parse_args()

    drive = Path(a.drive)
    if not drive.exists():
        sys.exit(f"{drive} not found")
    ff = drive / "FreshFlash"

    say("Creating folders")
    folders = ["Boot", "Cases", "Drivers/windows", "Toolbox/linux",
               "FreshFlash/app", "FreshFlash/config", "FreshFlash/models", "FreshFlash/runtime",
               *[f"FreshFlash/engine/{e}" for e in ENGINE_NAMES],
               *[f"Toolbox/windows/{c}" for c in CATEGORIES], *[f"Toolbox/mac/{c}" for c in CATEGORIES]]
    for f in folders:
        (drive / f).mkdir(parents=True, exist_ok=True)

    say("Copying app (always refreshed)")
    shutil.rmtree(ff / "app", ignore_errors=True)
    shutil.copytree(SRC / "app", ff / "app", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in ("launch.cmd", "launch.sh"):
        shutil.copy2(SRC / "drive" / name, ff / name)

    for cfg in sorted((SRC / "config").glob("*.toml")):
        dest = ff / "config" / cfg.name
        if dest.exists():
            print(f"    keeping your {cfg.name}")
        else:
            shutil.copy2(cfg, dest)

    ventoy_json = drive / "ventoy" / "ventoy.json"
    if ventoy_json.exists() and not a.replace_ventoy_config:
        print("    keeping your ventoy/ventoy.json (use --replace-ventoy-config to overwrite)")
        shutil.copytree(SRC / "drive" / "ventoy" / "themes", drive / "ventoy" / "themes", dirs_exist_ok=True)
    else:
        say("Installing Ventoy menu config and theme")
        shutil.copytree(SRC / "drive" / "ventoy", drive / "ventoy", dirs_exist_ok=True)

    if a.python_windows:
        say("Unpacking Windows Python (embeddable)")
        extract(a.python_windows, ff / "runtime" / "python-windows")
    if a.python_mac:
        say("Unpacking macOS Python (standalone)")
        install_python_mac(a.python_mac, ff / "runtime" / "python-macos")
    for flag, os_dir in (("engine_windows", "windows-x64"), ("engine_linux", "linux-x64"), ("engine_mac", "macos-arm64")):
        archive = getattr(a, flag)
        if archive:
            say(f"Installing llama-server for {os_dir}")
            install_engine(archive, ff / "engine" / os_dir, ENGINE_NAMES[os_dir])

    settings = ff / "config" / "settings.toml"
    if a.model:
        say("Copying model (large file, be patient)")
        shutil.copy2(a.model, ff / "models" / a.model.name)
        set_setting(settings, "model_file", f"models/{a.model.name}")
    if a.mmproj:
        say("Copying vision projector")
        shutil.copy2(a.mmproj, ff / "models" / a.mmproj.name)
        set_setting(settings, "mmproj_file", f"models/{a.mmproj.name}")

    for iso, name in ((a.iso_pe, "FreshFlash-PE.iso"), (a.iso_linux, "FreshFlash-Linux.iso")):
        if iso:
            say(f"Copying {name}")
            shutil.copy2(iso, drive / "Boot" / name)

    say("Self-check (for the OS you're running this on)")
    subprocess.run([sys.executable, str(ff / "app" / "freshflash.py"), "--check", "--root", str(ff)])
    print(f"\nDrive ready. Put tools in {drive / 'Toolbox'}/<os>/<category>/ and check the "
          f"file names in FreshFlash/config/toolbox-<os>.toml.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
