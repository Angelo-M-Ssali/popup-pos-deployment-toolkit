"""Build the sample data for a fictional 3-day, 8-lane holiday pop-up.

Every device starts out healthy. Then we plant known problems on purpose,
one per line below, so the tests can prove the tool catches each of them.
The full list of planted problems is written to data/expected.json.

Run:  python scripts/make_sample_data.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
AS_OF_CHECKIN = "2026-12-04T15:30"  # a healthy, recent MDM check-in

FIELDS = ["asset_tag", "serial", "mac", "device_type", "model", "os_version", "app_version",
          "firmware", "mdm_enrolled", "last_checkin", "battery_pct", "wifi_profile",
          "keys_loaded", "tamper_check", "lane", "paired_to"]

# device type -> (tag prefix, how many, model, healthy values)
FLEET = {
    "pos_handheld":     ("HH", 8, "HX-500", {"os_version": "13", "app_version": "4.2.1", "wifi_profile": "POPUP-POS"}),
    "payment_terminal": ("PT", 8, "PX-300", {"firmware": "2.3.1", "wifi_profile": "POPUP-PAY",
                                              "keys_loaded": "yes", "tamper_check": "pass"}),
    "receipt_printer":  ("PR", 8, "RP-80",  {"firmware": "1.8.2", "wifi_profile": "POPUP-POS"}),
    "scanner":          ("SC", 4, "SX-20",  {"firmware": "3.1.0", "wifi_profile": "POPUP-POS"}),
    "manager_tablet":   ("TB", 4, "TB-10",  {"os_version": "14", "app_version": "4.2.1", "wifi_profile": "POPUP-STAFF"}),
}


def healthy_fleet() -> dict[str, dict]:
    devices = {}
    n = 0
    for dtype, (prefix, count, model, values) in FLEET.items():
        for i in range(1, count + 1):
            n += 1
            tag = f"{prefix}-{i:02d}"
            d = {f: "" for f in FIELDS}
            d.update(values)
            d.update({
                "asset_tag": tag,
                "serial": f"{model.replace('-', '')}{24000 + n:05d}",
                "mac": f"02:1A:4C:{n // 256:02X}:{n % 256:02X}:{(n * 7) % 256:02X}",
                "device_type": dtype,
                "model": model,
                "mdm_enrolled": "yes",
                "last_checkin": AS_OF_CHECKIN,
                "battery_pct": "95",
            })
            if prefix in ("HH", "PT", "PR"):          # lane kit gear: one of each per lane
                d["lane"] = f"LANE-{i}"
            if prefix == "PT":                          # each terminal pairs to its lane's handheld
                d["paired_to"] = f"HH-{i:02d}"
            devices[tag] = d
    return devices


# (asset tag, field, bad value, rule it should trigger, why)
PLANTED = [
    ("SC-03", "mdm_enrolled", "no",               "RD-001", "scanner never enrolled in MDM"),
    ("HH-06", "os_version",   "12",               "RD-002", "handheld OS below 13"),
    ("TB-02", "os_version",   "13",               "RD-002", "tablet OS below 14"),
    ("HH-04", "app_version",  "4.1.3",            "RD-003", "POS app below 4.2.0"),
    ("PT-02", "firmware",     "2.2.9",            "RD-004", "terminal firmware below 2.3.0 (blocker)"),
    ("PR-03", "firmware",     "1.7.2",            "RD-004", "printer firmware below 1.8.0 (warning)"),
    ("PT-05", "keys_loaded",  "no",               "RD-005", "no encryption keys: can't take cards"),
    ("PT-07", "tamper_check", "fail",             "RD-006", "failed tamper check"),
    ("PT-08", "tamper_check", "",                 "RD-006", "tamper check never done"),
    ("HH-02", "battery_pct",  "64",               "RD-007", "battery below 80%"),
    ("SC-02", "last_checkin", "2026-12-01T10:00", "RD-008", "no MDM check-in for 3 days"),
    ("PT-03", "wifi_profile", "POPUP-POS",        "RD-009", "payment terminal off the payment network (blocker)"),
    ("HH-07", "wifi_profile", "POPUP-STAFF",      "RD-009", "handheld on the wrong network (warning)"),
    ("PT-01", "paired_to",    "HH-02",            "RD-010", "terminal paired to another lane's handheld"),
    ("PR-06", "lane",         "",                 "RD-010", "LANE-6 has no printer"),
]

# Some problems belong to a lane, not one device. The tool reports them by lane name.
REPORTED_AS = {"PR-06": "LANE-6"}

# Network problems live in data/event.json. Listed here so expected.json is complete.
NETWORK_PLANTED = [
    ("POPUP-PAY", "NW-001", "8 terminals + 50% headroom = 12 leases, pool has only 10"),
    ("PR-05",     "NW-002", "reserved IP 10.21.0.25 is outside the 10.20.0.0/24 subnet"),
    ("PR-07",     "NW-002", "reserved IP 10.20.0.120 is inside the dynamic DHCP pool"),
    ("PR-08",     "NW-003", "reserved IP 10.20.0.26 is already reserved for PR-06"),
]

RETURN_FIELDS = ["asset_tag", "returned", "condition", "wiped", "tamper_check"]

# (asset tag, changes to its return row, rule, why). None = missing from the file entirely.
RETURNS_PLANTED = [
    ("SC-04", {"returned": "no"},                       "RC-001", "scanner not returned"),
    ("HH-08", None,                                      "RC-001", "handheld missing from the returns log"),
    ("PR-02", {"condition": "damaged"},                 "RC-002", "printer damaged: needs a vendor RMA"),
    ("HH-05", {"wiped": "no"},                          "RC-003", "handheld not wiped"),
    ("PT-06", {"tamper_check": "fail"},                 "RC-004", "terminal fails tamper check on return"),
]


def main() -> None:
    devices = healthy_fleet()
    for tag, field, value, _, _ in PLANTED:
        devices[tag][field] = value

    with open(DATA / "device_inventory.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(devices.values())

    planted_returns = {tag: change for tag, change, _, _ in RETURNS_PLANTED}
    with open(DATA / "post_event_returns.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=RETURN_FIELDS)
        w.writeheader()
        for tag, d in devices.items():
            if tag in planted_returns and planted_returns[tag] is None:
                continue                                   # never logged
            row = {"asset_tag": tag, "returned": "yes", "condition": "ok",
                   "wiped": "yes" if d["device_type"] in ("pos_handheld", "manager_tablet") else "",
                   "tamper_check": "pass" if d["device_type"] == "payment_terminal" else ""}
            row.update(planted_returns.get(tag) or {})
            w.writerow(row)

    expected = {
        "readiness": [{"rule": r, "asset_tag": REPORTED_AS.get(t, t), "why": why} for t, _, _, r, why in PLANTED],
        "network":   [{"rule": r, "asset_tag": t, "why": why} for t, r, why in NETWORK_PLANTED],
        "recovery":  [{"rule": r, "asset_tag": t, "why": why} for t, _, r, why in RETURNS_PLANTED],
    }
    (DATA / "expected.json").write_text(json.dumps(expected, indent=2) + "\n")
    total = sum(len(v) for v in expected.values())
    print(f"Wrote {len(devices)} devices and {total} planted problems to {DATA}")


if __name__ == "__main__":
    main()
