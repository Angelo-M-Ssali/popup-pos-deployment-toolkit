"""Readiness rules RD-001 to RD-010: is every device ready to sell?

Each rule compares one fact about a device against config/standards.json.
A Blocker means "don't open with this device"; a Warning means "fix it soon".
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .models import BLOCKER, WARNING, Device, Finding


def parse_version(text: str) -> tuple[int, ...]:
    """'4.10.2' -> (4, 10, 2). Compare as numbers, never as text:
    as text, '4.10' sorts BELOW '4.9', which would wrongly flag a newer version."""
    return tuple(int(part) for part in text.split("."))


def version_below(have: str, need: str) -> bool:
    """True when 'have' is missing or older than 'need'."""
    if not have:
        return True
    return parse_version(have) < parse_version(need)


def check_device(d: Device, std: dict, as_of: datetime) -> list[Finding]:
    """Rules RD-001 to RD-009: everything we can check one device at a time."""
    found: list[Finding] = []

    def add(rule, severity, title, detail, fix):
        found.append(Finding(rule, severity, d.asset_tag, title, detail, fix))

    # RD-001 MDM enrollment. Unmanaged = no profiles, no app pushes, no remote wipe if lost.
    if not d.mdm_enrolled:
        add("RD-001", BLOCKER, "Not enrolled in MDM",
            "Device is not managed, so it can't receive profiles or apps, or be wiped remotely.",
            "Enroll the device in MDM and confirm the event profile installs.")

    # RD-002 Operating system version.
    need_os = std["os_min"].get(d.device_type)
    if need_os and version_below(d.os_version, need_os):
        add("RD-002", BLOCKER, "OS below standard",
            f"OS {d.os_version or 'unknown'}; standard is {need_os} or later.",
            "Push the OS update through MDM, then reboot and recheck.")

    # RD-003 POS app installed and current. Every lane must run the same version.
    app = std["app"]
    if d.device_type in app["device_types"] and version_below(d.app_version, app["min_version"]):
        detail = (f"{app['name']} is not installed." if not d.app_version else
                  f"{app['name']} {d.app_version}; standard is {app['min_version']} or later.")
        add("RD-003", BLOCKER, "POS app missing or out of date", detail,
            f"Push {app['name']} {app['min_version']} through MDM.")

    # RD-004 Firmware. Payment terminals must run approved firmware (blocker);
    # for printers and scanners, old firmware is a warning.
    need_fw = std["firmware_min"].get(d.device_type)
    if need_fw and version_below(d.firmware, need_fw):
        severity = BLOCKER if d.device_type == "payment_terminal" else WARNING
        add("RD-004", severity, "Firmware below standard",
            f"Firmware {d.firmware or 'unknown'}; standard is {need_fw} or later.",
            "Update firmware with the vendor's management tool before staging.")

    if d.device_type == "payment_terminal":
        # RD-005 Encryption keys. Without injected keys the terminal can't encrypt cards.
        if d.keys_loaded is not True:
            add("RD-005", BLOCKER, "Encryption keys not loaded",
                "The terminal has no payment keys, so it can't take cards.",
                "Send the terminal for key injection; swap in a keyed spare.")

        # RD-006 Tamper check. A failed or skipped check could mean a skimmer.
        if d.tamper_check != "pass":
            state = "failed" if d.tamper_check == "fail" else "not done"
            add("RD-006", BLOCKER, f"Tamper check {state}",
                "Physical tamper inspection did not pass. Never deploy an unverified terminal.",
                "Quarantine the terminal, tag it, and report it. Use a verified spare.")

    # RD-007 Battery. Handhelds must last a full shift without hunting for outlets.
    if d.battery_pct is None or d.battery_pct < std["battery_min_pct"]:
        add("RD-007", WARNING, "Battery below staging threshold",
            f"Battery {d.battery_pct if d.battery_pct is not None else 'unknown'}%; "
            f"standard is {std['battery_min_pct']}% or more.",
            "Charge before packing.")

    # RD-008 MDM check-in. A silent device may be off, lost, or missing its latest profile.
    # (Skipped when not enrolled: RD-001 already covers it.)
    max_age = timedelta(hours=std["checkin_max_hours"])
    if d.mdm_enrolled and (d.last_checkin is None or as_of - d.last_checkin > max_age):
        seen = d.last_checkin.strftime("%Y-%m-%d %H:%M") if d.last_checkin else "never"
        add("RD-008", WARNING, f"No MDM check-in within {std['checkin_max_hours']} hours",
            f"Last check-in: {seen}.",
            "Power on, connect to Wi-Fi, and force a sync from MDM.")

    # RD-009 Wi-Fi profile and payment segmentation. Card traffic must stay on its own VLAN.
    expected = std["wifi_profile"].get(d.device_type)
    if expected and d.wifi_profile != expected:
        pay = std["payment_network"]
        crosses_payment = (d.device_type == "payment_terminal") or (d.wifi_profile == pay)
        add("RD-009", BLOCKER if crosses_payment else WARNING, "Wrong Wi-Fi profile",
            f"On {d.wifi_profile or 'no network'}; should be on {expected}."
            + (" Payment devices must stay on the segmented payment network." if crosses_payment else ""),
            f"Push the {expected} Wi-Fi profile through MDM.")

    return found


def check_lanes(devices: list[Device], std: dict, lanes: list[str]) -> list[Finding]:
    """RD-010: every lane has a full kit, and each terminal is paired to its own lane's handheld."""
    found: list[Finding] = []
    kit = std["lane_kit"]
    for lane in lanes:
        in_lane = [d for d in devices if d.lane == lane]
        types = {d.device_type for d in in_lane}
        missing = [t for t in kit if t not in types]
        if missing:
            found.append(Finding("RD-010", BLOCKER, lane, "Lane kit incomplete",
                                 f"{lane} is missing: {', '.join(t.replace('_', ' ') for t in missing)}.",
                                 "Assign a staged spare to the lane and run a test transaction."))
        handheld = next((d for d in in_lane if d.device_type == "pos_handheld"), None)
        for t in (d for d in in_lane if d.device_type == "payment_terminal"):
            if handheld and t.paired_to != handheld.asset_tag:
                found.append(Finding("RD-010", BLOCKER, t.asset_tag, "Terminal paired to the wrong lane",
                                     f"Paired to {t.paired_to or 'nothing'}; {lane}'s handheld is "
                                     f"{handheld.asset_tag}. Payments would ring up on the wrong register.",
                                     f"Re-pair {t.asset_tag} to {handheld.asset_tag} and run a test transaction."))
    return found


