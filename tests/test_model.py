import pytest

from archsim.model import CATALOG, PRICING, DesignError, is_world, parse


def test_catalog_defaults_are_valid_for_every_region():
    for region in PRICING["regions"]:
        parse({"name": "x", "region": region, "nodes": [
            {"id": "v", "type": "vpc", "name": "v", "parent": None},
            {"id": "s", "type": "subnet", "name": "s", "parent": "v"},
            {"id": "e", "type": "ec2", "name": "e", "parent": "s"},
            {"id": "r", "type": "rds", "name": "r", "parent": "v"},
        ]})
    assert set(CATALOG["regions"]) == set(PRICING["regions"])


@pytest.mark.parametrize("source, expected", [
    ("0.0.0.0/0", True), ("128.0.0.0/1", True), ("10.0.0.0/8", False),
    ("203.0.113.4/32", False), ("sg:web", False), ("nonsense", False),
])
def test_is_world(source, expected):
    assert is_world(source) is expected


@pytest.mark.parametrize("change", [
    lambda d: d.update(region="mars"),
    lambda d: d.update(nodes="no"),
    lambda d: d["nodes"].append(d["nodes"][0]),
    lambda d: d["nodes"][1].update(parent="ghost"),
    lambda d: d["nodes"][1].update(parent=["x"]),
    lambda d: d["nodes"][1].update(type="lambda"),
    lambda d: d["nodes"][2].update(parent=None),
    lambda d: d["edges"].append({"id": "x", "source": "internet", "target": "ghost"}),
    lambda d: d["edges"].append({"id": "x", "source": "db", "target": "alb"}),
    lambda d: next(n for n in d["nodes"] if n["id"] == "web-a")["config"].update(count=0),
    lambda d: next(n for n in d["nodes"] if n["id"] == "web-a")["config"].update(count=1.5),
    lambda d: next(n for n in d["nodes"] if n["id"] == "web-a")["config"].update(hours=float("nan")),
    lambda d: next(n for n in d["nodes"] if n["id"] == "web-a")["config"].update(instance_type="x.big"),
    lambda d: next(n for n in d["nodes"] if n["id"] == "web-a")["config"].update(
        ingress=[{"from": 90, "to": 80, "source": "0.0.0.0/0"}]),
])
def test_malformed_designs_are_rejected(raw, change):
    design = raw("three-tier")
    change(design)
    with pytest.raises(DesignError):
        parse(design)
