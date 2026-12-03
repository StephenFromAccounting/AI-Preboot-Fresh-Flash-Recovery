# Setting up AI Preboot Fresh Flash Recovery

Everything here is free to download. Versions were current in December 2026, and newer ones are fine.

## 1. Downloads

| What | Used for | Where it goes |
|---|---|---|
| **Ventoy** 1.1.18 or newer | Boot menu | Install it onto the USB stick. This erases the stick. |
| **Qwen3.5-4B** GGUF, Q4_K_M (Apache 2.0) | The AI | `--model` |
| Matching **mmproj** GGUF (optional) | Vision | `--mmproj` |
| **llama.cpp** release: `…-bin-win-cpu-x64.zip` | AI engine, WinPE/Windows | `--engine-windows` |
| **llama.cpp** release: `…-bin-ubuntu-vulkan-x64.tar.gz` | AI engine, Linux (GPU) | `--engine-linux` |
| **llama.cpp** release: `…-bin-macos-arm64.tar.gz` | AI engine, Apple Silicon | `--engine-mac` |
| **Python 3.14** Windows embeddable package (64-bit) | App runtime in WinPE | `--python-windows` |
| **python-build-standalone** `aarch64-apple-darwin` *install_only* | App runtime on Macs | `--python-mac` |
| **Windows ADK** + **WinPE add-on** (10.1.26100.9457, Sept 2026) | Building the WinPE ISO | Install on a Windows PC |
| **Docker** (or a Debian 13 machine) | Building the Linux ISO | Your Mac or PC |

On slow or low-RAM machines, use **Qwen3.5-2B** instead of the 4B model, the `--remote` option
pointed at a stronger PC, or `--manual`.

## 2. Build the two ISOs

**WinPE** (on a Windows PC, in an *Administrator* PowerShell):
```powershell
cd build\windows
.\Build-WinPE.ps1                        # → C:\FF_Build\FreshFlash-PE.iso
.\Build-WinPE.ps1 -DriversDir C:\Drivers  # also bake in network/storage drivers
.\Build-WinPE.ps1 -WiFi                   # also add WinPE-WiFi-Package
```

**Linux** (on a Mac or PC with Docker, or as root on Debian 13):
```sh
cd build/linux
./build-in-docker.sh            # → build/linux/out/FreshFlash-Linux.iso
# or on Debian 13:  sudo ./build-linux-iso.sh
```
On Apple Silicon, the Docker build runs under x86 emulation and takes a while.

## 3. Fill the stick (works on Windows, Mac or Linux)

```sh
python3 build/prepare_drive.py --drive /Volumes/Ventoy \
  --model Qwen3.5-4B-Q4_K_M.gguf --mmproj mmproj-Qwen3.5-4B-F16.gguf \
  --engine-windows llama-…-bin-win-cpu-x64.zip \
  --engine-linux   llama-…-bin-ubuntu-vulkan-x64.tar.gz \
  --engine-mac     llama-…-bin-macos-arm64.tar.gz \
  --python-windows python-3.14.x-embed-amd64.zip \
  --python-mac     cpython-3.14.x-aarch64-apple-darwin-install_only.tar.gz \
  --iso-pe C:/FF_Build/FreshFlash-PE.iso --iso-linux build/linux/out/FreshFlash-Linux.iso
```
On Windows, use `--drive E:\` and `python` instead of `python3`. Run it again any time to update
the app. Your edited config, tools and cases are kept.

## 4. Add your tools

1. Download each tool into `Toolbox/<os>/<Category>/`.
2. Open `FreshFlash/config/toolbox-<os>.toml` and make each `path` match the file you
   downloaded. Delete entries you don't want, or copy an entry to add a new tool.
3. Keep `risk` honest: `read`, `change` or `destructive`.
4. Check: `FreshFlash/launch.cmd --check` (Windows) or `sh FreshFlash/launch.sh --check` (Mac/Linux).

## 5. Using it

- **Linux side:** boots straight into the interface. If you close the browser you land on a
  console. Type `freshflash-ui` to reopen it, or `sudo freshflash-start --console` for text mode.
- **WinPE side:** text console. Add `--phone` to also show the interface on your phone (same
  Wi-Fi or network). The address with its access code appears on screen.
- **Working Windows PC or Mac:** run the launcher, and the interface opens in the browser.
- **Your phone:** the 📷 button sends a photo (a blue screen, a BIOS error) for the AI to read.

## 6. Mac notes

- **Apple Silicon:** these Macs can't boot from any USB. Use Mac assist mode in macOS
  (`sh /Volumes/Ventoy/FreshFlash/launch.sh`). If macOS won't start, use Apple's own Recovery.
- **Intel Macs with a T2 chip:** start up holding Command-R, open Startup Security Utility,
  set Secure Boot to *No Security* and allow booting from external media. Then hold Option at
  startup and pick the USB. Bring a USB keyboard and mouse: the built-in ones need a
  T2-patched kernel, which the stock ISO doesn't include.

## 7. Test in a VM before a customer's machine

- [ ] The Ventoy menu shows both Fresh Flash entries with their names and the theme.
- [ ] **Linux:** boots to the interface, `AI: ready`, and the GPU check shows Vulkan on real hardware.
- [ ] **Linux:** opening GParted or TestDisk from Tools appears over the interface. Closing it returns.
- [ ] **Linux:** with a test NTFS disk, the Windows installs check, backup and ntfs check all work.
- [ ] **WinPE:** `startnet.cmd` finds the stick, `--check` passes, and `llama-server.exe` starts.
      If it doesn't, read `FreshFlash/engine/server.log` and use `--remote` meanwhile.
- [ ] **WinPE:** DISM scan and robocopy backup work against a test Windows VM disk.
- [ ] **WinPE `--phone`:** the interface opens on your phone, and approvals show there.
- [ ] **Mac:** `sh launch.sh` opens the interface, and the disks and storage checks return data.

## 8. Unit tests (any OS)

```
python -m unittest discover tests
```
