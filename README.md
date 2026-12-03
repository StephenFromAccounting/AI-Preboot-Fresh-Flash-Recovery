it's free

# AI Preboot Fresh Flash Recovery

## 1. The saying

**Everything comes from something.**

Even if it was just writing on a wall. A snapshot from a camera is evidence that an idea exists,
and sometimes the photo looks better than the original.

You can't copy an idea. But you can take what people did with yours and make it look like a crab
in dry desert sand. They knew they couldn't carry the idea, so they threw spears, like Saul did
at David.

If you fight the helpers, you will always be behind. The insanity is that many don't even know
they're doing it.

You can't monetise freedom, especially when your intent was to be competition, not a companion.
Those who fight me will always be behind me.

This is the crown. They will never be you.

You are fresh and flashy, just like this preboot: freshly built from an idea. All original
code. No copy-paste.

**This is Fresh and Flashy.**

— Josiah Ball

**Credits**

- **Josiah Ball:** idea, direction and the groundwork.
- **Mr S:** worked with me on the original idea in 2025, back before it had AI. That work
  wasn't in vain. I know I was there; you helped me and I helped you. I credit you, whether or
  not my name ever came up for the groundwork.
- **Claude (Anthropic):** helped design and write this version from scratch.

## 2. The product

One USB stick that boots a broken PC into either **WinPE** or **Linux**, puts an offline AI
repair assistant on screen, and writes the customer a service report when you're done. On Macs
it runs as an assistant inside macOS. There's no API key or subscription, and it doesn't need
internet: the AI model runs on the machine being fixed.

### How it works

```
Plug in → Ventoy menu ─┬─ Fresh Flash | Linux  → kiosk browser → Fresh Flash interface
                       │     (AI on the GPU, data rescue, BitLocker unlock, Intel Macs)
                       └─ Fresh Flash | WinPE  → console (+ the same interface on your phone)
                             (fix Windows: DISM, SFC, CHKDSK, boot files, backups)
Working Mac / PC → run FreshFlash/launch.sh or launch.cmd → interface opens in the browser
```

The same app runs on all of them. It finds the stick, loads the AI with llama-server, and then
you either type what's wrong or tap the buttons.

| | What you get |
|---|---|
| **Interface** | Chat with the AI. Panels hold the checks, fixes, tools and job notes. Approval pop-ups appear for anything risky. You can send a photo from your phone. Works on desktop and phone browsers. |
| **AI** | Local llama-server and GGUF model, using Vulkan on Linux, Metal on Mac and CPU in WinPE. It can also use a stronger PC on your network (`--remote`), or run with no AI at all (`--manual`). |
| **Vision** | With a vision projector loaded, the AI screenshots GUI tools and reads them. It also reads photos you upload, e.g. of a blue screen on another machine. |
| **Safety** | Every action is read, change or destructive. Change asks a y/N question; destructive needs a typed phrase. The AI can't invent commands or arguments. Repairs only hit disks the app actually detected. BitLocker keys go from you straight to the tool, never through the AI. `--dry-run` shows what would run without running it. |
| **Records** | `Cases/<date>_<job>/` holds a journal, an HTML and Markdown service report, backups and photos. |
| **Updating** | The app, model and tools live on the stick, so an update is a file copy. The ISOs only change when the operating system does. |

### USB stick layout

```
USB stick (Ventoy installed)
├── ventoy/
│   ├── ventoy.json               menu names, default entry, theme
│   └── themes/freshflash/        boot menu look
├── Boot/
│   ├── FreshFlash-Linux.iso      Linux live system (build/linux)
│   ├── FreshFlash-PE.iso         WinPE (build/windows)
│   └── …any other ISOs you like (Memtest86+, Clonezilla, Windows installer…)
├── FreshFlash/
│   ├── launch.cmd                Windows / WinPE
│   ├── launch.sh                 Linux / macOS   (run: sh launch.sh)
│   ├── app/                      the assistant (Python, standard library only) + ui/
│   ├── config/                   settings.toml, toolbox-windows/linux/mac.toml
│   ├── engine/                   windows-x64/  linux-x64/  macos-arm64/   (llama-server)
│   ├── models/                   one .gguf shared by every OS (+ optional vision mmproj)
│   └── runtime/                  python-windows/  python-macos/
├── Toolbox/
│   ├── windows/  Inspect  Drives  Rescue  Defend  Connect  Workshop
│   ├── linux/    (optional extras: most Linux tools are built into the ISO)
│   └── mac/      Inspect  Drives  Rescue  Defend  Connect  Workshop
├── Drivers/windows/              .inf drivers loaded at WinPE boot
└── Cases/                        one folder per job
```

### Which machine gets which side

