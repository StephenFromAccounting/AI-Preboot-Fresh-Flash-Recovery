"""Small shared helpers."""

from __future__ import annotations

import os
import string
import subprocess
from pathlib import Path

IS_WINDOWS = os.name == "nt"


def clip(text: str, limit: int) -> str:
    """Keep the start and end of long output so a small model still sees both."""
    if len(text) <= limit:
        return text
    head = limit * 2 // 3
    tail = limit - head
    return f"{text[:head]}\n...[{len(text) - limit} chars trimmed]...\n{text[-tail:]}"


def drive_roots() -> list[Path]:
    """Every mounted drive root, skipping X: (the WinPE RAM disk)."""
    if not IS_WINDOWS:
        return []
    roots = []
    for letter in string.ascii_uppercase:
        if letter in "ABX":
            continue
        root = Path(f"{letter}:\\")
        try:
            if root.exists():
                roots.append(root)
        except OSError:
            continue
    return roots


def run_capture(cmd: list[str], timeout: int = 120, cwd: str | None = None) -> tuple[int, str]:
    """Run a console program and return (exit code, combined output)."""
    flags = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            cwd=cwd,
            creationflags=flags,
        )
    except FileNotFoundError:
        return 127, f"Program not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"Timed out after {timeout}s: {' '.join(cmd)}"
    except OSError as exc:
        return 126, f"Could not start {cmd[0]}: {exc}"
    out = (proc.stdout or b"") + (b"\n" + proc.stderr if proc.stderr else b"")
    return proc.returncode, out.decode("utf-8", errors="replace").strip()


def powershell(script: str, timeout: int = 90) -> tuple[int, str]:
    """Run a PowerShell snippet (needs the WinPE-PowerShell optional component)."""
    return run_capture(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
         "-Command", script],
        timeout=timeout,
    )
