"""Phase 1 tests: the sample data and standards load and look the way we planned."""
from collections import Counter
from datetime import datetime
from pathlib import Path

from popup_pos.loader import load_devices, load_json, load_returns

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CONFIG = ROOT / "config"


def test_inventory_has_the_planned_fleet():
    devices = load_devices(DATA / "device_inventory.csv")
    assert len(devices) == 32
    counts = Counter(d.device_type for d in devices)
    assert counts == {"pos_handheld": 8, "payment_terminal": 8, "receipt_printer": 8,
                      "scanner": 4, "manager_tablet": 4}


def test_text_is_converted_to_real_types():
    devices = {d.asset_tag: d for d in load_devices(DATA / "device_inventory.csv")}
    assert devices["HH-01"].mdm_enrolled is True
    assert devices["SC-03"].mdm_enrolled is False          # planted: never enrolled
    assert devices["HH-02"].battery_pct == 64               # planted: low battery
    assert devices["PT-05"].keys_loaded is False            # planted: no keys
    assert devices["HH-01"].keys_loaded is None             # not a terminal: not applicable
    assert devices["SC-02"].last_checkin == datetime(2026, 12, 1, 10, 0)


def test_every_lane_starts_with_a_handheld_and_terminal():
    devices = load_devices(DATA / "device_inventory.csv")
    lanes = {d.lane for d in devices if d.device_type == "payment_terminal"}
    assert lanes == {f"LANE-{i}" for i in range(1, 9)}


def test_event_has_three_networks():
    event = load_json(DATA / "event.json")
    assert [n["name"] for n in event["networks"]] == ["POPUP-POS", "POPUP-PAY", "POPUP-STAFF"]
    assert len(event["reservations"]) == 8


def test_standard_covers_every_device_type():
    std = load_json(CONFIG / "standards.json")
    types = {"pos_handheld", "payment_terminal", "receipt_printer", "scanner", "manager_tablet"}
    assert set(std["wifi_profile"]) == types
    assert std["lane_kit"] == ["pos_handheld", "payment_terminal", "receipt_printer"]


def test_returns_log_is_missing_exactly_one_device():
    returns = load_returns(DATA / "post_event_returns.csv")
    assert len(returns) == 31
    assert "HH-08" not in returns


def test_expected_lists_all_planted_problems():
    expected = load_json(DATA / "expected.json")
    assert {k: len(v) for k, v in expected.items()} == {"readiness": 15, "network": 4, "recovery": 5}
