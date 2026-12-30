"""Side-by-side comparison of two designs."""

from __future__ import annotations

from .cost import estimate
from .model import CATALOG, Design
from .network import validate
from .security import assess


def summary(design: Design) -> dict:
    cost, issues, security = estimate(design), validate(design), assess(design)
    zones = {design.subnets_of(e)[0]["az"] for e in design.of("ec2")}
    return {
        "name": design.name, "region": design.region,
        "monthly": cost["monthly"], "categories": cost["categories"],
        "score": security["score"], "grade": security["grade"], "counts": security["counts"],
        "network_errors": sum(i["level"] == "error" for i in issues),
        "exposed": sum(e["hops"] == 1 for e in security["exposure"]),
        "compute_zones": len(zones),
        "database_standby": all(r["multi_az"] for r in design.of("rds")) if design.of("rds") else None,
        "resources": {k: len(design.of(k)) for k in CATALOG["types"] if k != "internet"},
        "findings": security["findings"],
    }


def compare(a: Design, b: Design) -> dict:
    left, right = summary(a), summary(b)
    issues = {}
    for side, data in (("a", left), ("b", right)):
        for finding in data.pop("findings"):
            entry = issues.setdefault(finding["code"], {
                "code": finding["code"], "severity": finding["severity"], "a": [], "b": []})
            entry[side].append({"title": finding["title"], "severity": finding["severity"]})
    order = ["critical", "high", "medium", "low"]
    for entry in issues.values():
        entry["severity"] = min((f["severity"] for f in entry["a"] + entry["b"]), key=order.index)
    return {
        "a": left, "b": right,
        "monthly_delta": right["monthly"] - left["monthly"],
        "findings": sorted(issues.values(), key=lambda i: order.index(i["severity"])),
    }
