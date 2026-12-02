"""Phase 4 tests: post-event equipment recovery."""
from pathlib import Path

import pytest

from popup_pos.loader import load_devices, load_json, load_returns
from popup_pos.models import BLOCKER, WARNING
from popup_pos.recovery import check_recovery

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = load_json(ROOT / "data" / "expected.json")


@pytest.fixture
def devices():
    return load_devices(ROOT / "data" / "device_inventory.csv")


@pytest.fixture
def returns():
    return load_returns(ROOT / "data" / "post_event_returns.csv")


def only(devices, tag):
    return [d for d in devices if d.asset_tag == tag]


def test_finds_exactly_the_planted_problems(devices, returns):
    found = {(f.rule_id, f.asset_tag) for f in check_recovery(devices, returns)}
    assert found == {(p["rule"], p["asset_tag"]) for p in EXPECTED["recovery"]}


def test_clean_return_has_no_findings(devices, returns):
    assert check_recovery(only(devices, "HH-01"), returns) == []


def test_missing_from_log_counts_as_not_returned(devices, returns):
    f = check_recovery(only(devices, "HH-08"), returns)
    assert [(x.rule_id, x.detail.split(".")[0]) for x in f] == [("RC-001", "Not in the returns log at all")]


def test_not_returned_device_is_not_also_flagged_for_wipe(devices, returns):
    returns["HH-01"]["returned"] = "no"
    assert [f.rule_id for f in check_recovery(only(devices, "HH-01"), returns)] == ["RC-001"]


def test_printers_dont_need_a_wipe(devices, returns):
    assert returns["PR-01"]["wiped"] == ""
    assert check_recovery(only(devices, "PR-01"), returns) == []


def test_uninspected_terminal_fails_closed(devices, returns):
    returns["PT-01"]["tamper_check"] = ""
    f = check_recovery(only(devices, "PT-01"), returns)
    assert [(x.rule_id, x.title) for x in f] == [("RC-004", "Return tamper check not done")]


def test_severities(devices, returns):
    sev = {f.rule_id: f.severity for f in check_recovery(devices, returns)}
    assert sev == {"RC-001": BLOCKER, "RC-002": WARNING, "RC-003": BLOCKER, "RC-004": BLOCKER}
