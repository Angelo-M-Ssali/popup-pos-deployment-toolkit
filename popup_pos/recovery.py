"""Recovery rules RC-001 to RC-004: did everything come back safe and accounted for?

Runs after teardown against the returns log, which techs fill in as they scan each
device back in. Every device on the inventory must have a clean return.
"""
from __future__ import annotations

from .models import BLOCKER, WARNING, Device, Finding

NEEDS_WIPE = {"pos_handheld", "manager_tablet"}   # devices that hold app data and sign-ins


def check_recovery(devices: list[Device], returns: dict[str, dict]) -> list[Finding]:
    found: list[Finding] = []

    for d in devices:
        r = returns.get(d.asset_tag)

        # RC-001 Not returned. Covers both "logged as not returned" and "never logged at all".
        # A missing device is lost equipment and, for terminals and handhelds, a security risk.
        if r is None or r.get("returned", "").strip().lower() != "yes":
            detail = ("Not in the returns log at all." if r is None
                      else "Logged as not returned.")
            found.append(Finding("RC-001", BLOCKER, d.asset_tag, "Device not returned",
                                 f"{detail} {d.device_type.replace('_', ' ').title()} {d.model}.",
                                 "Search the venue and shipping cases. If not found, report it lost and "
                                 "lock or wipe it remotely through MDM."))
            continue   # nothing else to check on a device we don't have

        # RC-002 Damaged. Goes back to the vendor for repair or replacement (an RMA).
        if r.get("condition", "").strip().lower() != "ok":
            found.append(Finding("RC-002", WARNING, d.asset_tag, "Returned damaged",
                                 f"Condition: {r.get('condition') or 'not recorded'}.",
                                 "Open a vendor RMA, tag the device, and pull it from the spares pool."))

        # RC-003 Not wiped. Handhelds and tablets hold app data and sign-ins; they must be
        # wiped before storage or the next event.
        if d.device_type in NEEDS_WIPE and r.get("wiped", "").strip().lower() != "yes":
            found.append(Finding("RC-003", BLOCKER, d.asset_tag, "Not wiped",
                                 "Event data and sign-ins may still be on the device.",
                                 "Run a remote wipe from MDM and confirm it completes before storage."))

        # RC-004 Tamper check on return. Fails closed: a terminal that wasn't inspected
        # on return is treated the same as one that failed.
        if d.device_type == "payment_terminal" and r.get("tamper_check", "").strip().lower() != "pass":
            state = "failed" if r.get("tamper_check", "").strip().lower() == "fail" else "not done"
            found.append(Finding("RC-004", BLOCKER, d.asset_tag, f"Return tamper check {state}",
                                 "The terminal may have been tampered with during the event.",
                                 "Quarantine it, report a security incident, and send it to the vendor."))

    return sorted(found, key=lambda f: (f.severity != BLOCKER, f.rule_id, f.asset_tag))


if __name__ == "__main__":
    # Quick look until the real CLI arrives in Phase 7:  python -m popup_pos.recovery
    from pathlib import Path
    from .loader import load_devices, load_returns

    root = Path(__file__).resolve().parent.parent
    devices = load_devices(root / "data" / "device_inventory.csv")
    returns = load_returns(root / "data" / "post_event_returns.csv")
    findings = check_recovery(devices, returns)
    for f in findings:
        print(f"{f.severity:<8} {f.rule_id}  {f.asset_tag:<7} {f.title}")
    print(f"\n{len(devices) - len({f.asset_tag for f in findings})}/{len(devices)} devices recovered clean; "
          f"{len(findings)} items need action.")
