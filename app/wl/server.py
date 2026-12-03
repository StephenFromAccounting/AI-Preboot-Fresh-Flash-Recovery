"""Web interface: a small local HTTP server (standard library only) plus ui/index.html.

Every /api call needs the session token, so another device on the network (e.g. your phone
when the PC is in WinPE) can only connect if you give it the address shown on screen."""

from __future__ import annotations

import json
import secrets
import threading
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

UI_DIR = Path(__file__).resolve().parent.parent / "ui"
MAX_UPLOAD = 6 * 1024 * 1024
APPROVAL_TIMEOUT = 900          # seconds before an unanswered approval counts as "no"


class EventBus:
    def __init__(self):
        self.events: list[dict] = []
        self.cond = threading.Condition()

    def emit(self, kind: str, **data) -> dict:
        with self.cond:
            ev = {"id": len(self.events) + 1, "t": time.time(), "kind": kind, **data}
            self.events.append(ev)
            self.cond.notify_all()
            return ev

    def since(self, after: int, wait: float = 20.0) -> list[dict]:
        with self.cond:
            if len(self.events) <= after:
                self.cond.wait(timeout=wait)
            return self.events[after:]


class Approvals:
    """Bridges Gatekeeper (which blocks) and the browser (which answers later)."""

    def __init__(self, bus: EventBus):
        self.bus = bus
        self.pending: dict[str, dict] = {}
        self.lock = threading.Lock()

    def __call__(self, request: dict) -> str:
        rid = uuid.uuid4().hex[:12]
        slot = {"request": {**request, "id": rid}, "done": threading.Event(), "answer": ""}
        with self.lock:
            self.pending[rid] = slot
        self.bus.emit("approval", request=slot["request"])
        slot["done"].wait(APPROVAL_TIMEOUT)
        with self.lock:
            self.pending.pop(rid, None)
        self.bus.emit("approval_closed", id=rid)
        return slot["answer"]

    def answer(self, rid: str, text: str) -> bool:
        with self.lock:
            slot = self.pending.get(rid)
        if not slot:
            return False
        slot["answer"] = text
        slot["done"].set()
        return True

    def open_requests(self) -> list[dict]:
        with self.lock:
            return [s["request"] for s in self.pending.values()]


class WebApp:
    def __init__(self, settings, session_factory):
        self.s = settings
        self.token = secrets.token_urlsafe(12)
        self.bus = EventBus()
        self.approvals = Approvals(self.bus)
        self.session = session_factory(approver=self.approvals, log=self._log)
        self.httpd: ThreadingHTTPServer | None = None

    def _log(self, text: str) -> None:
        self.bus.emit("activity", text=str(text))

    def _background(self, label: str, fn, *args) -> str:
        job = uuid.uuid4().hex[:8]

        def run():
            self.bus.emit("busy", job=job, label=label)
            try:
                result = fn(*args)
            except Exception as exc:     # never let a worker thread die silently
                result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            self.bus.emit("result", job=job, label=label, result=result)
        threading.Thread(target=run, daemon=True).start()
        return job

    def _chat(self, text: str, image: str | None = None):
        self.bus.emit("user", text=text or "", image=image)
        reply = self.session.ask(text, image_path=image)
        self.bus.emit("assistant", text=reply)
        return {"ok": True}

    # ---- request handling -----------------------------------------------------------
    def handle(self, method: str, path: str, query: dict, body: bytes, headers) -> tuple[int, str, bytes]:
        if method == "GET" and path in ("/", "/index.html"):
            return 200, "text/html; charset=utf-8", (UI_DIR / "index.html").read_bytes()
        if not path.startswith("/api/"):
            return 404, "text/plain", b"Not found"
        token = headers.get("X-Token") or (query.get("token") or [""])[0]
        if not secrets.compare_digest(token, self.token):
            return 403, "application/json", b'{"error":"bad token"}'

        def ok(obj):
            return 200, "application/json", json.dumps(obj, default=str).encode()

        ctype = headers.get("Content-Type", "")
        data = {}
        if body and ctype.startswith("application/json"):
            try:
                data = json.loads(body)
            except json.JSONDecodeError:
                return 400, "application/json", b'{"error":"bad json"}'

        if method == "GET" and path == "/api/state":
            st = self.session.state()
            st["approvals"] = self.approvals.open_requests()
            st["targets"] = self._safe_targets()
            return ok(st)
        if method == "GET" and path == "/api/events":
            after = int((query.get("after") or ["0"])[0])
            return ok({"events": self.bus.since(after)})
        if method == "GET" and path == "/api/report":
            out = self.session.case.write_report()
            if not out:
                return 409, "application/json", b'{"error":"drive is read-only"}'
            return 200, "text/html; charset=utf-8", out.read_bytes()
        if method != "POST":
            return 405, "application/json", b'{"error":"method"}'

        if path == "/api/chat":
            return ok({"job": self._background("chat", self._chat, str(data.get("text", "")))})
        if path == "/api/probe":
            name = str(data.get("name", ""))
            return ok({"job": self._background(f"check: {name}", self.session.probe, name)})
        if path == "/api/tool":
            tid, preset = str(data.get("id", "")), str(data.get("preset") or "open")
            return ok({"job": self._background(f"tool: {tid}", self.session.tool, tid, preset)})
        if path == "/api/repair":
            action, target = str(data.get("action", "")), str(data.get("target", ""))
            return ok({"job": self._background(f"fix: {action} on {target}", self.session.repair, action, target)})
        if path == "/api/answer":
            return ok({"ok": self.approvals.answer(str(data.get("id", "")), str(data.get("answer", "")))})
        if path == "/api/note":
            text = str(data.get("text", "")).strip()
            if text:
                (self.session.case.add_action if data.get("kind") == "action" else self.session.case.add_finding)(text)
            return ok({"ok": bool(text)})
        if path == "/api/case":
            self.session.case.label = str(data.get("label", "")).strip() or self.session.case.label
            return ok({"ok": True})
        if path == "/api/image":
            if len(body) > MAX_UPLOAD:
                return 413, "application/json", b'{"error":"image over 6 MB"}'
            ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(ctype)
            if not ext:
                return 415, "application/json", b'{"error":"png, jpeg or webp only"}'
            folder = self.session.case.folder / "photos"
            folder.mkdir(parents=True, exist_ok=True)
            f = folder / f"photo_{time.strftime('%H%M%S')}{ext}"
            f.write_bytes(body)
            question = (query.get("q") or [""])[0]
            return ok({"job": self._background("photo", self._chat, question, str(f))})
        return 404, "application/json", b'{"error":"unknown endpoint"}'

    def _safe_targets(self) -> list[str]:
        try:
            return self.session.repairer.targets()
        except Exception:
            return []

    # ---- server ---------------------------------------------------------------------
    def serve(self, host: str, port: int) -> ThreadingHTTPServer:
        app = self

        class Handler(BaseHTTPRequestHandler):
            def _go(self, method):
                u = urlparse(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(min(length, MAX_UPLOAD + 1)) if length else b""
                try:
                    code, ctype, payload = app.handle(method, u.path, parse_qs(u.query), body, self.headers)
                except Exception as exc:
                    code, ctype, payload = 500, "application/json", json.dumps({"error": str(exc)}).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(payload)

            def do_GET(self):
                self._go("GET")

            def do_POST(self):
                self._go("POST")

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer((host, port), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self.httpd

    def url(self, host: str | None = None) -> str:
        h, p = self.httpd.server_address[:2]
        return f"http://{host or ('127.0.0.1' if h in ('0.0.0.0', '') else h)}:{p}/?token={self.token}"

    def shutdown(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
