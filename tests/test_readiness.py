"""Phase 2 tests: each readiness rule, plus the full run against the planted problems."""
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from popup_pos.loader import load_devices, load_json
from popup_pos.models import BLOCKER, WARNING
from popup_pos.readiness import check_device, check_lanes, check_readiness, ready_devices, version_below

ROOT = Path(__file__).resolve().parent.parent
STD = load_json(ROOT / "config" / "standards.json")
EXPECTED = load_json(ROOT / "data" / "expected.json")
AS_OF = datetime(2026, 12, 4, 18, 0)
LANES = [f"LANE-{i}" for i in range(1, 9)]


@pytest.fixture
def devices():
    return load_devices(ROOT / "data" / "device_inventory.csv")


@pytest.fixture
def by_tag(devices):
    return {d.asset_tag: d for d in devices}


# --- the whole run: finds exactly the planted problems, nothing more ---

def test_finds_exactly_the_planted_problems(devices):
    found = {(f.rule_id, f.asset_tag) for f in check_readiness(devices, STD, LANES, AS_OF)}
    planted = {(p["rule"], p["asset_tag"]) for p in EXPECTED["readiness"]}
    assert found == planted


def test_blockers_sort_first(devices):
    results = check_readiness(devices, STD, LANES, AS_OF)
    severities = [f.severity for f in results]
    assert severities == sorted(severities, key=lambda s: s != BLOCKER)


def test_ready_count(devices):
    results = check_readiness(devices, STD, LANES, AS_OF)
    assert len(ready_devices(devices, results)) == 22


# --- version comparison: the classic trap ---

@pytest.mark.parametrize("have, need, below", [
    ("4.2.1", "4.2.0", False),
    ("4.2.0", "4.2.0", False),   # equal is fine
    ("4.1.3", "4.2.0", True),
    ("4.10.0", "4.9.0", False),  # as text this would wrongly look older
    ("13", "13", False),
    ("", "4.2.0", True),         # missing counts as below
])
def test_version_below(have, need, below):
    assert version_below(have, need) is below


# --- individual rules ---

def test_healthy_device_has_no_findings(by_tag):
    assert check_device(by_tag["HH-01"], STD, AS_OF) == []
    assert check_device(by_tag["PT-04"], STD, AS_OF) == []


def test_firmware_severity_depends_on_device(by_tag):
    assert check_device(by_tag["PT-02"], STD, AS_OF)[0].severity == BLOCKER   # terminal
    assert check_device(by_tag["PR-03"], STD, AS_OF)[0].severity == WARNING   # printer


def test_tamper_not_done_is_still_a_blocker(by_tag):
    f = check_device(by_tag["PT-08"], STD, AS_OF)
    assert [(x.rule_id, x.severity, x.title) for x in f] == [("RD-006", BLOCKER, "Tamper check not done")]


def test_checkin_exactly_at_the_limit_is_ok(by_tag):
    d = replace(by_tag["SC-01"], last_checkin=datetime(2026, 12, 3, 18, 0))   # exactly 24 hours
    assert check_device(d, STD, AS_OF) == []


def test_unenrolled_device_is_not_double_flagged_for_checkin(by_tag):
    d = replace(by_tag["SC-03"], last_checkin=None)
    assert [f.rule_id for f in check_device(d, STD, AS_OF)] == ["RD-001"]


def test_wifi_severity(by_tag):
    assert check_device(by_tag["PT-03"], STD, AS_OF)[0].severity == BLOCKER   # terminal off PAY
    assert check_device(by_tag["HH-07"], STD, AS_OF)[0].severity == WARNING   # handheld on STAFF
    sneaky = replace(by_tag["HH-01"], wifi_profile="POPUP-PAY")               # non-payment device on PAY
    assert check_device(sneaky, STD, AS_OF)[0].severity == BLOCKER


def test_lane_checks(devices):
    findings = {(f.asset_tag, f.title) for f in check_lanes(devices, STD, LANES)}
    assert findings == {("LANE-6", "Lane kit incomplete"), ("PT-01", "Terminal paired to the wrong lane")}
