"""AI Preboot Fresh Flash Recovery: entry point.

    python freshflash.py                  pick the best interface for this machine
    python freshflash.py --ui web         browser interface
    python freshflash.py --ui console     text console (default inside WinPE)
    python freshflash.py --phone          also let a phone on the same network open the interface
    python freshflash.py --manual         no AI, menus/buttons only
    python freshflash.py --remote URL     use a model server elsewhere on the network
    python freshflash.py --dry-run        show what would run, run nothing
    python freshflash.py --check          validate config and toolbox, then exit
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
from pathlib import Path

# The embeddable Windows Python runs in isolated mode and doesn't add the script folder
# to sys.path, so add it before importing the package.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from wl import __version__  # noqa: E402
from wl.config import load_settings  # noqa: E402
from wl.menu import run_menu  # noqa: E402
from wl.session import Session  # noqa: E402
from wl.toolbox import ManifestError, load_manifest  # noqa: E402

NAME = "AI Preboot Fresh Flash Recovery"
TAGLINE = "Everything comes from something."


def in_winpe() -> bool:
    return os.name == "nt" and os.environ.get("SystemDrive", "").upper() == "X:"


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))   # no packet is sent; just picks the outbound interface
            return s.getsockname()[0]
    except OSError:
        return socket.gethostbyname(socket.gethostname())


def check(settings) -> int:
    try:
        tools = load_manifest(settings.manifest, settings.toolbox_dir)
    except (ManifestError, OSError) as exc:
        print(f"[setup] Toolbox manifest problem: {exc}")
        return 2
    missing = [t for t in tools.values() if not t.installed]
    print(f"{NAME} v{__version__}  ({settings.platform})")
    print(f"Root:      {settings.root}")
    print(f"Toolbox:   {settings.toolbox_dir}  ({len(tools) - len(missing)}/{len(tools)} tools present)")
    for t in missing:
        print(f"  missing  {t.id:<22} {t.full_path}")
    b = settings.brain
    print(f"Brain:     mode={b.mode}")
    if b.mode == "local":
        for label, rel in (("engine", b.server_exe), ("model", b.model_file), ("vision", b.mmproj_file)):
            if rel:
                p = settings.resolve(rel)
                print(f"  {label:<7}  {'ok     ' if p.exists() else 'MISSING'} {p}")
    return 0


def run_web(settings, kiosk: bool) -> int:
    from wl.server import WebApp

    app = WebApp(settings, lambda approver, log: Session(settings, approver=approver, log=log))
    try:
        app.serve(settings.ui.listen, settings.ui.port)
    except OSError as exc:
        print(f"[ui] Can't open port {settings.ui.port}: {exc}")
        return 3
    local_url = app.url()
    print(f"\n  {NAME}\n  {TAGLINE}\n")
    print(f"  Interface: {local_url}")
    if settings.ui.listen not in ("127.0.0.1", "localhost"):
        print(f"  From your phone (same network): {app.url(lan_ip())}")
    url_file = Path(os.environ.get("FRESHFLASH_URL_FILE", "")) if os.environ.get("FRESHFLASH_URL_FILE") else None
    if url_file:
        url_file.write_text(local_url)

    threading.Thread(target=app.session.wake_ai, daemon=True).start()
    if settings.ui.open_browser and not kiosk:
        import webbrowser
        webbrowser.open(local_url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print()
    finally:
        path = app.session.close()
        app.shutdown()
        if path:
            print(f"[case] Report saved to {path}")
    return 0


def run_console(settings, phone: bool) -> int:
    print(f"\n  {NAME}  v{__version__}\n  {TAGLINE}\n")
    try:
        label = input("Job name (customer / device, Enter to skip): ").strip()
    except EOFError:
        label = ""
    session = Session(settings, label=label)
    if not session.case.saving:
        print("[case] Drive is read-only: reports will not be saved.")
    if phone:
        # Second door: the same job, driven from a phone browser.
        from wl.server import WebApp
        app = WebApp(settings, lambda approver, log: session)
        app.serve("0.0.0.0", settings.ui.port)
        print(f"[ui] Phone interface: {app.url(lan_ip())}")
    installed = sum(t.installed for t in session.tools.values())
    print(f"[toolbox] {installed}/{len(session.tools)} tools found")
    status = session.wake_ai()
    try:
        if session.agent is None:
            print(f"[brain] {status} — opening manual mode.")
            run_menu(session)
            return 0
        extra = "  /look <image>" if session.agent.vision else ""
        print(f"[brain] Ready{' (vision on)' if extra else ''}. Describe the problem.")
        print(f"[brain] Commands: /manual  /report{extra}  /quit")
        while True:
            try:
                text = input("\nTech> ").strip()
            except EOFError:
                break
            if not text:
                continue
            if text in ("/quit", "/exit", "exit", "quit"):
                break
            if text == "/manual":
                run_menu(session)
                continue
            if text == "/report":
                path = session.case.write_report()
                print(f"[case] Report written: {path}" if path else "[case] Not saved (read-only drive).")
                continue
            if text.startswith("/look "):
                print(f"\nFresh Flash> {session.ask(None, image_path=text[6:].strip().strip(chr(34)))}")
                continue
            print(f"\nFresh Flash> {session.ask(text)}")
    except KeyboardInterrupt:
        print()
    finally:
        path = session.close()
        if path:
            print(f"[case] Report saved to {path}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=NAME)
    ap.add_argument("--ui", choices=("auto", "web", "console"), default="auto")
    ap.add_argument("--kiosk", action="store_true", help="web UI without opening a browser (Linux ISO)")
    ap.add_argument("--phone", action="store_true", help="let a phone on the same network connect")
    ap.add_argument("--manual", action="store_true", help="no AI")
    ap.add_argument("--remote", metavar="URL", help="OpenAI-compatible endpoint, e.g. http://192.168.1.50:8080/v1")
    ap.add_argument("--dry-run", action="store_true", help="never actually run tools or repairs")
    ap.add_argument("--check", action="store_true", help="validate setup and exit")
    ap.add_argument("--root", help="Fresh Flash folder (default: parent of this script)")
    a = ap.parse_args(argv)

    root = Path(a.root).resolve() if a.root else HERE.parent
    settings = load_settings(root, {
        "mode": "off" if a.manual else None, "remote": a.remote, "dry_run": a.dry_run,
        "listen": "0.0.0.0" if a.phone else None, "no_browser": a.kiosk,
    })
    if a.check:
        return check(settings)

    ui = a.ui
    if ui == "auto":
        ui = "console" if in_winpe() else "web"
    if a.kiosk:
        ui = "web"
    try:
        return run_web(settings, a.kiosk) if ui == "web" else run_console(settings, a.phone)
    except (ManifestError, OSError) as exc:
        print(f"[setup] {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
