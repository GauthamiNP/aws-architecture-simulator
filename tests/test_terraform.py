"""Generated files must satisfy the real terraform binary, not just look right."""

import shutil
import subprocess

import pytest

from archsim.model import parse
from archsim.terraform import generate, hcl
from server.main import run_terraform

needs_terraform = pytest.mark.skipif(not shutil.which("terraform"), reason="terraform is not installed")


def test_strings_cannot_escape():
    assert hcl('a" ${file("/etc/passwd")} %{if}') == r'"a\" $${file(\"/etc/passwd\")} %%{if}"'


def test_names_are_unique_and_safe(raw):
    design = raw("lean")
    for node in design["nodes"]:
        node["name"] = '9"}\n${evil}'
    main = generate(parse(design))["main.tf"]
    assert "evil}" not in main
    headers = [line for line in main.splitlines() if line.startswith("module ")]
    assert len(headers) == len(set(headers)) == 8


def test_no_password_is_generated(raw):
    files = generate(parse(raw("three-tier")))
    assert "manage_master_user_password = true" in files["modules/rds/main.tf"]


def variants(raw):
    yield from (raw(name) for name in ("three-tier", "lean", "single-server"))
    hostile = raw("lean")
    hostile["name"] = "1 ${x} %{y} \\ \" \n"
    for node in hostile["nodes"]:
        node["name"] = "Ünï ${x} \""
        if node["id"] == "web":  # two groups that trust each other, and themselves
            node["config"]["ingress"] = [
                {"from": 1, "to": 2, "source": "sg:db"}, {"from": 1, "to": 2, "source": "sg:web"}]
    yield hostile
    yield {"name": "Nothing", "region": "eu-west-1", "nodes": []}
    yield {"name": "Half done", "region": "ap-south-1", "nodes": [
        {"id": "v", "type": "vpc", "name": "v", "parent": None},
        {"id": "a", "type": "alb", "name": "a", "parent": "v"},
        {"id": "r", "type": "rds", "name": "r", "parent": "v"},
    ]}


# A full apply against a mocked AWS provider: no account, no network, no resources.
# It catches what `validate` cannot, such as a for_each that depends on unknown values.
MOCK = """
mock_provider "aws" {
  mock_data "aws_iam_policy_document" { defaults = { json = "{}" } }
  mock_resource "aws_iam_role" { defaults = { arn = "arn:aws:iam::123456789012:role/x" } }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:us-east-1:123456789012:log-group:x" }
  }
  mock_resource "aws_lb" {
    defaults = { arn = "arn:aws:elasticloadbalancing:us-east-1:123456789012:loadbalancer/app/x/1" }
  }
  mock_resource "aws_lb_target_group" {
    defaults = { arn = "arn:aws:elasticloadbalancing:us-east-1:123456789012:targetgroup/x/1" }
  }
}
run "apply" {
  command = apply
}
"""
CERTIFICATE = 'variables { certificate_arn = "arn:aws:acm:us-east-1:123456789012:certificate/x" }'


@needs_terraform
@pytest.mark.terraform
@pytest.mark.parametrize("index", range(6))
def test_terraform_accepts_the_output(raw, tmp_path, index):
    design = list(variants(raw))[index]
    result = run_terraform(generate(parse(design)), tmp_path)
    assert result["valid"], result["messages"]
    if index < 4:
        needs_certificate = "certificate_arn" in (tmp_path / "variables.tf").read_text()
        (tmp_path / "mock.tftest.hcl").write_text(MOCK + (CERTIFICATE if needs_certificate else ""))
        run = subprocess.run(["terraform", "test", "-no-color"], cwd=tmp_path, check=False,
                             capture_output=True, text=True)
        assert run.returncode == 0, run.stdout + run.stderr
