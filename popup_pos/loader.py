"""Read the input files and turn them into clean Python objects.

CSV gives us everything as text. This is the one place that converts text
into real types (yes -> True, "95" -> 95, timestamps -> datetime), so the
rules never have to worry about messy input.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from .models import Device


def _yes_no(value: str) -> bool | None:
    value = (value or "").strip().lower()
    if value in ("yes", "true", "y", "1"):
        return True
    if value in ("no", "false", "n", "0"):
        return False
    return None


def _int_or_none(value: str) -> int | None:
    value = (value or "").strip()
    return int(value) if value else None


def _time_or_none(value: str) -> datetime | None:
    value = (value or "").strip()
    return datetime.fromisoformat(value) if value else None


def load_devices(path: str | Path) -> list[Device]:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return [
        Device(
            asset_tag=r["asset_tag"].strip(),
            serial=r["serial"].strip(),
            mac=r["mac"].strip(),
            device_type=r["device_type"].strip(),
            model=r["model"].strip(),
            os_version=r["os_version"].strip(),
            app_version=r["app_version"].strip(),
            firmware=r["firmware"].strip(),
            mdm_enrolled=_yes_no(r["mdm_enrolled"]) is True,
            last_checkin=_time_or_none(r["last_checkin"]),
            battery_pct=_int_or_none(r["battery_pct"]),
            wifi_profile=r["wifi_profile"].strip(),
            keys_loaded=_yes_no(r["keys_loaded"]),
            tamper_check=r["tamper_check"].strip().lower(),
            lane=r["lane"].strip(),
            paired_to=r["paired_to"].strip(),
        )
        for r in rows
    ]


def load_returns(path: str | Path) -> dict[str, dict]:
    """Post-event returns log, keyed by asset tag for quick lookup."""
    with open(path, newline="", encoding="utf-8") as fh:
        return {r["asset_tag"].strip(): r for r in csv.DictReader(fh)}


def load_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
