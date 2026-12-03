"""Let the model see: screenshots of GUI tools, or a photo the technician copied to the
drive (e.g. of a blue screen on another PC). Needs a vision-capable model loaded with
its projector file (settings: brain.mmproj_file)."""

from __future__ import annotations

import base64
import datetime as dt
from pathlib import Path

from .util import IS_WINDOWS, powershell

MAX_BYTES = 6 * 1024 * 1024
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}

# Uses .NET WinForms/Drawing. In WinPE that needs WinPE-NetFX; not yet tested there.
_SHOT = (
    "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
    "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds;"
    "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
    "$g=[System.Drawing.Graphics]::FromImage($bmp);"
    "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
    "$w=[Math]::Min(1280,$b.Width);$h=[int]($b.Height*$w/$b.Width);"
    "$small=New-Object System.Drawing.Bitmap $bmp,$w,$h;"
    "$small.Save('{path}',[System.Drawing.Imaging.ImageFormat]::Png)"
)


def capture_screen(folder: Path) -> tuple[Path | None, str]:
    if not IS_WINDOWS:
        return None, "Screenshots need Windows or WinPE."
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"screen_{dt.datetime.now():%H%M%S}.png"
    code, out = powershell(_SHOT.replace("{path}", str(path).replace("'", "''")))
    if code != 0 or not path.exists():
        return None, f"Screenshot failed: {out[:300]}"
    return path, ""


def image_message(path: Path, prompt: str) -> tuple[dict | None, str]:
    mime = MIME.get(path.suffix.lower())
    if mime is None:
        return None, f"Unsupported image type {path.suffix}"
    try:
        data = path.read_bytes()
    except OSError as exc:
        return None, f"Cannot read image: {exc}"
    if len(data) > MAX_BYTES:
        return None, "Image too large (over 6 MB)."
    url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
    return {"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": url}},
    ]}, ""
