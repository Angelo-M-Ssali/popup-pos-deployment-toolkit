"""Turn findings into things people use: an HTML dashboard, a staging runbook, and a CSV.

The dashboard is built to WCAG 2.2 AA so anyone on the team can use it, including with a
screen reader or keyboard only:
  - lang attribute, one <h1>, a <main> landmark, and a skip link
  - tables with <caption> and <th scope>, so screen readers announce the headers
  - status shown as text ("Blocker", "OK"), never by color alone
  - every text/background color pair at 4.5:1 contrast or better (checked in tests)
  - visible keyboard focus, 24x24 px minimum targets, 16 px text, reflows on small screens
"""
from __future__ import annotations

import csv
from datetime import datetime
from html import escape
from pathlib import Path

from .models import BLOCKER, Device, Finding

# (text color, background color) pairs used on the page. Tests check each is >= 4.5:1.
PALETTE = {
    "body":    ("#1a1a1a", "#ffffff"),
    "muted":   ("#4a4a4a", "#ffffff"),
    "header":  ("#ffffff", "#1f3864"),
    "blocker": ("#8a1c1c", "#fde8e8"),
    "warning": ("#6b4200", "#fff4e0"),
    "ok":      ("#0b5d2a", "#e6f4ea"),
    "th":      ("#1a1a1a", "#f0f0f0"),
    "link":    ("#1a4fa0", "#ffffff"),
}

CSS = f"""
*{{box-sizing:border-box}}
body{{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;font-size:16px;line-height:1.5;
color:{PALETTE['body'][0]};background:{PALETTE['body'][1]}}}
.skip{{position:absolute;left:-999px;top:0;padding:.5rem 1rem;min-height:24px;
color:{PALETTE['header'][0]};background:{PALETTE['header'][1]}}}
.skip:focus{{left:0}}
a{{color:{PALETTE['link'][0]}}}
a:focus-visible{{outline:3px solid #1a4fa0;outline-offset:2px}}
header{{color:{PALETTE['header'][0]};background:{PALETTE['header'][1]};padding:1.25rem 1rem}}
header h1{{margin:0;font-size:1.5rem}}
header p{{margin:.25rem 0 0}}
main{{max-width:1100px;margin:0 auto;padding:1rem}}
nav ul{{display:flex;flex-wrap:wrap;gap:1rem;list-style:none;padding:0}}
nav a{{display:inline-block;min-height:24px;min-width:24px;padding:.25rem 0}}
.muted{{color:{PALETTE['muted'][0]}}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(11rem,1fr));gap:1rem;list-style:none;padding:0;margin:1rem 0}}
.cards li{{border:1px solid #767676;border-radius:6px;padding:.75rem 1rem}}
.cards strong{{display:block;font-size:1.6rem;line-height:1.2}}
.table-wrap{{overflow-x:auto}}
table{{border-collapse:collapse;width:100%;margin:.5rem 0 1.5rem}}
caption{{text-align:left;font-weight:700;padding:.5rem 0}}
th,td{{border:1px solid #767676;padding:.5rem;text-align:left;vertical-align:top}}
th{{color:{PALETTE['th'][0]};background:{PALETTE['th'][1]}}}
.nowrap{{white-space:nowrap}}
.badge{{display:inline-block;padding:.1rem .5rem;border-radius:4px;font-weight:700;white-space:nowrap}}
.Blocker{{color:{PALETTE['blocker'][0]};background:{PALETTE['blocker'][1]}}}
.Warning{{color:{PALETTE['warning'][0]};background:{PALETTE['warning'][1]}}}
.OK{{color:{PALETTE['ok'][0]};background:{PALETTE['ok'][1]}}}
"""


def _when(text: str) -> str:
    """'2026-12-05T09:00' -> 'Dec 5, 2026 9:00 AM'."""
    try:
        dt = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return text or ""
    return dt.strftime("%b %-d, %Y %-I:%M %p")


def _badge(label: str) -> str:
    return f'<span class="badge {escape(label)}">{escape(label)}</span>'


