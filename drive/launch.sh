#!/bin/sh
# AI Preboot Fresh Flash Recovery - Linux / macOS launcher.
# Lives at <USB>/FreshFlash/launch.sh. USB sticks often can't keep the execute bit,
# so run it as:   sh /path/to/FreshFlash/launch.sh
set -e
FF="$(cd "$(dirname "$0")" && pwd)"

case "$(uname -s)" in
  Darwin)
    # Files copied from the internet carry a quarantine flag that blocks unsigned binaries.
    xattr -dr com.apple.quarantine "$FF/engine" "$FF/runtime" 2>/dev/null || true
    PY="$FF/runtime/python-macos/bin/python3"
    [ -x "$PY" ] || PY="$(command -v python3 || true)"
    ;;
  *)
    PY="$(command -v python3 || true)"
    ;;
esac

if [ -z "$PY" ]; then
  echo "[boot] No Python 3 found. On a Mac, run prepare_drive.py with --python-mac (see docs/SETUP.md)."
  exit 1
fi
exec "$PY" "$FF/app/freshflash.py" "$@"
