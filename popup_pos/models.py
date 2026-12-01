"""The two shapes everything else in the toolkit works with.

Device  - one piece of equipment, cleaned up from a row of the MDM export.
Finding - one problem a rule found, with how bad it is and how to fix it.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

BLOCKER = "Blocker"   # must be fixed before the event can sign off
WARNING = "Warning"   # should be fixed, but doesn't stop the event


@dataclass
class Device:
    asset_tag: str
    serial: str
    mac: str
    device_type: str
    model: str
    os_version: str
    app_version: str
    firmware: str
    mdm_enrolled: bool
    last_checkin: datetime | None
    battery_pct: int | None
    wifi_profile: str
    keys_loaded: bool | None      # payment terminals only; None = not applicable
    tamper_check: str             # "pass", "fail", or "" (not done / not applicable)
    lane: str
    paired_to: str


@dataclass
class Finding:
    rule_id: str      # e.g. "RD-005"
    severity: str     # BLOCKER or WARNING
    asset_tag: str    # the device, or the network name for network findings
    title: str        # short: what's wrong
    detail: str       # specifics: what we saw vs. what the standard wants
    fix: str          # what the technician should do
