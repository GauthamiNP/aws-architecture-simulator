"""Rebuild engine/archsim/data/pricing.json from the public AWS Price List.

    python scripts/refresh_pricing.py                # download everything
    python scripts/refresh_pricing.py --cache DIR    # reuse CSVs already in DIR

The price list needs no AWS account or credentials. The EC2 files are a few
hundred MB per region, so they are streamed and only matching rows are kept.
"""

from __future__ import annotations

import argparse
import csv
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

BASE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws"
OUT = Path(__file__).resolve().parents[1] / "engine/archsim/data/pricing.json"

REGIONS = {
    "us-east-1": "US East (N. Virginia)",
    "eu-west-1": "Europe (Ireland)",
    "ap-south-1": "Asia Pacific (Mumbai)",
}
SERVICES = ["AmazonEC2", "AmazonRDS", "AmazonS3", "AWSELB", "AWSDataTransfer", "AmazonVPC"]

EC2_TYPES = [
    "t3.micro", "t3.small", "t3.medium", "t3.large",
    "t4g.micro", "t4g.small", "t4g.medium", "t4g.large",
    "m7i.large", "m7i.xlarge", "m7g.large", "m7g.xlarge",
    "c7g.large", "c7g.xlarge", "r7g.large", "r7g.xlarge",
]
RDS_CLASSES = [
    "db.t4g.micro", "db.t4g.small", "db.t4g.medium", "db.t4g.large",
    "db.m7g.large", "db.m7g.xlarge", "db.r7g.large", "db.r7g.xlarge",
]
ENGINES = {"postgres": "PostgreSQL", "mysql": "MySQL"}


def lines(service: str, region: str, cache: Path | None):
    if cache and (path := cache / f"{service}-{region}.csv").exists():
        with path.open(encoding="utf-8", newline="") as handle:
            yield from handle
        return
    url = f"{BASE}/{service}/current/{region}/index.csv"
    with urllib.request.urlopen(url, timeout=120) as response:
        for raw in response:
            yield raw.decode("utf-8")


def on_demand_rows(service: str, region: str, cache: Path | None):
    """Return (publication date, on-demand rows as dicts)."""
    source = lines(service, region, cache)
    published = ""
    for _ in range(5):
        key, value = next(csv.reader([next(source)]))
        if key == "Publication Date":
            published = value[:10]
    header = next(csv.reader([next(source)]))
    # The substring test is a cheap prefilter: reserved rows can also contain it
    # (in MarketOption), so TermType decides.
    wanted = (line for line in source if '"OnDemand"' in line)
    rows = (dict(zip(header, row, strict=False)) for row in csv.reader(wanted))
    return published, (row for row in rows if row["TermType"] == "OnDemand")


def tier(row: dict) -> list:
    end = row["EndingRange"]
    return [None if end == "Inf" else float(end), float(row["PricePerUnit"])]


def single(found: dict, key: str, row: dict) -> None:
    """Store a flat rate, failing loudly if the filter matched two prices."""
    price = float(row["PricePerUnit"])
    if found.setdefault(key, price) != price:
        raise SystemExit(f"Ambiguous price for {key}: {found[key]} and {price}")


def usage(row: dict) -> str:
    """Usage type without the regional prefix, e.g. APS3-NatGateway-Hours."""
    value = row["usageType"]
    head, _, rest = value.partition("-")
    return rest if head in {"USE1", "EU", "EUW1", "APS3"} else value


