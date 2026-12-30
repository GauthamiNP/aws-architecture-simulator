import pytest

from archsim.compare import compare
from archsim.model import parse
from archsim.network import validate
from archsim.security import assess


def codes(design):
    return {f["code"]: f["severity"] for f in assess(design)["findings"]}


def test_hardened_template_is_clean(raw):
    result = assess(parse(raw("three-tier")))
    assert (result["score"], result["grade"], result["findings"]) == (100, "A", [])


@pytest.mark.parametrize("node, config, code, severity", [
    ("vpc", {"flow_logs": False}, "flow-logs", "medium"),
    ("alb", {"https": False}, "alb-http", "high"),
    ("alb", {"http_redirect": False}, "alb-redirect", "medium"),
    ("alb", {"drop_invalid_headers": False}, "alb-headers", "low"),
    ("web-a", {"imdsv2": False}, "imdsv1", "high"),
    ("web-a", {"encrypted": False}, "ebs-plain", "medium"),
    ("db", {"encrypted": False}, "rds-plain", "high"),
    ("db", {"backup_days": 0}, "rds-backup", "high"),
    ("db", {"backup_days": 3}, "rds-backup", "low"),
    ("db", {"multi_az": False}, "rds-single-az", "medium"),
    ("db", {"ingress": [{"from": 5432, "to": 5432, "source": "10.0.0.0/16"}]}, "rds-wide", "low"),
    ("assets", {"block_public_access": False}, "s3-bpa", "high"),
    ("assets", {"block_public_access": False, "public_read": True}, "s3-public", "critical"),
    ("assets", {"tls_only": False}, "s3-tls", "medium"),
])
def test_each_weakness_is_found_and_its_fix_works(raw, edit, node, config, code, severity):
    design = raw("three-tier")
    parsed = edit(design, node, **config)
    assert codes(parsed)[code] == severity
    finding = next(f for f in assess(parsed)["findings"] if f["code"] == code)
    if finding["fix"]:
        for change in finding["fix"]["set"]:
            parsed = edit(design, change["node"], **{change["key"]: change["value"]})
        assert code not in codes(parsed)


def test_open_ssh_depends_on_reachability(raw, edit):
    rule = [{"from": 22, "to": 22, "source": "0.0.0.0/0"}]
    assert codes(edit(raw("three-tier"), "web-a", ingress=rule))["open-risky"] == "medium"
    assert codes(edit(raw("single-server"), "web", ingress=rule))["open-risky"] == "critical"


def test_a_wide_port_range_counts_as_risky(raw, edit):
    rule = [{"from": 0, "to": 65535, "source": "0.0.0.0/0"}]
    assert codes(edit(raw("single-server"), "web", ingress=rule))["open-risky"] == "critical"


def test_exposure_follows_rules_through_the_load_balancer(raw, edit):
    paths = {e["node"]: [p["node"] for p in e["path"]]
             for e in assess(parse(raw("three-tier")))["exposure"]}
    assert paths["db"] == ["alb", "web-a", "db"]
    closed = assess(edit(raw("three-tier"), "alb", ingress=[]))
    assert closed["exposure"] == []


def test_a_critical_finding_caps_the_score(raw, edit):
    design = edit(raw("three-tier"), "assets", block_public_access=False, public_read=True)
    assert assess(design)["score"] <= 49


def test_compare_lines_up_the_same_issue(raw):
    result = compare(parse(raw("single-server")), parse(raw("lean")))
    assert result["monthly_delta"] == pytest.approx(result["b"]["monthly"] - result["a"]["monthly"])
    standby = next(f for f in result["findings"] if f["code"] == "rds-single-az")
    assert standby["a"] and standby["b"]
    assert result["a"]["exposed"] == 2 and result["b"]["exposed"] == 1


def test_no_settings_combination_crashes_the_checks(raw, edit):
    """Dangling references are legal while someone is editing."""
    design = edit(raw("three-tier"), "alb", subnets=["ghost"])
    assert validate(design) and assess(design)
    empty = parse({"name": "", "region": "us-east-1", "nodes": []})
    assert validate(empty) == [] and assess(empty)["score"] is None
