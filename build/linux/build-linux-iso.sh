#!/bin/bash
# Builds FreshFlash-Linux.iso with Debian live-build (Debian 13 "trixie").
#
# Run as root on a Debian trixie machine:   sudo ./build-linux-iso.sh
# Or from any Mac / Windows / Linux PC with Docker:   ./build-in-docker.sh
#
# The ISO holds only the operating system and tools. The AI, model, app and your tools stay on
# the USB stick, so updating them never needs a rebuild.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="${WORK:-/tmp/freshflash-live}"
OUT="${OUT:-$HERE/out}"

if [ "$(id -u)" -ne 0 ]; then echo "Run as root (live-build needs it)."; exit 1; fi
command -v lb >/dev/null || { apt-get update && apt-get install -y live-build; }

rm -rf "$WORK" && mkdir -p "$WORK" "$OUT"
cd "$WORK"

lb config \
  --distribution trixie \
  --architectures amd64 \
  --archive-areas "main contrib non-free-firmware" \
  --binary-images iso-hybrid \
  --debian-installer none \
  --iso-volume FRESHFLASH \
  --iso-application "AI Preboot Fresh Flash Recovery" \
  --iso-publisher "Fresh Flash" \
  --bootappend-live "boot=live components quiet username=tech hostname=freshflash"

cp "$HERE/packages.list" config/package-lists/freshflash.list.chroot
cp -a "$HERE/includes.chroot/." config/includes.chroot/
chmod 0755 config/includes.chroot/usr/local/bin/*
chmod 0440 config/includes.chroot/etc/sudoers.d/freshflash

# Bake ClamAV signatures in at build time (they'll be as old as the ISO).
mkdir -p config/hooks/live
cat > config/hooks/live/50-freshflash.hook.chroot <<'EOF'
#!/bin/sh
set -e
freshclam --quiet || echo "freshclam failed; ClamAV will have no signatures"
systemctl disable clamav-freshclam.service 2>/dev/null || true
EOF
chmod +x config/hooks/live/50-freshflash.hook.chroot

lb build
ISO="$(ls -1 ./*.iso | head -n1)"
mv "$ISO" "$OUT/FreshFlash-Linux.iso"
echo "Done: $OUT/FreshFlash-Linux.iso"
