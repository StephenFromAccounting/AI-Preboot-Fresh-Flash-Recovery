"""Built-in read-only probes. These need nothing from the Toolbox, so the assistant
can always see the machine even when no third-party tools are installed."""

from __future__ import annotations

import datetime as dt
import json
import shutil
from pathlib import Path
from typing import Callable

from .util import IS_WINDOWS, drive_roots, powershell, run_capture

ProbeFn = Callable[[], dict]


def _ps_json(script: str) -> dict:
    code, out = powershell(script + " | ConvertTo-Json -Depth 4 -Compress")
    if code != 0:
        return {"ok": False, "error": out or f"PowerShell exit {code}",
                "hint": "Is the WinPE-PowerShell optional component in the image?"}
    try:
        return {"ok": True, "data": json.loads(out) if out else []}
    except json.JSONDecodeError:
        return {"ok": True, "raw": out}


def system_summary() -> dict:
    return _ps_json(
        "$c=Get-CimInstance Win32_ComputerSystem; $p=Get-CimInstance Win32_Processor;"
        "$b=Get-CimInstance Win32_BIOS; $m=Get-CimInstance Win32_PhysicalMemory;"
        "[pscustomobject]@{Maker=$c.Manufacturer; Model=$c.Model;"
        "RAM_GB=[math]::Round($c.TotalPhysicalMemory/1GB,1);"
        "CPU=($p|Select-Object -First 1).Name; Cores=($p|Measure-Object NumberOfCores -Sum).Sum;"
        "BIOS=$b.SMBIOSBIOSVersion; BIOSDate=$b.ReleaseDate;"
        "MemorySticks=@($m|ForEach-Object{\"$($_.Capacity/1GB)GB @ $($_.Speed)MT/s $($_.Manufacturer)\"})}"
    )


def disks() -> dict:
    result = _ps_json(
        "Get-PhysicalDisk | Select-Object FriendlyName,MediaType,BusType,HealthStatus,"
        "OperationalStatus,@{n='SizeGB';e={[math]::Round($_.Size/1GB)}}"
    )
    if result.get("ok"):
        return result
    return _ps_json(  # fallback when WinPE-StorageWMI is missing
        "Get-CimInstance Win32_DiskDrive | Select-Object Model,InterfaceType,Status,"
        "@{n='SizeGB';e={[math]::Round($_.Size/1GB)}}"
    )


def volumes() -> dict:
    rows = []
    for root in drive_roots():
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            continue
        rows.append({
            "drive": str(root),
            "size_gb": round(usage.total / 1e9, 1),
            "free_gb": round(usage.free / 1e9, 1),
            "free_pct": round(usage.free * 100 / usage.total, 1) if usage.total else 0,
        })
    return {"ok": True, "data": rows}


def find_windows_installs(roots: list[Path] | None = None) -> list[Path]:
    roots = drive_roots() if roots is None else roots
    found = []
    for root in roots:
        hive = root / "Windows" / "System32" / "config" / "SYSTEM"
        try:
            if hive.exists():
                found.append(root)
        except OSError:
            continue
    return found


def windows_installs(roots: list[Path] | None = None) -> dict:
    rows = []
    for root in find_windows_installs(roots):
        users = root / "Users"
        try:
            profiles = sorted(p.name for p in users.iterdir()
                              if p.is_dir() and p.name not in ("Public", "Default", "Default User", "All Users"))
        except OSError:
            profiles = []
        rows.append({"drive": str(root), "user_profiles": profiles})
    if not rows:
        return {"ok": True, "data": [], "note": "No offline Windows install found on any drive."}
    return {"ok": True, "data": rows}


def crash_dumps(roots: list[Path] | None = None) -> dict:
    rows = []
    for root in find_windows_installs(roots):
        win = root / "Windows"
        candidates = list((win / "Minidump").glob("*.dmp")) if (win / "Minidump").exists() else []
        if (win / "MEMORY.DMP").exists():
            candidates.append(win / "MEMORY.DMP")
        for f in candidates:
            st = f.stat()
            rows.append({
                "file": str(f),
                "when": dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="minutes"),
                "size_kb": st.st_size // 1024,
            })
    rows.sort(key=lambda r: r["when"], reverse=True)
    return {"ok": True, "count": len(rows), "data": rows[:25]}


def network() -> dict:
    code, out = run_capture(["ipconfig", "/all"], timeout=30)
    return {"ok": code == 0, "output": out}


def bitlocker() -> dict:
    code, out = run_capture(["manage-bde", "-status"], timeout=60)
    if code == 127:
        return {"ok": False, "error": "manage-bde is not in this image (add WinPE-SecureStartup)."}
    return {"ok": code == 0, "output": out}


PROBES: dict[str, tuple[ProbeFn, str]] = {
    "system_summary": (system_summary, "Maker, model, CPU, RAM sticks, BIOS version."),
    "disks": (disks, "Physical drives with health status, bus type and size."),
    "volumes": (volumes, "Every drive letter with size and free space."),
    "windows_installs": (windows_installs, "Find offline Windows installs and their user profiles."),
    "crash_dumps": (crash_dumps, "Blue-screen dump files on every Windows install, newest first."),
    "network": (network, "Network adapters, IP addresses, DNS (ipconfig /all)."),
    "bitlocker": (bitlocker, "BitLocker status of each volume. Locked drives block repairs."),
}


def run_probe(name: str) -> dict:
    entry = PROBES.get(name)
    if entry is None:
        return {"ok": False, "error": f"Unknown probe '{name}'. Valid: {sorted(PROBES)}"}
    if not IS_WINDOWS:
        return {"ok": False, "error": "Probes need Windows or WinPE."}
    try:
        return entry[0]()
    except Exception as exc:  # a broken probe must never crash the console
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