def _findings_table(caption: str, rows: list[Finding], id_: str) -> str:
    if not rows:
        return f'<p id="{id_}">{_badge("OK")} {escape(caption)}: none.</p>'
    body = "".join(
        f'<tr><td>{_badge(f.severity)}</td><td class="nowrap">{escape(f.rule_id)}</td>'
        f'<th scope="row" class="nowrap">{escape(f.asset_tag)}</th>'
        f"<td><strong>{escape(f.title)}.</strong> {escape(f.detail)}</td><td>{escape(f.fix)}</td></tr>"
        for f in rows)
    return (f'<div class="table-wrap"><table id="{id_}"><caption>{escape(caption)}</caption><thead><tr>'
            '<th scope="col">Severity</th><th scope="col">Rule</th><th scope="col">Device or network</th>'
            '<th scope="col">Issue</th><th scope="col">Fix</th></tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


def build_html(event: dict, devices: list[Device], readiness: list[Finding], ready: list[str],
               net_summary: list[dict], net_findings: list[Finding],
               recovery: list[Finding] | None = None) -> str:
    pre_event = readiness + net_findings
    blockers = sum(f.severity == BLOCKER for f in pre_event)
    warnings = len(pre_event) - blockers
    pct = round(100 * len(ready) / len(devices)) if devices else 0
    go = blockers == 0

    net_rows = "".join(
        f'<tr><th scope="row">{escape(n["network"])}</th><td>{n["vlan"]}</td><td>{escape(n["subnet"])}</td>'
        f'<td>{n["dhcp_devices"]}</td><td>{n["leases_needed"]}</td><td>{n["pool_size"]}</td>'
        f'<td>{_badge("OK") if n["ok"] else _badge("Blocker")}</td></tr>' for n in net_summary)

    recovery_html = ""
    if recovery is not None:
        clean = len(devices) - len({f.asset_tag for f in recovery})
        recovery_html = (
            '<section aria-labelledby="h-recovery"><h2 id="h-recovery">Recovery (after teardown)</h2>'
            f'<p>{clean} of {len(devices)} devices recovered clean; {len(recovery)} items need action.</p>'
            + _findings_table("Recovery items, most severe first", recovery, "recovery-issues")
            + "</section>")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Deployment readiness: {escape(event['event'])}</title>
<style>{CSS}</style>
</head>
<body>
<a class="skip" href="#content">Skip to main content</a>
<header>
<h1>Deployment readiness: {escape(event['event'])}</h1>
<p>{escape(event.get('venue', ''))} · {escape(_when(event.get('start', '')))} to {escape(_when(event.get('end', '')))} · {event.get('lanes', 0)} checkout lanes</p>
</header>
<main id="content">
<nav aria-label="Sections"><ul>
<li><a href="#h-readiness">Device readiness</a></li>
<li><a href="#h-network">Network plan</a></li>
{'<li><a href="#h-recovery">Recovery</a></li>' if recovery is not None else ''}
</ul></nav>
<h2>Summary</h2>
<p>Sign-off: {_badge("OK") + " Ready to open" if go else _badge("Blocker") + f" Not ready: {blockers} blockers to clear"}</p>
<ul class="cards">
<li><strong>{len(ready)} of {len(devices)}</strong>devices ready ({pct}%)</li>
<li><strong>{blockers}</strong>blockers</li>
<li><strong>{warnings}</strong>warnings</li>
<li><strong>{sum(n['ok'] for n in net_summary)} of {len(net_summary)}</strong>networks OK</li>
</ul>
<section aria-labelledby="h-readiness"><h2 id="h-readiness">Device readiness</h2>
{_findings_table("Device and lane issues, most severe first", readiness, "device-issues")}
</section>
<section aria-labelledby="h-network"><h2 id="h-network">Network plan</h2>
<div class="table-wrap"><table id="network-plan"><caption>DHCP capacity by network</caption><thead><tr>
<th scope="col">Network (SSID)</th><th scope="col">VLAN</th><th scope="col">Subnet</th><th scope="col">DHCP devices</th>
<th scope="col">Leases needed</th><th scope="col">Pool size</th><th scope="col">Status</th></tr></thead>
<tbody>{net_rows}</tbody></table></div>
{_findings_table("Network issues", net_findings, "network-issues")}
</section>
{recovery_html}
<p class="muted">Generated by popup-pos-deployment-toolkit. All data is synthetic.</p>
</main>
</body>
</html>
"""


STAGING_STEPS = [
    "Check in every device against the inventory; confirm asset tag and serial.",
    "Charge all handhelds, terminals, scanners, and tablets to 80% or more.",
    "Confirm MDM enrollment and push the event profile: Wi-Fi, required apps, restrictions.",
    "Update OS, POS app, and firmware to the approved versions.",
    "Confirm payment terminals have keys loaded and pass the tamper check; quarantine any that don't.",
    "Build each lane kit (handheld + terminal + printer), pair the terminal to that lane's handheld, "
    "and run a test transaction.",
    "Confirm DHCP capacity and printer reservations on each VLAN.",
    "Re-run the readiness check until there are zero blockers, then sign off.",
]

RECOVERY_STEPS = [
    "Close out every lane and sign out of the POS app.",
    "Scan every device back in by asset tag and record its condition.",
    "Run the tamper check on every payment terminal.",
    "Remote-wipe every handheld and tablet from MDM and confirm completion.",
    "Pack into shipping cases; open vendor RMAs for anything damaged.",
    "Run the recovery check and resolve every item before closing the event.",
]


def build_runbook(event: dict, pre_event: list[Finding]) -> str:
    lines = [f"# Staging runbook: {event['event']}", "",
             f"{event.get('venue', '')} · {_when(event.get('start', ''))} to {_when(event.get('end', ''))}", "",
             "## Staging procedure", ""]
    lines += [f"{i}. {s}" for i, s in enumerate(STAGING_STEPS, 1)]
    lines += ["", "## Open items", ""]
    if pre_event:
        lines += [f"- [ ] **{f.severity}** {f.rule_id} `{f.asset_tag}`: {f.title}. Fix: {f.fix}" for f in pre_event]
    else:
        lines.append("- None. Ready for sign-off.")
    lines += ["", "## Teardown and recovery", ""]
    lines += [f"{i}. {s}" for i, s in enumerate(RECOVERY_STEPS, 1)]
    return "\n".join(lines) + "\n"


def write_csv(path: Path, findings_by_stage: dict[str, list[Finding]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["stage", "severity", "rule_id", "asset_tag", "title", "detail", "fix"])
        for stage, findings in findings_by_stage.items():
            for f in findings:
                w.writerow([stage, f.severity, f.rule_id, f.asset_tag, f.title, f.detail, f.fix])


def write_all(out_dir: Path, event: dict, devices: list[Device], readiness: list[Finding], ready: list[str],
              net_summary: list[dict], net_findings: list[Finding],
              recovery: list[Finding] | None = None) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    html = out_dir / "dashboard.html"
    html.write_text(build_html(event, devices, readiness, ready, net_summary, net_findings, recovery),
                    encoding="utf-8")
    runbook = out_dir / "runbook.md"
    runbook.write_text(build_runbook(event, readiness + net_findings), encoding="utf-8")
    findings_csv = out_dir / "findings.csv"
    stages = {"readiness": readiness, "network": net_findings}
    if recovery is not None:
        stages["recovery"] = recovery
    write_csv(findings_csv, stages)
    return [html, runbook, findings_csv]


if __name__ == "__main__":
    # Quick look until the real CLI arrives in Phase 7:  python -m popup_pos.report
    from .loader import load_devices, load_json, load_returns
    from .network import plan
    from .readiness import check_readiness, ready_devices
    from .recovery import check_recovery

    root = Path(__file__).resolve().parent.parent
    devices = load_devices(root / "data" / "device_inventory.csv")
    std = load_json(root / "config" / "standards.json")
    event = load_json(root / "data" / "event.json")
    lanes = [f"LANE-{i}" for i in range(1, event["lanes"] + 1)]
    readiness = check_readiness(devices, std, lanes, datetime(2026, 12, 4, 18, 0))
    net_summary, net_findings = plan(event, devices, std)
    recovery = check_recovery(devices, load_returns(root / "data" / "post_event_returns.csv"))
    for p in write_all(root / "reports", event, devices, readiness, ready_devices(devices, readiness),
                       net_summary, net_findings, recovery):
        print(f"Wrote {p.relative_to(root)}")