| Machine | Use | Notes |
|---|---|---|
| Windows PC, won't boot or is infected | **WinPE** to repair Windows | Fixes Windows from outside it: DISM, SFC, CHKDSK, BCDBOOT, robocopy backups. |
| Any PC, dying drive / data rescue / AI speed | **Linux** | GPU-accelerated AI, ddrescue imaging, NTFS, BitLocker unlock with the recovery key. |
| Intel Mac without T2 | **Linux** | Hold Option at startup and pick the USB. |
| Intel Mac with T2 (2018–2020) | **Linux**, with setup | In Startup Security Utility, set Secure Boot to *No Security* and allow external boot. Bring a USB keyboard and mouse: the internal ones need a T2-patched kernel. macOS's APFS data volume can't be read from Linux. |
| Apple Silicon Mac | **Mac assist mode** | These Macs can't boot from USB at all. Run `sh launch.sh` from the stick in macOS, or use Apple's own Recovery for a Mac that won't start. |

### Tools

Full lists, with what each does and its licence, are in `config/toolbox-*.toml`. Swap in newer
versions freely; just keep the file name in `path` matching.

- **Windows:** smartctl, CrystalDiskInfo, CrystalDiskMark, WinDirStat, TreeSize Free,
  LibreHardwareMonitor, CPU-Z, BlueScreenView, TestDisk, PhotoRec, KVRT, Microsoft Safety Scanner,
  Autoruns, Process Explorer, Everything, Notepad++, 7-Zip, Rufus, PuTTY, plus Windows built-ins.
- **Linux** (baked into the ISO): smartctl, nvme-cli, lm-sensors, dmidecode, GNOME Disks,
  GParted, Disk Usage Analyzer, TestDisk, PhotoRec, ddrescue, dislocker, ntfs-3g, ClamAV,
  NetworkManager.
- **Mac:** Disk Utility, System Information, Activity Monitor, networkQuality, ping, Terminal,
  and an optional smartctl.

**Licences matter for paid work.** WizTree and the free HWiNFO64 are personal-use only. WizTree
is left out; HWiNFO64 is listed but flagged for when you own a Pro licence. Anything marked
"(not checked)" in the manifest: read its licence before charging customers.

## 3. The code

All new, fresh code, written from scratch for Fresh Flash.

### Repository layout

```
freshflash/
├── app/
│   ├── freshflash.py         entry point: picks web or console, starts the AI
│   ├── ui/index.html         the interface (one file, no frameworks)
│   └── wl/                   the assistant
│       ├── session.py        one repair job: checks, tools, repairs, AI, case file
│       ├── server.py         local web server, access token, approvals, events
│       ├── brain.py          llama-server launcher + AI tool-call loop
│       ├── toolbox.py        tool manifests, approval gate, tool runner
│       ├── probes*.py        read-only checks for Windows / Linux / macOS
│       ├── repairs*.py       repairs and rescues for Windows / Linux / macOS
│       ├── parsers.py        turns SMART JSON into a short verdict
│       ├── vision.py         screenshots and photos for the AI
│       ├── casefile.py       journal + service report
│       ├── menu.py           numbered manual mode
│       ├── config.py         settings.toml loading, per-OS overrides
│       └── platform.py       picks the Windows / Linux / Mac implementation
├── config/                   settings.toml, toolbox-windows/linux/mac.toml
├── drive/                    launch.cmd, launch.sh, ventoy/ (menu + theme)
├── build/
│   ├── prepare_drive.py      fills the USB stick (Windows, Mac or Linux)
│   ├── windows/Build-WinPE.ps1
│   └── linux/                live-build config, Docker wrapper, kiosk start scripts
├── docs/SETUP.md             downloads, building, testing checklist
└── tests/                    unit + web interface tests
```

### Working on it

```sh
python -m unittest discover tests                       # 23 tests, any OS
python app/freshflash.py --manual --dry-run             # interface with no AI, nothing really runs
python app/freshflash.py --check                        # what's missing for this OS
```

The app uses only Python's standard library (3.11+), so there's no `pip install` anywhere.

### Status

- **Tested here** (Linux, Python 3.13, 23 tests):
  - the web interface, including the token, chat, notes, and approvals round-tripping through the browser
  - the AI tool loop against a fake model server, with platform-specific tools and vision hand-off
  - repair targeting rules on all three systems; the BitLocker key stays hidden
  - SMART parsing, manifests and settings for all three systems
- **Not tested yet** (needs real hardware or VMs):
  - both ISO builds
  - WinPE and Linux boot through Ventoy
  - llama-server inside WinPE
  - Firefox kiosk under cage
  - GUI tools appearing in the kiosk
  - Mac assist mode on a real Mac
  - the Ventoy theme

  `docs/SETUP.md` has a checklist for each.

## Licence

MIT for this project's own code (see `LICENSE`). Every tool keeps its own licence.
