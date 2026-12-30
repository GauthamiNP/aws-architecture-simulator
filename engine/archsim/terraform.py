"""Generate a Terraform configuration that wires the design to the reusable modules.

Nothing here runs Terraform. Every value from the design goes through `hcl`,
which quotes strings and escapes template markers, so a name can never become code.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .model import PRICING, Design, Node

MODULES = Path(__file__).parent / "terraform_modules"


class Raw(str):
    """A Terraform expression to emit as is. Only build these from slugs."""


def hcl(value, indent: int = 0) -> str:
    pad, inner = "  " * indent, "  " * (indent + 1)
    if isinstance(value, Raw):
        return str(value)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return f"{value:g}" if isinstance(value, float) else str(value)
    if isinstance(value, str):
        return json.dumps(value).replace("${", "$${").replace("%{", "%%{")
    if isinstance(value, dict):
        if not value:
            return "{}"
        if all(not isinstance(v, (dict, list)) for v in value.values()) and indent > 1:
            return "{ " + ", ".join(f"{k} = {hcl(v)}" for k, v in value.items()) + " }"
        return "{\n" + "\n".join(attributes(value, indent + 1)) + f"\n{pad}}}"
    if not value:
        return "[]"
    if len(value) == 1 and not isinstance(value[0], dict):
        return f"[{hcl(value[0], indent)}]"
    return "[\n" + "".join(f"{inner}{hcl(v, indent + 1)},\n" for v in value) + f"{pad}]"


def attributes(values: dict, indent: int) -> list[str]:
    """Render `key = value` lines, aligned the way `terraform fmt` does it."""
    rendered = [(k, hcl(v, indent)) for k, v in values.items()]
    lines, group = [], []

    def flush():
        width = max((len(k) for k, _ in group), default=0)
        lines.extend(f"{'  ' * indent}{k:<{width}} = {v}" for k, v in group)
        group.clear()

    for key, text in rendered:
        if "\n" in text:
            flush()
            lines.append(f"{'  ' * indent}{key} = {text}")
        else:
            group.append((key, text))
    flush()
    return lines


def block(header: str, *sections: dict) -> str:
    """A block whose sections are separated by blank lines."""
    body = "\n\n".join("\n".join(attributes(s, 1)) for s in sections if s)
    return f"{header} {{\n{body}\n}}\n"


def slugify(text: str, separator: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", separator, text.lower()).strip(separator)
    return slug if slug[:1].isalpha() else f"x{separator}{slug}".strip(separator)


def unique_slugs(nodes: list[Node]) -> dict[str, str]:
    result, used = {}, set()
    for node in nodes:
        base = slugify(node.name, "_")[:40].strip("_")
        slug, number = base, 2
        while slug in used:
            slug, number = f"{base}_{number}", number + 1
        used.add(slug)
        result[node.id] = slug
    return result


def generate(design: Design) -> dict[str, str]:
    slugs = unique_slugs(list(design.nodes.values()))
    project = slugify(design.name, "-")[:24].strip("-")
    needs_certificate = any(a["https"] for a in design.of("alb"))
    blocks: list[str] = []
    outputs: list[str] = []
    used: set[str] = set()

    def named(node: Node) -> Raw:
        return Raw(f'"${{var.project}}-{slugs[node.id].replace("_", "-")}"')

    def module(node: Node, source: str, *sections: dict, prefix: str = "") -> None:
        used.add(source)
        blocks.append(block(f'module "{prefix}{slugs[node.id]}"',
                            {"source": f"./modules/{source}"}, *sections))

    def output(node: Node, suffix: str, attribute: str) -> None:
        name = slugs[node.id]
        outputs.append(block(f'output "{name}_{suffix}"', {"value": Raw(f"module.{name}.{attribute}")}))

    def subnet_ref(subnet: Node) -> Raw:
        vpc = design.vpc_of(subnet)
        return Raw(f'module.{slugs[vpc.id]}.subnet_ids["{slugs[subnet.id]}"]')

    def vpc_ref(node: Node) -> Raw:
        return Raw(f"module.{slugs[design.vpc_of(node).id]}.vpc_id")

    def group_ref(node: Node) -> Raw:
        return Raw(f"module.sg_{slugs[node.id]}.id")

    def security_group(node: Node) -> None:
        rules = {}
        for rule in node["ingress"]:
            entry = {"from": rule["from"], "to": rule["to"]}
            if rule["source"].startswith("sg:"):
                peer = design.nodes.get(rule["source"][3:])
                if not peer or "ingress" not in peer.config:
                    continue  # reported by the network check
                origin = slugs[peer.id]
                if peer is node:
                    entry["self"] = True
                else:
                    entry["security_group_id"] = group_ref(peer)
            else:
                anywhere = rule["source"] == "0.0.0.0/0"
                origin = "anywhere" if anywhere else slugify(f"cidr {rule['source']}", "_")
                entry["cidr"] = rule["source"]
            rules[f"tcp_{rule['from']}_{rule['to']}_from_{origin}"] = entry
        module(node, "security_group", {"name": named(node), "vpc_id": vpc_ref(node)},
               {"ingress": rules}, prefix="sg_")

    for vpc in design.of("vpc"):
        subnets = {}
        for subnet in design.children(vpc, "subnet"):
            entry = {"cidr": subnet["cidr"], "az": Raw(f'"${{var.region}}{subnet["az"]}"'),
                     "public": subnet["public"]}
            if nat := design.nat_for(subnet):
                entry["nat"] = slugs[nat.id]
            subnets[slugs[subnet.id]] = entry
        nats = {slugs[n.id]: slugs[n.parent] for n in design.of("nat") if design.vpc_of(n) is vpc}
        module(vpc, "network",
               {"name": named(vpc), "cidr": vpc["cidr"], "internet_gateway": vpc["internet_gateway"],
                "s3_endpoint": vpc["s3_endpoint"], "flow_logs": vpc["flow_logs"]},
               {"subnets": subnets}, {"nat_gateways": nats} if nats else {})

    for s3 in design.of("s3"):
        module(s3, "s3", {"name": named(s3)},
               {k: s3[k] for k in ("block_public_access", "public_read", "versioning", "tls_only")})
        output(s3, "bucket", "bucket")

    for ec2 in design.of("ec2"):
        security_group(ec2)
        buckets = [Raw(f"module.{slugs[e.target]}.arn") for e in design.edges
                   if e.source == ec2.id and design.nodes[e.target].type == "s3"]
        kind = ec2["instance_type"]
        module(ec2, "ec2",
               {"name": named(ec2), "subnet_id": subnet_ref(design.subnets_of(ec2)[0]),
                "security_group_ids": [group_ref(ec2)]},
               {"instance_type": kind,
                "architecture": PRICING["regions"][design.region]["ec2"][kind]["arch"],
                "instance_count": ec2["count"], "volume_gb": ec2["volume_gb"],
                "encrypted": ec2["encrypted"], "public_ip": ec2["public_ip"],
                "require_imdsv2": ec2["imdsv2"]},
               {"s3_bucket_arns": buckets} if buckets else {})
        if ec2["public_ip"]:
            output(ec2, "public_ips", "public_ips")

    for alb in design.of("alb"):
        security_group(alb)
        targets = [
            Raw(f"[for id in module.{slugs[e.target]}.instance_ids : "
                f"{{ instance_id = id, port = {design.ports_for(e)[0]} }}]")
            for e in design.edges if e.source == alb.id
        ]
        certificate = {"certificate_arn": Raw("var.certificate_arn")} if alb["https"] else {}
        module(alb, "alb",
               {"name": named(alb), "vpc_id": vpc_ref(alb),
                "subnet_ids": [subnet_ref(s) for s in design.subnets_of(alb)],
                "security_group_ids": [group_ref(alb)]},
               {k: alb[k] for k in ("internal", "https", "http_redirect", "drop_invalid_headers",
                                    "deletion_protection")} | certificate,
               {"targets": Raw("concat(\n" + "".join(f"    {t},\n" for t in targets) + "  )")}
               if targets else {})
        output(alb, "url", "dns_name")

    for rds in design.of("rds"):
        security_group(rds)
        module(rds, "rds",
               {"name": named(rds), "subnet_ids": [subnet_ref(s) for s in design.subnets_of(rds)],
                "security_group_ids": [group_ref(rds)]},
               {k: rds[k] for k in ("engine", "instance_class", "storage_gb", "multi_az", "encrypted",
                                    "publicly_accessible", "backup_days", "deletion_protection")})
        output(rds, "endpoint", "endpoint")
        output(rds, "secret_arn", "master_user_secret_arn")

    variables = [
        block('variable "region"', {"type": Raw("string"), "default": design.region}),
        block('variable "project"', {"type": Raw("string"), "default": project,
                                     "description": "Prefix for resource names."}),
    ]
    if needs_certificate:
        variables.append(block('variable "certificate_arn"', {
            "type": Raw("string"),
            "description": "ARN of an issued ACM certificate in the same region, for HTTPS."}))

    files = {
        "main.tf": "\n".join(blocks) or "# This design has no resources yet.\n",
        "variables.tf": "\n".join(variables),
        "versions.tf": (MODULES / "network/versions.tf").read_text(encoding="utf-8") + PROVIDER,
    }
    if outputs:
        files["outputs.tf"] = "\n".join(outputs)
    for name in sorted(used):
        for path in sorted((MODULES / name).glob("*.tf")):
            files[f"modules/{name}/{path.name}"] = path.read_text(encoding="utf-8")
    return files


PROVIDER = """
provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = var.project
      ManagedBy = "terraform"
    }
  }
}
"""
