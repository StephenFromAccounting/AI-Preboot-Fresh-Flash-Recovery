it's free

# ⚡ AI Preboot Fresh Flash Recovery (v2.0.0)

**Developer:** Josiah Ball (built with Claude)
**Organisation:** Independent. No Pty Ltd, no trade secrets, no hidden folders.
**Status:** v2.0.0 · Open source (MIT) · No API key required, ever

AI Preboot Fresh Flash Recovery is one USB stick that boots a broken PC into **WinPE** or
**Linux**, puts an offline AI repair assistant on screen, and hands your customer a service report
when you're done. On Macs it runs as an assistant inside macOS. The AI runs on the machine being
fixed, so there's no cloud, no subscription, and no key sitting in a text file waiting to leak.

---

## 📜 The Saying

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

---

## ⚡ Features

* **Natural language, actually offline:** type *"blue screens on startup, find out why"* and it
  runs the checks itself. The model runs locally with llama-server, so there's nothing to paste in
  and nothing to rotate when it leaks.
* **Reads results, not just opens programs:** command-line tools have their output captured, and
  disk health becomes a plain verdict (bad sectors, NVMe wear, cable errors, heat). Launching an
  app and hoping for the best is a feature too, apparently. Just not this one.
* **Two boot sides, one stick:**
  * **WinPE** fixes Windows from outside it with DISM, SFC, CHKDSK, BCDBOOT and robocopy backups.
  * **Linux** runs the AI on the graphics card and handles dying drives (ddrescue), NTFS and
    BitLocker unlocks.
* **A real interface:** chat, checks, fixes, tools and job notes in a browser, on the PC or on
  your phone. Snap a photo of an error screen and the AI reads it.
* **Vision:** with a vision model loaded, the AI screenshots GUI tools and reads them itself.
* **Asks before it breaks things:**
  * **read** steps just run, **change** asks y/N, and **destructive** needs a typed phrase.
  * The AI can't invent commands, and repairs only touch disks the app actually detected.
  * Revolutionary, we know.
* **Works without the AI:** if the model can't load, you still get every button in manual mode,
  not a polite apology.
* **Every tool in the list exists in the folder tree.** We checked. It's a low bar, but someone
  has to clear it.
* **Macs too:**
  * Intel Macs boot the Linux side.
  * Apple Silicon Macs get Mac assist mode, because Apple doesn't let them boot from USB at all.
* **Licences checked for paid work:** free-for-personal-use tools are flagged or left out,
  because "it was free when I downloaded it" isn't a business model.

---

## 📦 Complete Installation Guide

Follow these phases to build your stick. Every download is free.

### Phase 1: Prerequisites

#### Download & install
* **Ventoy** (1.1.18 or newer). Install it onto the USB stick, which erases the stick.
* **Windows ADK** + **WinPE add-on** (10.1.26100.9457). Install these on a Windows PC to build
  the WinPE side.
* **Docker**, or a Debian 13 machine, to build the Linux side. It works from a Mac or PC.

#### Download only (keep them zipped, the setup script unpacks them)
* **Qwen3.5-4B** GGUF, Q4_K_M (Apache 2.0): the AI. On weaker machines use **Qwen3.5-2B**.
* Matching **mmproj** GGUF (optional): turns on vision.
* **llama.cpp** releases:
  * `win-cpu-x64` for WinPE
  * `ubuntu-vulkan-x64` for Linux
  * `macos-arm64` for Apple Silicon Macs
* **Python 3.14** Windows embeddable package, and **python-build-standalone** for macOS.

No `pip install`. The app uses only Python's standard library. We counted the dependencies so
you don't have to: there are none.

### Phase 2: Build the boot images

**WinPE side** (on Windows, in an Administrator PowerShell):
```powershell
cd build\windows
.\Build-WinPE.ps1                 # → C:\FF_Build\FreshFlash-PE.iso
.\Build-WinPE.ps1 -WiFi           # optional: Wi-Fi support
```

**Linux side** (on a Mac or PC with Docker):
```sh
cd build/linux
./build-in-docker.sh              # → build/linux/out/FreshFlash-Linux.iso
```

### Phase 3: Fill the stick

