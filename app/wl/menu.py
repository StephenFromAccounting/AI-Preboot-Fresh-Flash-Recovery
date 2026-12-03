"""Manual mode: a plain numbered menu over the same checks, tools and repairs.
Used when there's no AI, or in WinPE when nobody has a browser handy."""

from __future__ import annotations

import json


def run_menu(session, ask=input, say=print) -> None:
    while True:
        entries: list[tuple[str, str, str]] = []
        for name, (_, desc) in session.plat.PROBES.items():
            entries.append(("probe", name, desc))
        for item in session.repairer.catalogue():
            entries.append(("repair", item["action"], f"{item['description'][:52]} [{item['risk']}]"))
        for tool in session.tools.values():
            if tool.installed:
                for preset in (sorted(tool.presets) if tool.kind == "cli" else ["open"]):
                    entries.append(("tool", f"{tool.id}:{preset}", f"{tool.name} [{tool.risk}]"))

        say("\n=== Fresh Flash manual mode ===")
        tags = {"probe": "check", "tool": "tool ", "repair": "fix  "}
        for i, (kind, key, desc) in enumerate(entries, 1):
            say(f"{i:>3}. [{tags[kind]}] {key:<28} {desc}")
        say("  n. add a note to the report    q. back / finish")
        try:
            choice = ask("Select: ").strip().lower()
        except EOFError:
            return
        if choice == "q":
            return
        if choice == "n":
            note = ask("Note: ").strip()
            if note:
                session.case.add_finding(note)
            continue
        if not choice.isdigit() or not 1 <= int(choice) <= len(entries):
            say("Not a valid choice.")
            continue
        kind, key, _ = entries[int(choice) - 1]
        if kind == "probe":
            result = session.probe(key)
        elif kind == "repair":
            targets = session.repairer.targets()
            say(f"Targets found: {', '.join(targets) or 'none'}")
            result = session.repair(key, ask("Target: ").strip())
        else:
            tool_id, preset = key.split(":", 1)
            result = session.tool(tool_id, preset)
        say(result.get("output") or json.dumps(result, indent=2, default=str))
