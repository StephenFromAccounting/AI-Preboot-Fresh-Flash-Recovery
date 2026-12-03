"""macOS repairs. Targets must be identifiers that `diskutil list` reports (e.g. disk3s5)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

from .probes_mac import diskutil_list
from .util import clip, run_capture


@dataclass
class RepairAction:
    risk: str
    description: str
    build: Callable[[dict, SimpleNamespace], list[str]]
    timeout: int = 3600
    ok_codes: tuple = (0,)


def _backup(vol: dict, ctx) -> list[str]:
    src = Path(vol.get("mount") or "/") / "Users"
    return ["rsync", "-a", "--exclude=Library/", f"{src}/", str(Path(ctx.backup_dir) / f"Users_{vol['id']}") + "/"]


ACTIONS: dict[str, RepairAction] = {
    "backup_user_files": RepairAction(
        "change", "Copy the Users folders (minus Library) from a mounted volume to the job's Cases folder.",
        _backup, ok_codes=(0, 23, 24)),   # rsync 23/24: some files unreadable/vanished
    "verify_volume": RepairAction(
        "read", "diskutil verifyVolume: read-only First Aid check.",
        lambda v, c: ["diskutil", "verifyVolume", v["id"]]),
    "repair_volume": RepairAction(
        "change", "diskutil repairVolume: First Aid repair. The startup volume can't be repaired "
                  "while macOS runs from it; use macOS Recovery for that.",
        lambda v, c: ["diskutil", "repairVolume", v["id"]]),
}


class Repairer:
    def __init__(self, gate, output_limit: int, dry_run=False, volumes_fn=None, backup_dir="."):
        self.gate = gate
        self.output_limit = output_limit
        self.dry_run = dry_run
        self.ctx = SimpleNamespace(backup_dir=str(backup_dir))
        self.volumes_fn = volumes_fn or (lambda: {r["id"]: r for r in diskutil_list() if r.get("id")})

    @classmethod
    def make(cls, settings, gate, case):
        return cls(gate, settings.output_limit, settings.safety.dry_run, backup_dir=case.folder / "backup")

    def catalogue(self) -> list[dict]:
        return [{"action": k, "risk": a.risk, "description": a.description} for k, a in ACTIONS.items()]

    def targets(self) -> list[str]:
        return sorted(self.volumes_fn())

    def run(self, action: str, drive: str) -> dict:
        act = ACTIONS.get(action)
        if act is None:
            return {"ok": False, "error": f"Unknown action. Valid: {sorted(ACTIONS)}"}
        vols = self.volumes_fn()
        vol = vols.get((drive or "").strip().removeprefix("/dev/"))
        if vol is None:
            return {"ok": False, "error": f"{drive!r} is not a detected disk or volume. Run the disks check first."}
        cmd = act.build(vol, self.ctx)
        ok, why = self.gate.allow_action(f"{action} on {vol['id']}", act.risk, act.description, " ".join(cmd))
        if not ok:
            return {"ok": False, "error": f"Not run: {why}."}
        if self.dry_run:
            return {"ok": True, "dry_run": True, "would_run": cmd}
        os.makedirs(self.ctx.backup_dir, exist_ok=True)
        code, out = run_capture(cmd, timeout=act.timeout)
        return {"ok": code in act.ok_codes, "exit_code": code, "output": clip(out, self.output_limit)}
