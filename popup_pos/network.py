"""Network rules NW-001 to NW-003: can the venue network handle every device?

Each network (SSID) maps to a VLAN with its own subnet. Inside the subnet:
  - the DHCP pool hands out addresses automatically (handhelds, terminals, tablets)
  - reservations pin fixed addresses to specific devices (printers), outside the pool
"""
from __future__ import annotations

import ipaddress
import math

from .models import BLOCKER, Device, Finding


def plan(event: dict, devices: list[Device], std: dict) -> tuple[list[dict], list[Finding]]:
    """Return a per-network capacity summary and any network findings."""
    found: list[Finding] = []
    summary: list[dict] = []
    reserved_tags = {r["asset_tag"] for r in event["reservations"]}
    headroom = std["dhcp_headroom_pct"] / 100

    # NW-001 DHCP pool capacity.
    # Count devices by where the STANDARD says they belong (a misconfigured device will be moved there),
    # skip devices with a reservation (they don't use the pool), then add headroom for reconnects,
    # spares, and leases that haven't expired yet. Other clients (staff laptops) count too.
    for net in event["networks"]:
        dhcp_devices = sum(1 for d in devices
                           if std["wifi_profile"].get(d.device_type) == net["name"]
                           and d.asset_tag not in reserved_tags)
        needed = math.ceil(dhcp_devices * (1 + headroom)) + net.get("other_clients", 0)
        start = ipaddress.ip_address(net["dhcp_start"])
        end = ipaddress.ip_address(net["dhcp_end"])
        pool_size = int(end) - int(start) + 1
        ok = pool_size >= needed
        summary.append({"network": net["name"], "vlan": net["vlan"], "subnet": net["subnet"],
                        "dhcp_devices": dhcp_devices, "leases_needed": needed,
                        "pool_size": pool_size, "ok": ok})
        if not ok:
            found.append(Finding(
                "NW-001", BLOCKER, net["name"], "DHCP pool too small",
                f"{dhcp_devices} devices + {std['dhcp_headroom_pct']}% headroom + "
                f"{net.get('other_clients', 0)} other clients = {needed} leases; "
                f"pool {start}-{end} has {pool_size}.",
                f"Widen the pool on VLAN {net['vlan']} to at least {needed} addresses, "
                "or shorten the lease time."))

    # NW-002 Reservation placement, and NW-003 duplicates.
    nets = {n["name"]: n for n in event["networks"]}
    seen: dict[tuple[str, str], str] = {}
    for r in event["reservations"]:
        net = nets[r["network"]]
        subnet = ipaddress.ip_network(net["subnet"])
        ip = ipaddress.ip_address(r["ip"])
        start = ipaddress.ip_address(net["dhcp_start"])
        end = ipaddress.ip_address(net["dhcp_end"])

        if ip not in subnet or ip in (subnet.network_address, subnet.broadcast_address):
            found.append(Finding(
                "NW-002", BLOCKER, r["asset_tag"], "Reserved IP outside the usable subnet",
                f"{ip} is not a usable address in {subnet} (VLAN {net['vlan']}). "
                "The device would be unreachable.",
                f"Reserve an address inside {subnet}, outside the pool {start}-{end}."))
        elif start <= ip <= end:
            found.append(Finding(
                "NW-002", BLOCKER, r["asset_tag"], "Reserved IP inside the DHCP pool",
                f"{ip} is inside the dynamic pool {start}-{end}, so DHCP could hand it "
                "to another device and cause an IP conflict.",
                f"Move the reservation outside {start}-{end}."))

        key = (r["network"], r["ip"])
        if key in seen:
            found.append(Finding(
                "NW-003", BLOCKER, r["asset_tag"], "Duplicate IP reservation",
                f"{ip} is already reserved for {seen[key]}. Two devices with one address "
                "drop in and out unpredictably.",
                "Give one of the devices a different reserved address."))
        else:
            seen[key] = r["asset_tag"]

    return summary, sorted(found, key=lambda f: (f.rule_id, f.asset_tag))


if __name__ == "__main__":
    # Quick look until the real CLI arrives in Phase 7:  python -m popup_pos.network
    from pathlib import Path
    from .loader import load_devices, load_json

    root = Path(__file__).resolve().parent.parent
    devices = load_devices(root / "data" / "device_inventory.csv")
    std = load_json(root / "config" / "standards.json")
    event = load_json(root / "data" / "event.json")
    summary, findings = plan(event, devices, std)

    print(f"{'Network':<12} {'VLAN':>4}  {'Subnet':<14} {'Devices':>7} {'Needed':>6} {'Pool':>4}  Status")
    for n in summary:
        print(f"{n['network']:<12} {n['vlan']:>4}  {n['subnet']:<14} {n['dhcp_devices']:>7} "
              f"{n['leases_needed']:>6} {n['pool_size']:>4}  {'OK' if n['ok'] else 'TOO SMALL'}")
    print()
    for f in findings:
        print(f"{f.severity:<8} {f.rule_id}  {f.asset_tag:<10} {f.title}")
    print(f"\n{len(findings)} network blockers.")
