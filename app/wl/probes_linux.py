"""Read-only checks for the FreshFlash Linux live system. Same interface as probes.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable

from . import probes as win  # reuse the Windows-install and crash-dump scanners on mounted roots
from .util import clip, run_capture

MOUNT_BASE = Path("/run/freshflash/mnt")
SYS_DMI = Path("/sys/class/dmi/id")

ProbeFn = Callable[[], dict]


def _read(path: Path) -> str:
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def lsblk_tree() -> list[dict]:
    """Every disk and partition as lsblk JSON (empty list if lsblk is missing)."""
    code, out = run_capture(["lsblk", "-J", "-b", "-o",
                             "NAME,PATH,TYPE,SIZE,MODEL,TRAN,ROTA,FSTYPE,LABEL,MOUNTPOINTS,RM"], timeout=30)
    if code != 0:
        return []
    try:
        return json.loads(out).get("blockdevices", [])
    except json.JSONDecodeError:
        return []


def flatten(devs: list[dict]) -> list[dict]:
    rows = []
    for d in devs:
        rows.append(d)
        rows.extend(flatten(d.get("children") or []))
    return rows


def partitions(fstype: str | None = None) -> list[dict]:
    rows = [d for d in flatten(lsblk_tree()) if d.get("type") in ("part", "disk")]
    if fstype:
        rows = [d for d in rows if (d.get("fstype") or "").lower() == fstype.lower()]
    return rows


def system_summary() -> dict:
    cpu = ""
    for line in _read(Path("/proc/cpuinfo")).splitlines():
        if line.startswith("model name"):
            cpu = line.split(":", 1)[1].strip()
            break
    mem_kb = 0
    for line in _read(Path("/proc/meminfo")).splitlines():
        if line.startswith("MemTotal:"):
            mem_kb = int(line.split()[1])
    return {"ok": True, "data": {
        "maker": _read(SYS_DMI / "sys_vendor"),
        "model": _read(SYS_DMI / "product_name"),
        "board": f"{_read(SYS_DMI / 'board_vendor')} {_read(SYS_DMI / 'board_name')}".strip(),
        "bios": f"{_read(SYS_DMI / 'bios_version')} ({_read(SYS_DMI / 'bios_date')})",
        "cpu": cpu,
        "cpu_threads": os.cpu_count(),
        "ram_gb": round(mem_kb / 1024 / 1024, 1),
        "firmware": "UEFI" if Path("/sys/firmware/efi").exists() else "Legacy BIOS",
    }}


def disks() -> dict:
    rows = []
    for d in flatten(lsblk_tree()):
        if d.get("type") not in ("disk", "part"):
            continue
        rows.append({
            "device": d.get("path"),
            "type": d.get("type"),
            "size_gb": round(int(d.get("size") or 0) / 1e9, 1),
            "model": d.get("model"),
            "bus": d.get("tran"),
            "ssd": d.get("rota") in (False, "0", 0),
            "removable": d.get("rm") in (True, "1", 1),
            "fstype": d.get("fstype"),
            "label": d.get("label"),
            "mounted_at": [m for m in (d.get("mountpoints") or []) if m],
        })
    return {"ok": bool(rows), "data": rows} if rows else {"ok": False, "error": "lsblk returned nothing."}


def mount_readonly(device: str) -> tuple[Path | None, str]:
    """Mount an NTFS partition read-only under /run/freshflash/mnt/<name>."""
    target = MOUNT_BASE / Path(device).name
    target.mkdir(parents=True, exist_ok=True)
    code, out = run_capture(["findmnt", "-n", "-o", "TARGET", "--source", device], timeout=10)
    if code == 0 and out.strip():
        return Path(out.strip().splitlines()[0]), ""
    for fs in ("ntfs3", "ntfs-3g"):
        code, out = run_capture(["mount", "-t", fs, "-o", "ro", device, str(target)], timeout=60)
        if code == 0:
            return target, ""
    return None, out


def windows_installs() -> dict:
    found = []
    roots = []
    for part in partitions("ntfs"):
        root, err = mount_readonly(part["path"])
        if root:
            roots.append(root)
            for row in win.windows_installs([root]).get("data", []):
                row["device"] = part["path"]
                found.append(row)
    bitlocked = [p["path"] for p in partitions() if (p.get("fstype") or "").lower() == "bitlocker"]
    result = {"ok": True, "data": found}
    if bitlocked:
        result["bitlocker_locked"] = bitlocked
        result["note"] = "BitLocker partitions need the recovery key: use offline_repair unlock_bitlocker."
    if not found and not bitlocked:
        result["note"] = "No Windows install found on any NTFS partition."
    return result


def crash_dumps() -> dict:
    roots = []
    for part in partitions("ntfs"):
        root, _ = mount_readonly(part["path"])
        if root:
            roots.append(root)
    return win.crash_dumps(roots)


def gpu() -> dict:
    _, pci = run_capture(["lspci", "-nn"], timeout=20)
    cards = [l for l in pci.splitlines() if any(k in l for k in ("VGA", "3D controller", "Display controller"))]
    code, vk = run_capture(["vulkaninfo", "--summary"], timeout=30)
    names = [l.split("=", 1)[1].strip() for l in vk.splitlines() if "deviceName" in l] if code == 0 else []
    return {"ok": True, "pci_gpus": cards, "vulkan_devices": names,
            "ai_acceleration": "GPU (Vulkan)" if any("llvmpipe" not in n for n in names) else "CPU only"}


def kernel_errors() -> dict:
    code, out = run_capture(["dmesg", "--level=err,warn", "--notime"], timeout=20)
    lines = out.splitlines()
    disk_io = [l for l in lines if any(k in l for k in ("I/O error", "Medium Error", "UNC", "ata", "nvme"))]
    return {"ok": code == 0, "disk_related": disk_io[-40:], "recent": clip("\n".join(lines[-60:]), 4000)}


def network() -> dict:
    code, out = run_capture(["ip", "-br", "addr"], timeout=15)
    return {"ok": code == 0, "output": out}


def bitlocker() -> dict:
    locked = [{"device": p["path"], "size_gb": round(int(p.get("size") or 0) / 1e9, 1)}
              for p in partitions() if (p.get("fstype") or "").lower() == "bitlocker"]
    return {"ok": True, "data": locked,
            "note": "Unlock with offline_repair unlock_bitlocker; the technician types the recovery key."
            if locked else "No BitLocker partitions found."}


PROBES: dict[str, tuple[ProbeFn, str]] = {
    "system_summary": (system_summary, "Maker, model, board, BIOS, CPU, RAM, UEFI or legacy."),
    "disks": (disks, "Every disk and partition: model, bus, SSD/HDD, size, file system."),
    "windows_installs": (windows_installs, "Mount NTFS partitions read-only and find Windows installs."),
    "crash_dumps": (crash_dumps, "Blue-screen dump files on every Windows install, newest first."),
    "gpu": (gpu, "Graphics hardware and whether the AI is using the GPU."),
    "kernel_errors": (kernel_errors, "Recent kernel errors, especially disk I/O failures."),
    "network": (network, "Network interfaces and addresses."),
    "bitlocker": (bitlocker, "List BitLocker-encrypted partitions."),
}


def run_probe(name: str) -> dict:
    entry = PROBES.get(name)
    if entry is None:
        return {"ok": False, "error": f"Unknown probe '{name}'. Valid: {sorted(PROBES)}"}
    try:
        return entry[0]()
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
