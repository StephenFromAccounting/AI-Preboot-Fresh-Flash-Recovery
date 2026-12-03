"""Picks the Windows (WinPE), Linux or macOS implementation of checks and repairs.
All three expose the same names: PROBES, run_probe, ACTIONS, Repairer."""

from __future__ import annotations

import sys
from types import SimpleNamespace

MANIFESTS = {"windows": "toolbox-windows.toml", "linux": "toolbox-linux.toml", "mac": "toolbox-mac.toml"}


def current_platform() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "mac"
    return "linux"


def load_platform(name: str | None = None) -> SimpleNamespace:
    name = name or current_platform()
    if name == "windows":
        from . import probes as p
        from . import repairs as r
    elif name == "linux":
        from . import probes_linux as p
        from . import repairs_linux as r
    elif name == "mac":
        from . import probes_mac as p
        from . import repairs_mac as r
    else:
        raise ValueError(f"Unknown platform {name!r}")
    return SimpleNamespace(
        name=name,
        PROBES=p.PROBES,
        run_probe=p.run_probe,
        ACTIONS=r.ACTIONS,
        Repairer=r.Repairer,
        MANIFEST=MANIFESTS[name],
    )
