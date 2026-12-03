"""Windows / WinPE repairs on the customer's offline Windows install, using programs
already inside WinPE (DISM, SFC, CHKDSK, BCDBOOT, ROBOCOPY). The target must be a
Windows install that find_windows_installs() actually detected."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

from .probes import find_windows_installs
from .util import clip, run_capture


@dataclass
class RepairAction:
    risk: str
    description: str
    build: Callable[[str, SimpleNamespace], list[str]]   # (drive "D:", ctx) -> argv
    timeout: int = 7200
    ok_codes: tuple = (0,)


def _dism(d: str, ctx, op: str) -> list[str]:
    cmd = ["dism.exe", f"/Image:{d}\\", "/Cleanup-Image", op]
    if op == "/RestoreHealth" and ctx.repair_source:
        cmd += [f"/Source:{ctx.repair_source}", "/LimitAccess"]
    return cmd


def _backup(d: str, ctx) -> list[str]:
    # /E all subfolders, /R:1 /W:1 don't stall on unreadable files, /XJ skip junction loops,
    # /COPY:DAT data+attributes+timestamps, /NP no per-file percentages in the log.
    return ["robocopy.exe", f"{d}\\Users", str(Path(ctx.backup_dir) / f"Users_{d[0]}"),
            "/E", "/R:1", "/W:1", "/XJ", "/COPY:DAT", "/NP", "/XD", "AppData"]


ACTIONS: dict[str, RepairAction] = {
    "backup_user_files": RepairAction(
        "change", "Copy every user's files (Desktop, Documents, Pictures...) to this job's Cases folder. "
                  "Skips AppData. Do this BEFORE any repair.",
        _backup, ok_codes=(0, 1, 2, 3)),          # robocopy: 0-3 = success with/without copies
    "component_store_scan": RepairAction(
        "read", "DISM /ScanHealth: check the offline install's component store for corruption.",
        lambda d, c: _dism(d, c, "/ScanHealth")),
    "component_store_repair": RepairAction(
        "change", "DISM /RestoreHealth: repair the component store (uses the repair source if set).",
        lambda d, c: _dism(d, c, "/RestoreHealth")),
    "system_files_verify": RepairAction(
        "read", "SFC /verifyonly offline: report damaged protected system files without fixing.",
        lambda d, c: ["sfc.exe", "/verifyonly", f"/offbootdir={d}\\", f"/offwindir={d}\\Windows"]),
    "system_files_repair": RepairAction(
        "change", "SFC /scannow offline: replace damaged protected system files.",
        lambda d, c: ["sfc.exe", "/scannow", f"/offbootdir={d}\\", f"/offwindir={d}\\Windows"]),
    "filesystem_check": RepairAction(
        "read", "CHKDSK read-only check of the Windows volume.",
        lambda d, c: ["chkdsk.exe", d], timeout=3600),
    "filesystem_fix": RepairAction(
        "change", "CHKDSK /F: fix file system errors on the Windows volume.",
        lambda d, c: ["chkdsk.exe", d, "/F", "/X"]),
    "rebuild_boot_files": RepairAction(
        "destructive", "BCDBOOT: rewrite boot files for this install to the system partition "
                       "(fixes many no-boot cases).",
        lambda d, c: ["bcdboot.exe", f"{d}\\Windows"], timeout=300),
}


class Repairer:
    def __init__(self, gate, output_limit: int, repair_source: str = "", dry_run=False,
                 installs_fn=None, backup_dir: Path | str = "."):
        self.gate = gate
        self.output_limit = output_limit
        self.ctx = SimpleNamespace(repair_source=repair_source, backup_dir=str(backup_dir))
        self.dry_run = dry_run
        self.installs_fn = installs_fn or (lambda: {str(p)[:2].upper(): p for p in find_windows_installs()})

    @classmethod
    def make(cls, settings, gate, case):
        return cls(gate, settings.output_limit, settings.repair_source, settings.safety.dry_run,
                   backup_dir=case.folder / "backup")

    def catalogue(self) -> list[dict]:
        return [{"action": k, "risk": a.risk, "description": a.description} for k, a in ACTIONS.items()]

    def targets(self) -> list[str]:
        return sorted(self.installs_fn())

    def run(self, action: str, drive: str) -> dict:
        act = ACTIONS.get(action)
        if act is None:
            return {"ok": False, "error": f"Unknown action. Valid: {sorted(ACTIONS)}"}
        installs = self.installs_fn()
        letter = (drive or "").strip().rstrip("\\/").upper()[:2]
        if letter not in installs:
            return {"ok": False, "error": f"{drive!r} is not a detected Windows install. "
                                          f"Found: {sorted(installs) or 'none'}"}
        cmd = act.build(letter, self.ctx)
        ok, why = self.gate.allow_action(f"{action} on {letter}", act.risk, act.description, " ".join(cmd))
        if not ok:
            return {"ok": False, "error": f"Not run: {why}."}
        if self.dry_run:
            return {"ok": True, "dry_run": True, "would_run": cmd}
        code, out = run_capture(cmd, timeout=act.timeout)
        result = {"ok": code in act.ok_codes, "exit_code": code, "output": clip(out, self.output_limit)}
        if action.startswith("system_files") and "could not perform the requested operation" in out:
            result["hint"] = ("Offline SFC often fails like this. Run component_store_repair first, "
                              "and confirm the drive letters match this WinPE session.")
        return result
