"""Phase 3 tests: DHCP capacity math and IP reservation checks."""
import copy
from pathlib import Path

import pytest

from popup_pos.loader import load_devices, load_json
from popup_pos.network import plan

ROOT = Path(__file__).resolve().parent.parent
STD = load_json(ROOT / "config" / "standards.json")
EVENT = load_json(ROOT / "data" / "event.json")
EXPECTED = load_json(ROOT / "data" / "expected.json")


@pytest.fixture
def devices():
    return load_devices(ROOT / "data" / "device_inventory.csv")


def test_finds_exactly_the_planted_problems(devices):
    _, findings = plan(EVENT, devices, STD)
    assert {(f.rule_id, f.asset_tag) for f in findings} == \
           {(p["rule"], p["asset_tag"]) for p in EXPECTED["network"]}


def test_capacity_math(devices):
    summary, _ = plan(EVENT, devices, STD)
    rows = {n["network"]: n for n in summary}
    # POS: 8 handhelds + 4 scanners (printers are reserved) = 12 -> 12 * 1.5 = 18, pool of 50
    assert (rows["POPUP-POS"]["dhcp_devices"], rows["POPUP-POS"]["leases_needed"],
            rows["POPUP-POS"]["pool_size"], rows["POPUP-POS"]["ok"]) == (12, 18, 50, True)
    # PAY: 8 terminals -> 12 leases, but the pool only has 10
    assert (rows["POPUP-PAY"]["leases_needed"], rows["POPUP-PAY"]["pool_size"],
            rows["POPUP-PAY"]["ok"]) == (12, 10, False)
    # STAFF: 4 tablets -> 6, plus 12 staff laptops = 18, pool of 20
    assert (rows["POPUP-STAFF"]["leases_needed"], rows["POPUP-STAFF"]["ok"]) == (18, True)


def test_misconfigured_device_still_counts_where_it_belongs(devices):
    # PT-03 is wrongly on POPUP-POS, but it will be moved to PAY, so PAY must have room for it.
    summary, _ = plan(EVENT, devices, STD)
    assert next(n for n in summary if n["network"] == "POPUP-PAY")["dhcp_devices"] == 8


def test_widening_the_pool_clears_the_blocker(devices):
    event = copy.deepcopy(EVENT)
    event["networks"][1]["dhcp_end"] = "10.30.0.111"   # 12 addresses
    _, findings = plan(event, devices, STD)
    assert "NW-001" not in {f.rule_id for f in findings}


@pytest.mark.parametrize("ip, rule", [
    ("10.20.0.100", "NW-002"),   # first address of the pool: inside
    ("10.20.0.149", "NW-002"),   # last address of the pool: inside
    ("10.20.0.99", None),        # just below the pool: fine
    ("10.20.0.0", "NW-002"),     # network address: not usable
    ("10.20.0.255", "NW-002"),   # broadcast address: not usable
])
def test_reservation_edges(devices, ip, rule):
    event = copy.deepcopy(EVENT)
    event["reservations"] = [{"asset_tag": "PR-01", "network": "POPUP-POS", "ip": ip}]
    event["networks"][1]["dhcp_end"] = "10.30.0.111"  # silence the PAY capacity blocker
    _, findings = plan(event, devices, STD)
    assert [f.rule_id for f in findings] == ([rule] if rule else [])
