"""Monthly on-demand cost estimate from the dated rates in data/pricing.json."""

from __future__ import annotations

from .model import PRICING, Design

HOURS = 730  # the month length AWS uses in its own calculators

NOT_INCLUDED = [
    "Taxes, free tier credits, Savings Plans and reserved pricing",
    "Traffic between availability zones",
    "Flow log storage, snapshots beyond the free backup allowance and KMS requests",
    "Load balancer capacity driven by connections or rules instead of data volume",
    "Unlimited-mode CPU credits on burstable instances",
]


def tiered(quantity: float, tiers: list) -> float:
    """Price a quantity across volume tiers given as [upper bound or None, rate]."""
    total, floor = 0.0, 0.0
    for limit, rate in tiers:
        top = quantity if limit is None else min(quantity, limit)
        if top <= floor:
            break
        total += (top - floor) * rate
        floor = top
    return total


def estimate(design: Design) -> dict:
    prices = PRICING["regions"][design.region]
    rates = prices["rates"]
    items: list[dict] = []

    def add(node, category, label, quantity, unit, rate, monthly=None):
        items.append({
            "node": node.id if node else None, "name": node.name if node else "All resources",
            "category": category, "label": label, "quantity": quantity, "unit": unit,
            "rate": rate, "monthly": quantity * rate if monthly is None else monthly,
        })

    egress = 0.0
    nat_gb: dict[str, float] = {}

    for ec2 in design.of("ec2"):
        kind, count = ec2["instance_type"], ec2["count"]
        add(ec2, "Compute", f"{count} × {kind}", count * ec2["hours"], "instance-hours",
            prices["ec2"][kind]["hourly"])
        add(ec2, "Storage", "gp3 root volume", count * ec2["volume_gb"], "GB-months",
            rates["ebs_gp3_gb_month"])
        subnet = design.subnets_of(ec2)[0]
        if ec2["public_ip"]:
            add(ec2, "Networking", "Public IPv4", count * ec2["hours"], "address-hours",
                rates["public_ipv4_hour"])
        if design.has_public_address(ec2):
            egress += ec2["egress_gb"]
        elif nat := design.nat_for(subnet):
            egress += ec2["egress_gb"]
            nat_gb[nat.id] = nat_gb.get(nat.id, 0) + ec2["egress_gb"]
        # With no route out, the traffic cannot happen; the network check reports it.

    for nat in design.of("nat"):
        add(nat, "Networking", "NAT gateway", HOURS, "hours", rates["nat_hour"])
        add(nat, "Networking", "Public IPv4", HOURS, "address-hours", rates["public_ipv4_hour"])
        if nat_gb.get(nat.id):
            add(nat, "Networking", "NAT data processing", nat_gb[nat.id], "GB", rates["nat_gb"])

    for alb in design.of("alb"):
        add(alb, "Networking", "Load balancer", HOURS, "hours", rates["alb_hour"])
        # One LCU covers 1 GB per hour for instance targets, so LCU-hours equal GB.
        add(alb, "Networking", "Capacity units (by data)", alb["processed_gb"], "LCU-hours",
            rates["alb_lcu_hour"])
        if not alb["internal"]:
            zones = len(design.subnets_of(alb))
            if zones:
                add(alb, "Networking", "Public IPv4 (one per zone)", zones * HOURS, "address-hours",
                    rates["public_ipv4_hour"])
            egress += alb["egress_gb"]

    for rds in design.of("rds"):
        mode = "multi" if rds["multi_az"] else "single"
        label = "Multi-AZ" if rds["multi_az"] else "Single-AZ"
        add(rds, "Database", f"{rds['instance_class']} {label}", HOURS, "hours",
            prices["rds"][rds["instance_class"]][f"{rds['engine']}_{mode}"])
        add(rds, "Storage", f"gp3 database storage, {label}", rds["storage_gb"], "GB-months",
            rates[f"rds_gp3_{rds['engine']}_{mode}"])
        if design.has_public_address(rds):
            add(rds, "Networking", "Public IPv4", HOURS, "address-hours", rates["public_ipv4_hour"])

    for s3 in design.of("s3"):
        tiers = rates["s3_standard_gb_month"]
        add(s3, "Storage", "S3 Standard storage", s3["storage_gb"], "GB-months", tiers[0][1],
            tiered(s3["storage_gb"], tiers))
        requests = (s3["put_requests"] * rates["s3_put_request"]
                    + s3["get_requests"] * rates["s3_get_request"])
        total = s3["put_requests"] + s3["get_requests"]
        if total:
            add(s3, "Storage", "S3 requests", total, "requests", requests / total, requests)
        egress += s3["egress_gb"]

    if egress:
        billable = max(0.0, egress - PRICING["free_egress_gb"])
        tiers = rates["internet_egress_gb"]
        add(None, "Data transfer", f"Data out to internet, after {PRICING['free_egress_gb']} GB free",
            billable, "GB", tiers[0][1], tiered(billable, tiers))

    categories = {c: 0.0 for c in ("Compute", "Database", "Storage", "Networking", "Data transfer")}
    by_node: dict[str, float] = {}
    for item in items:
        categories[item["category"]] += item["monthly"]
        if item["node"]:
            by_node[item["node"]] = by_node.get(item["node"], 0) + item["monthly"]
    total = sum(categories.values())
    return {
        "monthly": total, "yearly": total * 12, "categories": categories, "by_node": by_node,
        "items": items, "tips": tips(design, prices), "not_included": NOT_INCLUDED,
        "pricing": {"retrieved": PRICING["retrieved"], "published": PRICING["published"],
                    "region": prices["label"], "source": PRICING["source"]},
    }


def tips(design: Design, prices: dict) -> list[dict]:
    """Cheaper equivalents worth considering."""
    found = []
    for ec2 in design.of("ec2"):
        family, size = ec2["instance_type"].split(".")
        arm = {"t3": "t4g", "m7i": "m7g"}.get(family)
        if arm and f"{arm}.{size}" in prices["ec2"]:
            new = f"{arm}.{size}"
            saving = (prices["ec2"][ec2["instance_type"]]["hourly"] - prices["ec2"][new]["hourly"]) \
                * ec2["count"] * ec2["hours"]
            if saving > 0:
                found.append({
                    "node": ec2.id, "saving": saving,
                    "title": f"Run {ec2.name} on {new}",
                    "detail": "Same vCPU and memory on Graviton. Your software must support arm64.",
                    "fix": {"label": f"Switch to {new}",
                            "set": [{"node": ec2.id, "key": "instance_type", "value": new}]},
                })
    used = {nat.id for s in design.of("subnet") if (nat := design.nat_for(s))}
    for nat in design.of("nat"):
        if nat.id not in used:
            hourly = prices["rates"]["nat_hour"] + prices["rates"]["public_ipv4_hour"]
            found.append({
                "node": nat.id, "saving": hourly * HOURS, "fix": None,
                "title": f"{nat.name} is not used",
                "detail": "No private subnet routes through it. Remove it or point a subnet at it.",
            })
    return sorted(found, key=lambda t: -t["saving"])