def check_readiness(devices: list[Device], std: dict, lanes: list[str], as_of: datetime) -> list[Finding]:
    """All readiness rules, most severe first."""
    found = [f for d in devices for f in check_device(d, std, as_of)]
    found += check_lanes(devices, std, lanes)
    return sorted(found, key=lambda f: (f.severity != BLOCKER, f.rule_id, f.asset_tag))


def ready_devices(devices: list[Device], findings: list[Finding]) -> list[str]:
    """Devices with no blockers."""
    blocked = {f.asset_tag for f in findings if f.severity == BLOCKER}
    return [d.asset_tag for d in devices if d.asset_tag not in blocked]


if __name__ == "__main__":
    # Quick look until the real CLI arrives in Phase 7:  python -m popup_pos.readiness
    from pathlib import Path
    from .loader import load_devices, load_json

    root = Path(__file__).resolve().parent.parent
    devices = load_devices(root / "data" / "device_inventory.csv")
    std = load_json(root / "config" / "standards.json")
    event = load_json(root / "data" / "event.json")
    lanes = [f"LANE-{i}" for i in range(1, event["lanes"] + 1)]
    results = check_readiness(devices, std, lanes, datetime(2026, 12, 4, 18, 0))
    for f in results:
        print(f"{f.severity:<8} {f.rule_id}  {f.asset_tag:<7} {f.title}")
    blockers = sum(f.severity == BLOCKER for f in results)
    print(f"\n{len(ready_devices(devices, results))}/{len(devices)} devices ready; "
          f"{blockers} blockers, {len(results) - blockers} warnings.")
