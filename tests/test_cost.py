import pytest

from archsim.cost import estimate, tiered
from archsim.model import parse


def test_tiered_pricing_splits_across_bounds():
    tiers = [[10, 1.0], [30, 0.5], [None, 0.1]]
    assert tiered(5, tiers) == 5
    assert tiered(40, tiers) == pytest.approx(10 + 10 + 1)


def test_three_tier_total_matches_a_hand_calculation(raw):
    """Rates written out, so a pricing refresh that moves them is noticed."""
    expected = (
        4 * 730 * 0.0168                 # t4g.small x4
        + 4 * 20 * 0.08                  # root volumes
        + 730 * 0.129 + 100 * 0.23       # db.t4g.medium Multi-AZ and storage
        + 2 * 730 * (0.045 + 0.005) + 40 * 0.045   # two NAT gateways and their traffic
        + 730 * 0.0225 + 500 * 0.008 + 2 * 730 * 0.005  # load balancer
        + 200 * 0.023 + 10_000 * 5e-6 + 100_000 * 4e-7  # S3
        + (400 + 40 - 100) * 0.09        # internet egress after the free 100 GB
    )
    assert estimate(parse(raw("three-tier")))["monthly"] == pytest.approx(expected)


def test_parts_add_up(raw):
    cost = estimate(parse(raw("three-tier")))
    assert sum(i["monthly"] for i in cost["items"]) == pytest.approx(cost["monthly"])
    assert sum(cost["categories"].values()) == pytest.approx(cost["monthly"])


def test_egress_without_a_route_is_not_billed(raw, edit):
    design = raw("lean")
    before = estimate(parse(design))["monthly"]
    assert estimate(edit(design, "web", egress_gb=500))["monthly"] == before


def test_graviton_tip_reports_the_real_saving(raw, edit):
    design = raw("single-server")
    before = estimate(parse(design))
    tip = before["tips"][0]
    change = tip["fix"]["set"][0]
    after = estimate(edit(design, change["node"], **{change["key"]: change["value"]}))
    assert before["monthly"] - after["monthly"] == pytest.approx(tip["saving"])


def test_empty_design_costs_nothing():
    assert estimate(parse({"name": "", "region": "us-east-1", "nodes": []}))["monthly"] == 0
