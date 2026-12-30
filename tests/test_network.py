import pytest

from archsim.model import parse
from archsim.network import validate


def codes(design, level=None):
    return {i["code"] for i in validate(design) if level in (None, i["level"])}


@pytest.mark.parametrize("template", ["three-tier", "lean", "single-server"])
def test_templates_deploy(raw, template):
    assert codes(parse(raw(template)), "error") == set()


@pytest.mark.parametrize("node, config, code", [
    ("vpc", {"cidr": "10.0.0.0/8"}, "vpc-size"),
    ("vpc", {"cidr": "10.0.0.1/16"}, "cidr-invalid"),
    ("vpc", {"cidr": "10.9.0.0/16"}, "subnet-outside"),
    ("vpc", {"internet_gateway": False}, "igw-missing"),
    ("app-a", {"cidr": "10.0.11.0/25"}, "subnet-overlap"),
    ("app-a", {"cidr": "10.0.10.0/29"}, "subnet-size"),
    ("app-a", {"nat": "ghost"}, "nat-invalid"),
    ("app-a", {"nat": ""}, "no-egress"),
    ("app-a", {"az": "c"}, "target-zone"),
    ("pub-a", {"public": False}, "nat-private"),
    ("pub-a", {"cidr": "10.0.0.0/28"}, "alb-subnet-size"),
    ("pub-a", {"az": "b"}, "zone-duplicate"),
    ("alb", {"subnets": ["pub-a"]}, "two-zones"),
    ("alb", {"subnets": ["app-a", "app-b"]}, "alb-private"),
    ("alb", {"ingress": []}, "sg-blocked"),
    ("db", {"subnets": ["data-a"]}, "two-zones"),
    ("db", {"ingress": [{"from": 3306, "to": 3306, "source": "sg:web-a"}]}, "sg-blocked"),
    ("db", {"ingress": [{"from": 5432, "to": 5432, "source": "sg:ghost"}]}, "rule-source"),
])
def test_broken_settings_are_reported(raw, edit, node, config, code):
    assert code in codes(edit(raw("three-tier"), node, **config), "error")


def test_small_subnet_counts_the_reserved_addresses(raw, edit):
    design = raw("three-tier")
    edit(design, "app-a", cidr="10.0.10.0/28")
    assert "subnet-full" not in codes(edit(design, "web-a", count=11))
    assert "subnet-full" in codes(edit(design, "web-a", count=12))


def test_cidr_rule_covering_the_source_subnet_is_enough(raw, edit):
    design = edit(raw("three-tier"), "db", ingress=[{"from": 5432, "to": 5432, "source": "10.0.0.0/16"}])
    assert "sg-blocked" not in codes(design)


def test_s3_needs_a_route(raw, edit):
    design = raw("lean")
    issues = validate(edit(design, "vpc", s3_endpoint=False))
    issue = next(i for i in issues if i["code"] == "s3-unreachable")
    change = issue["fix"]["set"][0]
    assert "s3-unreachable" not in codes(edit(design, change["node"], **{change["key"]: change["value"]}))


def test_traffic_cannot_cross_vpcs(raw):
    design = raw("lean")
    design["nodes"] += [
        {"id": "v2", "type": "vpc", "name": "other", "parent": None, "config": {"cidr": "10.1.0.0/16"}},
        {"id": "db2", "type": "rds", "name": "db2", "parent": "v2"},
    ]
    design["edges"].append({"id": "x", "source": "web", "target": "db2"})
    assert "cross-vpc" in codes(parse(design), "error")
