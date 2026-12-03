"""macOS checks ("Mac assist mode"). Apple Silicon Macs cannot boot from USB, so this runs
from the stick on a Mac that still starts macOS. Same interface as probes.py."""

from __future__ import annotations

import json
import plistlib
from pathlib import Path
from typing import Callable

from .util import clip, run_capture

ProbeFn = Callable[[], dict]


def _profiler(datatype: str) -> dict:
    code, out = run_capture(["system_profiler", "-json", datatype], timeout=90)
    if code != 0:
        return {"ok": False, "error": out[:300]}
    try:
        return {"ok": True, "data": json.loads(out).get(datatype, [])}
    except json.JSONDecodeError:
        return {"ok": True, "raw": clip(out, 4000)}


def diskutil_list() -> list[dict]:
    """Every disk and volume from `diskutil list -plist`, flattened."""
    code, out = run_capture(["diskutil", "list", "-plist"], timeout=30)
    if code != 0:
        return []
    try:
        data = plistlib.loads(out.encode())
    except Exception:
        return []
    rows = []
    for disk in data.get("AllDisksAndPartitions", []):
        rows.append({"id": disk.get("DeviceIdentifier"), "type": "disk",
                     "size_gb": round(disk.get("Size", 0) / 1e9, 1), "content": disk.get("Content")})
        for part in disk.get("Partitions", []) + disk.get("APFSVolumes", []):
            rows.append({"id": part.get("DeviceIdentifier"), "type": "volume",
                         "size_gb": round(part.get("Size", 0) / 1e9, 1),
                         "content": part.get("Content"), "name": part.get("VolumeName"),
                         "mount": part.get("MountPoint")})
    return rows


def system_summary() -> dict:
    return _profiler("SPHardwareDataType")


def disks() -> dict:
    rows = diskutil_list()
    return {"ok": bool(rows), "data": rows} if rows else {"ok": False, "error": "diskutil returned nothing."}


def storage() -> dict:
    return _profiler("SPNVMeDataType")


def battery() -> dict:
    return _profiler("SPPowerDataType")


def panics() -> dict:
    rows = []
    for folder in (Path("/Library/Logs/DiagnosticReports"), Path("/Library/Logs/DiagnosticReports/Retired")):
        try:
            for f in folder.glob("*.panic"):
                rows.append({"file": str(f), "size_kb": f.stat().st_size // 1024})
        except OSError:
            continue
    return {"ok": True, "count": len(rows), "data": rows[-20:]}


def network() -> dict:
    code, out = run_capture(["ifconfig"], timeout=15)
    return {"ok": code == 0, "output": clip(out, 4000)}


def filevault() -> dict:
    code, out = run_capture(["fdesetup", "status"], timeout=15)
    return {"ok": code == 0, "output": out}


PROBES: dict[str, tuple[ProbeFn, str]] = {
    "system_summary": (system_summary, "Model, chip, memory, serial, firmware."),
    "disks": (disks, "Every disk and volume (diskutil)."),
    "storage": (storage, "Internal SSD details and SMART status."),
    "battery": (battery, "Battery cycle count, condition and charger."),
    "panics": (panics, "Kernel panic reports, newest last."),
    "network": (network, "Network interfaces and addresses."),
    "filevault": (filevault, "Whether FileVault encryption is on."),
}


def run_probe(name: str) -> dict:
    entry = PROBES.get(name)
    if entry is None:
        return {"ok": False, "error": f"Unknown probe '{name}'. Valid: {sorted(PROBES)}"}
    try:
        return entry[0]()
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