def parse(service: str, region: str, cache: Path | None) -> tuple[str, str, str, dict]:
    published, rows = on_demand_rows(service, region, cache)
    flat: dict = {}
    tiers: dict = {}
    ec2: dict = {}
    rds: dict = {}
    for row in rows:
        kind = usage(row)
        if service == "AmazonEC2":
            if (
                row["Instance Type"] in EC2_TYPES
                and kind == f"BoxUsage:{row['Instance Type']}"
                and row["operation"] == "RunInstances"
                and row["Tenancy"] == "Shared"
            ):
                entry = ec2.setdefault(row["Instance Type"], {})
                single(entry, "hourly", row)
                entry |= {
                    "vcpu": int(row["vCPU"]),
                    "memory_gib": float(row["Memory"].split()[0]),
                    "arch": "arm64" if row["Instance Type"].split(".")[0].endswith("g") else "x86_64",
                }
            elif kind == "EBS:VolumeUsage.gp3":
                single(flat, "ebs_gp3_gb_month", row)
            elif row["operation"] == "NatGateway" and kind == "NatGateway-Hours":
                single(flat, "nat_hour", row)
            elif row["operation"] == "NatGateway" and kind == "NatGateway-Bytes":
                single(flat, "nat_gb", row)
        elif service == "AmazonRDS":
            engine = next((k for k, v in ENGINES.items() if row["Database Engine"] == v), None)
            if not engine:
                continue
            cls = row["Instance Type"]
            for prefix, az in (("InstanceUsage:", "single"), ("Multi-AZUsage:", "multi")):
                # Usage types abbreviate sizes (db.m7g.xl), so match the prefix only.
                if cls in RDS_CLASSES and kind.startswith(prefix):
                    entry = rds.setdefault(cls, {
                        "vcpu": int(row["vCPU"]),
                        "memory_gib": float(row["Memory"].split()[0]),
                    })
                    single(entry, f"{engine}_{az}", row)
            if kind == "RDS:GP3-Storage":
                single(flat, f"rds_gp3_{engine}_single", row)
            elif kind == "RDS:Multi-AZ-GP3-Storage":
                single(flat, f"rds_gp3_{engine}_multi", row)
        elif service == "AWSELB" and row["operation"] == "LoadBalancing:Application":
            if kind == "LoadBalancerUsage":
                single(flat, "alb_hour", row)
            elif kind == "LCUUsage":
                single(flat, "alb_lcu_hour", row)
        elif service == "AmazonVPC" and kind == "PublicIPv4:InUseAddress":
            single(flat, "public_ipv4_hour", row)
        elif service == "AmazonS3":
            if kind == "TimedStorage-ByteHrs":
                tiers.setdefault("s3_standard_gb_month", []).append(tier(row))
            elif kind == "Requests-Tier1":
                single(flat, "s3_put_request", row)
            elif kind == "Requests-Tier2":
                single(flat, "s3_get_request", row)
        elif (service == "AWSDataTransfer" and kind == "DataTransfer-Out-Bytes"
              and row["Transfer Type"] == "AWS Outbound"):
            tiers.setdefault("internet_egress_gb", []).append(tier(row))
    for rows_ in tiers.values():
        rows_.sort(key=lambda t: t[0] or float("inf"))
    result = {"rates": flat | tiers}
    if ec2:
        result["ec2"] = {k: ec2[k] for k in EC2_TYPES if k in ec2}
    if rds:
        result["rds"] = {k: rds[k] for k in RDS_CLASSES if k in rds}
    return region, service, published, result


REQUIRED = {
    "ebs_gp3_gb_month", "nat_hour", "nat_gb", "alb_hour", "alb_lcu_hour", "public_ipv4_hour",
    "s3_standard_gb_month", "s3_put_request", "s3_get_request", "internet_egress_gb",
    *(f"rds_gp3_{e}_{az}" for e in ENGINES for az in ("single", "multi")),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    cache = parser.parse_args().cache

    regions = {k: {"label": v, "rates": {}, "ec2": {}, "rds": {}} for k, v in REGIONS.items()}
    published: dict[str, str] = {}
    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(parse, s, r, cache) for r in REGIONS for s in SERVICES]
        for job in jobs:
            region, service, date, result = job.result()
            published[service] = max(published.get(service, ""), date)
            for key, value in result.items():
                regions[region][key].update(value)

    for name, region in regions.items():
        missing = REQUIRED - region["rates"].keys()
        if missing or not region["ec2"] or not region["rds"]:
            raise SystemExit(f"{name}: missing {sorted(missing) or 'instances'}")

    OUT.write_text(json.dumps({
        "source": "AWS Price List (public bulk files), on-demand rates in USD",
        "source_url": BASE,
        "retrieved": datetime.now(UTC).date().isoformat(),
        "published": dict(sorted(published.items())),
        "free_egress_gb": 100,
        "regions": regions,
    }, indent=1) + "\n")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
