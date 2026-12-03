"""Case file: every session gets its own folder with a running journal and a
customer-ready report written when the session ends."""

from __future__ import annotations

import datetime as dt
import html
import json
import re
from pathlib import Path


class CaseFile:
    def __init__(self, cases_dir: Path, label: str = ""):
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
        safe = re.sub(r"[^A-Za-z0-9 _-]", "", label).strip().replace(" ", "_")[:40]
        self.folder = cases_dir / (f"{stamp}_{safe}" if safe else stamp)
        self.label = label or "Unnamed job"
        self.findings: list[str] = []
        self.actions: list[str] = []
        self._ok = True
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self._ok = False  # read-only media: keep going, just don't save

    @property
    def saving(self) -> bool:
        return self._ok

    def log(self, kind: str, data) -> None:
        if not self._ok:
            return
        entry = {"t": dt.datetime.now().isoformat(timespec="seconds"), "kind": kind, "data": data}
        with open(self.folder / "journal.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")

    def add_finding(self, text: str) -> None:
        self.findings.append(text)
        self.log("finding", text)

    def add_action(self, text: str) -> None:
        self.actions.append(text)
        self.log("action", text)

    def write_report(self) -> Path | None:
        if not self._ok:
            return None
        now = dt.datetime.now().strftime("%d %b %Y %H:%M")
        md = [f"# Service report: {self.label}", f"_Generated {now} by AI Preboot Fresh Flash Recovery_", "",
              "## Findings"]
        md += [f"- {f}" for f in self.findings] or ["- None recorded"]
        md += ["", "## Actions taken"]
        md += [f"- {a}" for a in self.actions] or ["- None recorded"]
        (self.folder / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")

        def items(xs):
            return "".join(f"<li>{html.escape(x)}</li>" for x in xs) or "<li>None recorded</li>"

        page = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Service report - {html.escape(self.label)}</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;max-width:760px;margin:40px auto;color:#222}}
h1{{border-bottom:3px solid #3ef0c0;padding-bottom:6px}}h2{{color:#0b8f72}}
small{{color:#777}}</style></head><body>
<h1>Service report: {html.escape(self.label)}</h1><small>Generated {now} by AI Preboot Fresh Flash Recovery</small>
<h2>Findings</h2><ul>{items(self.findings)}</ul>
<h2>Actions taken</h2><ul>{items(self.actions)}</ul></body></html>"""
        out = self.folder / "report.html"
        out.write_text(page, encoding="utf-8")
        return out
