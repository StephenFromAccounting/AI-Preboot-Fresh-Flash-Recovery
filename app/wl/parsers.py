"""Turn bulky tool output into a short verdict a small model can reason about.
A tool opts in with `parser = "<name>"` in toolbox.toml."""

from __future__ import annotations

import json

# ATA attributes that matter most for "is this drive dying" (id -> label)
ATA_WATCH = {
    5: "reallocated_sectors",
    187: "reported_uncorrectable",
    188: "command_timeouts",
    197: "pending_sectors",
    198: "offline_uncorrectable",
    199: "crc_errors_cable",
}


def smartctl_json(raw: str) -> dict:
    """Summarise `smartctl -a -j <dev>` output."""
    try:
        d = json.loads(raw)
    except json.JSONDecodeError:
        return {"parsed": False}
    out: dict = {
        "parsed": True,
        "model": d.get("model_name") or d.get("scsi_model_name"),
        "serial": d.get("serial_number"),
        "smart_passed": (d.get("smart_status") or {}).get("passed"),
        "temp_c": (d.get("temperature") or {}).get("current"),
        "power_on_hours": (d.get("power_on_time") or {}).get("hours"),
        "endurance_used_pct": d.get("endurance_used", {}).get("current_percent")
        if isinstance(d.get("endurance_used"), dict) else d.get("endurance_used"),
    }
    nvme = d.get("nvme_smart_health_information_log")
    if nvme:
        out["nvme"] = {k: nvme.get(k) for k in (
            "critical_warning", "percentage_used", "available_spare",
            "available_spare_threshold", "media_errors", "unsafe_shutdowns")}
    table = ((d.get("ata_smart_attributes") or {}).get("table")) or []
    watched = {}
    for row in table:
        label = ATA_WATCH.get(row.get("id"))
        if label:
            watched[label] = (row.get("raw") or {}).get("value")
    if watched:
        out["ata_watch"] = watched

    flags = []
    if out["smart_passed"] is False:
        flags.append("SMART overall health FAILED - back up data now")
    for key in ("reallocated_sectors", "pending_sectors", "offline_uncorrectable", "reported_uncorrectable"):
        if (watched.get(key) or 0) > 0:
            flags.append(f"{key}={watched[key]} (surface damage)")
    if (watched.get("crc_errors_cable") or 0) > 0:
        flags.append("CRC errors: check or replace the SATA cable before blaming the drive")
    if nvme:
        if nvme.get("critical_warning"):
            flags.append(f"NVMe critical_warning={nvme['critical_warning']}")
        if (nvme.get("media_errors") or 0) > 0:
            flags.append(f"NVMe media_errors={nvme['media_errors']}")
        if (nvme.get("percentage_used") or 0) >= 90:
            flags.append(f"NVMe wear {nvme['percentage_used']}% of rated life")
        spare, thresh = nvme.get("available_spare"), nvme.get("available_spare_threshold")
        if spare is not None and thresh is not None and spare <= thresh:
            flags.append("NVMe spare blocks at or below threshold")
    if (out["temp_c"] or 0) >= 60:
        flags.append(f"Running hot: {out['temp_c']}C")
    out["flags"] = flags
    out["verdict"] = "attention" if flags else "no red flags"
    return out


PARSERS = {"smartctl_json": smartctl_json}
