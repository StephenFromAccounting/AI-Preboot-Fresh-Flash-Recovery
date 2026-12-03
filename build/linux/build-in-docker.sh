#!/bin/sh
# Build FreshFlash-Linux.iso from macOS, Windows (Git Bash / WSL) or Linux with Docker.
# Needs Docker Desktop (check its licence terms for business use) or Docker Engine on Linux.
# On Apple Silicon this runs under amd64 emulation, so expect it to take a while.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
docker run --rm --privileged --platform linux/amd64 \
  -v "$HERE":/build -e OUT=/build/out \
  debian:trixie \
  bash -c "apt-get update && apt-get install -y live-build && /build/build-linux-iso.sh"
echo "ISO is in $HERE/out/"
