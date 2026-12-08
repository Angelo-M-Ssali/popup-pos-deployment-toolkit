"""Phase 5 tests: the dashboard, runbook, and CSV, including WCAG 2.2 AA checks."""
import csv
import re
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import pytest

from popup_pos.loader import load_devices, load_json, load_returns
from popup_pos.network import plan
from popup_pos.readiness import check_readiness, ready_devices
from popup_pos.recovery import check_recovery
from popup_pos.report import PALETTE, build_html, build_runbook, write_all

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def run():
    devices = load_devices(ROOT / "data" / "device_inventory.csv")
    std = load_json(ROOT / "config" / "standards.json")
    event = load_json(ROOT / "data" / "event.json")
    readiness = check_readiness(devices, std, [f"LANE-{i}" for i in range(1, 9)], datetime(2026, 12, 4, 18, 0))
    net_summary, net_findings = plan(event, devices, std)
    recovery = check_recovery(devices, load_returns(ROOT / "data" / "post_event_returns.csv"))
    return dict(event=event, devices=devices, readiness=readiness, ready=ready_devices(devices, readiness),
                net_summary=net_summary, net_findings=net_findings, recovery=recovery)


@pytest.fixture(scope="module")
def html(run):
    return build_html(**run)


# --- contrast: WCAG relative luminance formula ---

def luminance(hex_color):
    def channel(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(fg, bg):
    hi, lo = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_contrast_helper_is_correct():
    assert round(contrast("#000000", "#ffffff"), 1) == 21.0
    assert round(contrast("#777777", "#ffffff"), 2) == 4.48   # famous "just fails" gray


@pytest.mark.parametrize("name", PALETTE)
def test_every_color_pair_meets_aa(name):
    assert contrast(*PALETTE[name]) >= 4.5


# --- structure ---

class Structure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.th_without_scope = [], 0

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == "th" and "scope" not in dict(attrs):
            self.th_without_scope += 1


def test_page_structure(html):
    s = Structure()
    s.feed(html)
    assert '<html lang="en">' in html
    assert s.tags.count("h1") == 1
    assert s.tags.count("main") == 1
    assert 'href="#content">Skip to main content' in html
    assert s.tags.count("table") == s.tags.count("caption")   # every table has a caption
    assert s.th_without_scope == 0                             # every header cell has a scope


def test_status_is_never_color_alone(html):
    for label in re.findall(r'<span class="badge (\w+)">(\w+)</span>', html):
        assert label[0] == label[1]          # the class (color) always matches visible text


def test_summary_numbers(html):
    assert "22 of 32</strong>devices ready (69%)" in html
    assert "<strong>15</strong>blockers" in html          # 11 device/lane + 4 network
    assert "<strong>4</strong>warnings" in html
    assert "2 of 3</strong>networks OK" in html
    assert "Not ready: 15 blockers to clear" in html
    assert "27 of 32 devices recovered clean; 5 items need action." in html


def test_text_is_escaped(run):
    event = dict(run["event"], event="<script>alert(1)</script>")
    page = build_html(**dict(run, event=event))
    assert "<script>" not in page and "&lt;script&gt;" in page


def test_ready_to_open_when_no_blockers(run):
    page = build_html(**dict(run, readiness=[], ready=[d.asset_tag for d in run["devices"]], net_findings=[]))
    assert "Ready to open" in page


def test_runbook(run):
    text = build_runbook(run["event"], run["readiness"] + run["net_findings"])
    assert text.count("- [ ] **Blocker**") == 15
    assert "## Staging procedure" in text and "## Teardown and recovery" in text
    assert "`PT-05`: Encryption keys not loaded" in text


def test_write_all(run, tmp_path):
    paths = write_all(tmp_path, **run)
    assert [p.name for p in paths] == ["dashboard.html", "runbook.md", "findings.csv"]
    with open(tmp_path / "findings.csv", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 24
    assert {r["stage"] for r in rows} == {"readiness", "network", "recovery"}