One script, any OS:
```sh
python3 build/prepare_drive.py --drive /Volumes/Ventoy \
  --model Qwen3.5-4B-Q4_K_M.gguf --mmproj mmproj-Qwen3.5-4B-F16.gguf \
  --engine-windows llama-…-bin-win-cpu-x64.zip \
  --engine-linux   llama-…-bin-ubuntu-vulkan-x64.tar.gz \
  --engine-mac     llama-…-bin-macos-arm64.tar.gz \
  --python-windows python-3.14.x-embed-amd64.zip \
  --python-mac     cpython-3.14.x-aarch64-apple-darwin-install_only.tar.gz \
  --iso-pe FreshFlash-PE.iso --iso-linux FreshFlash-Linux.iso
```
On Windows, use `--drive E:\` and `python`. Run it again any time to update; your settings, tools
and cases are kept.

### Phase 4: Add tools, boot and fix
1. Drop your tools into `Toolbox/<os>/<Category>/`, then match the file names in
   `FreshFlash/config/toolbox-<os>.toml`.
2. Check the setup: `FreshFlash/launch.cmd --check` or `sh FreshFlash/launch.sh --check`.
3. Boot the broken machine from the stick and pick **Fresh Flash | Linux** or
   **Fresh Flash | WinPE**.
4. Tell it what's wrong.

Full details and a VM test checklist are in `docs/SETUP.md`.

---

## 📂 File Tree (USB Stick)

```
[YOUR USB STICK]
├── ventoy/                       menu names + boot theme
├── Boot/
│   ├── FreshFlash-Linux.iso      Linux side
│   ├── FreshFlash-PE.iso         WinPE side
│   └── (any other ISOs you like)
├── FreshFlash/
│   ├── launch.cmd                Windows / WinPE
│   ├── launch.sh                 Linux / macOS
│   ├── app/                      the assistant + interface
│   ├── config/                   settings + tool lists per OS
│   ├── engine/                   llama-server per OS
│   ├── models/                   one AI model, shared by every OS
│   └── runtime/                  portable Python
├── Toolbox/
│   ├── windows/  Inspect · Drives · Rescue · Defend · Connect · Workshop
│   ├── linux/    (optional extras)
│   └── mac/      Inspect · Drives · Rescue · Defend · Connect · Workshop
├── Drivers/windows/              .inf drivers loaded at boot
└── Cases/                        one folder per job: journal, report, backups
```

---

## 🧩 Which Machine Gets Which Side

| Machine | Boot | Why |
|---|---|---|
| Windows PC that won't boot or is infected | **WinPE** | Fixes Windows from outside it |
| Dying drive, data rescue, wants a fast AI | **Linux** | GPU AI, ddrescue, BitLocker unlock |
| Intel Mac | **Linux** | T2 models need Secure Boot set to *No Security* and a USB keyboard |
| Apple Silicon Mac | **Mac assist mode** | Can't boot from USB; run `sh launch.sh` inside macOS |

---

## 🛠️ The Code

All new, fresh code, written from scratch for Fresh Flash.

```
app/freshflash.py      entry point: web interface or console
app/ui/index.html      the interface (one file, no frameworks)
app/wl/                checks, repairs, AI loop, tool runner, web server, reports
config/                settings + tool lists (Windows, Linux, Mac)
build/                 WinPE build, Linux build, cross-platform stick setup
tests/                 23 tests:  python -m unittest discover tests
```

Not yet tested on real hardware: both ISO builds, booting through Ventoy, llama-server inside
WinPE, the Linux kiosk, and Mac assist mode on a real Mac. `docs/SETUP.md` has the checklist.

---

## 🙏 Credits

* **Josiah Ball:** idea, direction and the groundwork.
* **Mr S:** worked with me on the original idea in 2025, back before it had AI. That work wasn't
  in vain. I know I was there; you helped me and I helped you. I credit you, whether or not my
  name ever came up for the groundwork.
* **Claude (Anthropic):** helped design and write this version from scratch.

---

## 🔓 Licence & Legal (Free Edition)

© 2026 Josiah Ball. Released under the **MIT License**. It's free. Not "free for authorised
personnel", just free.

* **Authorised Use Only:** authorised users include you, your mate, your nan, and anyone else
  with a USB stick. No contractor badge, no secret handshake.
* **No Distribution:** just kidding. Copy it, modify it, share it, fork it, learn from it.
  Reverse-engineering is pointless anyway: the source is right here, unminified, with comments.
* **Trade Secret:** none. Our "secret method for putting an AI on a recovery stick" is printed
  above, step by step, in plain English. Hard to keep a secret that has an installation guide.

Every third-party tool you add keeps its own licence. Check the ones marked "(not checked)" in
the tool lists before charging customers.

### 🏹 Our Policy (Robin Hood, but justified)

Mr S and I had sleepless nights on this. Only one of us seems to remember how much coffee we
drank and how late we went to bed. Sometimes the baby was crying, and I couldn't take that sound
for long. All the best to the parents out there.

Long story short: Mr S and I put the original idea together, an all-in-one recovery stick, and
Mr S decided to commit. Literally. I also know some of his code doesn't quite work. Not that I'm
going to tell him which part.

So here's the policy: **honour people, respect them, and reward the work they put in.** Credit
goes where it's earned, even to the ones who never credited you. And when good work was done for
free but your name was left off it, don't steal it. Build it better, from scratch, and give it
away free.

That's Robin Hood, but justified. Nothing taken from anyone. Everything given back.

One more lesson, learned the hard way: be careful who you call a friend. A friend of mine (not
Mr S) has made me cry four times. The last time, he went weeks without speaking to me, then out
of nowhere told me he "knows what I did." If you start seeing red flags, get out before you're in
too deep. Some people will take everything you give and still ask for more.

And in my experience, "I forgot" isn't always forgetting. Sometimes it's used as a weapon. People
who do that end up shooting themselves in the foot.

This is me, signing off. Thank you very much.

— Josiah Ball

---

## ⚠️ Liability Disclaimer

Provided **as-is**, without warranty. You're responsible for what you run on a customer's
machine. That said, this one asks before anything risky, backs up user files with one button,
and logs every step to the job folder. **Back up first.** We even built the button for it.
