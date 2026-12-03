"""Linux live-system repairs and rescues. Targets must be block devices that lsblk
reports, so the AI cannot aim these at an invented path."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

from .probes_linux import MOUNT_BASE, flatten, lsblk_tree, mount_readonly
from .util import clip, run_capture


@dataclass
class RepairAction:
    risk: str
    description: str
    build: Callable[[dict, SimpleNamespace], list[str] | None]   # (lsblk row, ctx) -> argv
    fstypes: tuple = ()           # allowed file systems; empty = any
    whole_disk: bool = False      # True = target must be a whole disk
    timeout: int = 7200
    ok_codes: tuple = (0,)
    needs_secret: str = ""        # prompt shown to the technician; value never reaches the AI


def _image(dev: dict, ctx) -> list[str]:
    name = Path(dev["path"]).name
    out = Path(ctx.backup_dir) / f"{name}.img"
    return ["ddrescue", "-n", dev["path"], str(out), str(out) + ".map"]


def _backup(dev: dict, ctx) -> list[str] | None:
    root, _ = mount_readonly(dev["path"])
    if root is None or not (root / "Users").exists():
        return None
    dest = Path(ctx.backup_dir) / f"Users_{Path(dev['path']).name}"
    return ["rsync", "-a", "--info=stats1", "--exclude=AppData/", f"{root}/Users/", f"{dest}/"]


def _unlock(dev: dict, ctx) -> list[str]:
    target = MOUNT_BASE / f"bitlocker_{Path(dev['path']).name}"
    target.mkdir(parents=True, exist_ok=True)
    return ["dislocker", "-r", "-V", dev["path"], f"-p{ctx.secret}", "--", str(target)]


ACTIONS: dict[str, RepairAction] = {
    "backup_user_files": RepairAction(
        "change", "Copy the Windows Users folder (minus AppData) from this NTFS partition to the job's "
                  "Cases folder. Do this BEFORE any repair.", _backup, fstypes=("ntfs",)),
    "image_disk": RepairAction(
        "change", "Clone a failing drive to an image file with GNU ddrescue (first pass, skips bad "
                  "areas). Needs free space on the USB the size of the disk.", _image, whole_disk=True,
        timeout=86400, ok_codes=(0,)),
    "ntfs_check": RepairAction(
        "read", "ntfsfix -n: report NTFS problems without changing anything.",
        lambda d, c: ["ntfsfix", "-n", d["path"]], fstypes=("ntfs",), timeout=600),
    "ntfs_fix": RepairAction(
        "change", "ntfsfix: fix basic NTFS inconsistencies and clear the dirty flag so Windows runs "
                  "its own CHKDSK at next boot.",
        lambda d, c: ["ntfsfix", "-d", d["path"]], fstypes=("ntfs",), timeout=600),
    "unlock_bitlocker": RepairAction(
        "read", "Unlock a BitLocker partition read-only with the 48-digit recovery key (typed by the "
                "technician, never shown to the AI).",
        _unlock, fstypes=("bitlocker",), timeout=120, needs_secret="BitLocker recovery key"),
    "ext_check": RepairAction(
        "read", "fsck -n: read-only check of a Linux ext2/3/4 file system.",
        lambda d, c: ["fsck", "-n", d["path"]], fstypes=("ext2", "ext3", "ext4"), timeout=1800,
        ok_codes=(0, 1, 4)),
}


class Repairer:
    def __init__(self, gate, output_limit: int, dry_run=False, devices_fn=None,
                 backup_dir: Path | str = "."):
        self.gate = gate
        self.output_limit = output_limit
        self.dry_run = dry_run
        self.ctx = SimpleNamespace(backup_dir=str(backup_dir), secret="")
        self.devices_fn = devices_fn or (lambda: {d["path"]: d for d in flatten(lsblk_tree())
                                                  if d.get("type") in ("disk", "part")})

    @classmethod
    def make(cls, settings, gate, case):
        return cls(gate, settings.output_limit, settings.safety.dry_run, backup_dir=case.folder / "backup")

    def catalogue(self) -> list[dict]:
        return [{"action": k, "risk": a.risk, "description": a.description} for k, a in ACTIONS.items()]

    def targets(self) -> list[str]:
        return sorted(self.devices_fn())

    def run(self, action: str, drive: str) -> dict:
        act = ACTIONS.get(action)
        if act is None:
            return {"ok": False, "error": f"Unknown action. Valid: {sorted(ACTIONS)}"}
        devices = self.devices_fn()
        dev = devices.get((drive or "").strip())
        if dev is None:
            return {"ok": False, "error": f"{drive!r} is not a detected device. Run the disks check first."}
        if act.whole_disk and dev.get("type") != "disk":
            return {"ok": False, "error": f"{action} needs a whole disk (e.g. /dev/sda), not a partition."}
        if act.fstypes and (dev.get("fstype") or "").lower() not in act.fstypes:
            return {"ok": False, "error": f"{action} works on {', '.join(act.fstypes)} only; "
                                          f"{dev['path']} is {dev.get('fstype') or 'unformatted'}."}
        Path(self.ctx.backup_dir).mkdir(parents=True, exist_ok=True)
        preview = act.build(dev, SimpleNamespace(**{**vars(self.ctx), "secret": "<hidden>"}))
        if preview is None:
            return {"ok": False, "error": "Nothing to do: no Windows Users folder on that partition."}
        ok, why = self.gate.allow_action(f"{action} on {dev['path']}", act.risk, act.description,
                                         " ".join(preview))
        if not ok:
            return {"ok": False, "error": f"Not run: {why}."}
        if self.dry_run:
            return {"ok": True, "dry_run": True, "would_run": preview}
        ctx = self.ctx
        if act.needs_secret:
            secret = self.gate.secret(act.needs_secret)
            if not secret:
                return {"ok": False, "error": "No key entered."}
            ctx = SimpleNamespace(**{**vars(self.ctx), "secret": secret})
        cmd = act.build(dev, ctx)
        code, out = run_capture(cmd, timeout=act.timeout)
        if act.needs_secret:
            out = out.replace(ctx.secret, "<hidden>")
        return {"ok": code in act.ok_codes, "exit_code": code, "output": clip(out, self.output_limit)}
