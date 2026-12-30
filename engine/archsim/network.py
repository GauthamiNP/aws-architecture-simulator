"""Networking and dependency validation: will this design deploy, and will traffic flow?"""

from __future__ import annotations

from .model import Design, Edge, Node, parse_cidr


def fix(label: str, *changes: tuple[Node, str, object]) -> dict:
    return {"label": label, "set": [{"node": n.id, "key": k, "value": v} for n, k, v in changes]}


def allow_rule(target: Node, port: int, source: Node) -> dict:
    origin = "0.0.0.0/0" if source.type == "internet" else f"sg:{source.id}"
    rule = {"from": port, "to": port, "source": origin}
    return fix(f"Allow port {port} from {source.name}", (target, "ingress", [*target["ingress"], rule]))


def validate(design: Design) -> list[dict]:
    issues: list[dict] = []

    def report(level, code, node, title, detail, fix=None, edge=None):
        issues.append({"level": level, "code": code, "node": node.id if node else None,
                       "edge": edge.id if edge else None, "title": title, "detail": detail, "fix": fix})

    if not design.nodes:
        return issues

    # --- address space
    vpcs = [(v, parse_cidr(v["cidr"])) for v in design.of("vpc")]
    for index, (vpc, block) in enumerate(vpcs):
        if not block:
            report("error", "cidr-invalid", vpc, f"{vpc.name} has an invalid CIDR block",
                   f"“{vpc['cidr']}” is not a network address such as 10.0.0.0/16.")
        else:
            if not 16 <= block.prefixlen <= 28:
                report("error", "vpc-size", vpc, f"{vpc.name} is the wrong size",
                       f"A VPC must be between /16 and /28. This one is /{block.prefixlen}.")
            if not block.is_private:
                report("warning", "vpc-public-range", vpc, f"{vpc.name} uses public address space",
                       "Use a private range, or hosts at those real addresses become unreachable.")
            for other, other_block in vpcs[:index]:
                if other_block and block.overlaps(other_block):
                    report("info", "vpc-overlap", vpc, f"{vpc.name} overlaps {other.name}",
                           "This deploys, but the two VPCs can never be peered.")
        if not design.children(vpc, "subnet"):
            report("warning", "vpc-empty", vpc, f"{vpc.name} has no subnets",
                   "Add a subnet to place resources in it.")

        subnets = [(s, parse_cidr(s["cidr"])) for s in design.children(vpc, "subnet")]
        for position, (subnet, part) in enumerate(subnets):
            if not part:
                report("error", "cidr-invalid", subnet, f"{subnet.name} has an invalid CIDR block",
                       f"“{subnet['cidr']}” is not a network address such as 10.0.1.0/24.")
                continue
            if not 16 <= part.prefixlen <= 28:
                report("error", "subnet-size", subnet, f"{subnet.name} is the wrong size",
                       f"A subnet must be between /16 and /28. This one is /{part.prefixlen}.")
            if block and not part.subnet_of(block):
                report("error", "subnet-outside", subnet, f"{subnet.name} is outside its VPC",
                       f"{part} is not part of {vpc.name} ({block}).")
            for other, other_part in subnets[:position]:
                if other_part and part.overlaps(other_part):
                    report("error", "subnet-overlap", subnet, f"{subnet.name} overlaps {other.name}",
                           f"{part} and {other_part} share addresses. AWS rejects overlapping subnets.")
            need = sum(e["count"] for e in design.children(subnet, "ec2"))
            free = part.num_addresses - 5  # AWS reserves five addresses in every subnet
            if need > free:
                report("error", "subnet-full", subnet, f"{subnet.name} is too small",
                       f"It has {free} usable addresses for {need} instances.")

    # --- routing
    for subnet in design.of("subnet"):
        vpc = design.vpc_of(subnet)
        if subnet["public"]:
            if not vpc["internet_gateway"]:
                report("error", "igw-missing", subnet, f"{subnet.name} has no route to the internet",
                       f"It is marked public, but {vpc.name} has no internet gateway.",
                       fix("Add internet gateway", (vpc, "internet_gateway", True)))
        elif subnet["nat"]:
            nat = design.nat_for(subnet)
            if not nat:
                report("error", "nat-invalid", subnet, f"{subnet.name} points to an unusable NAT gateway",
                       "The NAT gateway must exist and sit in a public subnet of the same VPC.",
                       fix("Clear NAT route", (subnet, "nat", "")))
            elif design.subnets_of(nat)[0]["az"] != subnet["az"]:
                report("warning", "nat-cross-az", subnet, f"{subnet.name} depends on another zone",
                       f"{nat.name} is in zone {design.subnets_of(nat)[0]['az']}. If that zone fails, "
                       "this subnet loses outbound access.")
    for nat in design.of("nat"):
        home = design.subnets_of(nat)[0]
        if not design.is_public(home):
            report("error", "nat-private", nat, f"{nat.name} cannot reach the internet",
                   f"A NAT gateway has to be in a public subnet, and {home.name} is not one.")

    # --- resources
    for ec2 in design.of("ec2"):
        subnet = design.subnets_of(ec2)[0]
        if ec2["public_ip"] and not design.is_public(subnet):
            report("warning", "public-ip-unused", ec2, f"{ec2.name} has a public IP that does nothing",
                   f"{subnet.name} has no internet gateway route, but the address is still billed.",
                   fix("Remove public IP", (ec2, "public_ip", False)))
        if not design.has_public_address(ec2) and not design.nat_for(subnet):
            if ec2["egress_gb"]:
                report("error", "no-egress", ec2, f"{ec2.name} cannot send traffic to the internet",
                       f"You planned {ec2['egress_gb']:g} GB a month, but {subnet.name} has no way out.")
            else:
                report("info", "no-egress", ec2, f"{ec2.name} has no outbound internet access",
                       "Fine for a closed system. Package updates and external APIs will not work.")

    for kind, what in (("alb", "load balancer"), ("rds", "database subnet group")):
        for node in design.of(kind):
            subnets, vpc = design.subnets_of(node), design.vpc_of(node)
            if any(design.vpc_of(s) is not vpc for s in subnets):
                report("error", "wrong-vpc", node, f"{node.name} uses subnets from another VPC",
                       f"Every subnet of a {what} must be in {vpc.name}.")
            zones = [s["az"] for s in subnets]
            if len(set(zones)) < 2:
                report("error", "two-zones", node, f"{node.name} needs subnets in two zones",
                       f"A {what} must span at least two availability zones. It now spans {len(set(zones))}.")
            if kind == "alb" and len(set(zones)) < len(zones):
                report("error", "zone-duplicate", node, f"{node.name} has two subnets in one zone",
                       "A load balancer accepts one subnet per availability zone.")

    for alb in design.of("alb"):
        subnets = design.subnets_of(alb)
        private = [s.name for s in subnets if not design.is_public(s)]
        if not alb["internal"] and private:
            report("error", "alb-private", alb, f"{alb.name} is internet-facing in a private subnet",
                   f"Traffic from the internet cannot reach {', '.join(private)}.")
        for subnet in subnets:
            part = parse_cidr(subnet["cidr"])
            if part and part.prefixlen > 27:
                report("error", "alb-subnet-size", alb, f"{subnet.name} is too small for {alb.name}",
                       "A load balancer needs subnets of /27 or larger.")
        targets = [design.nodes[e.target] for e in design.edges if e.source == alb.id]
        if not targets:
            report("warning", "alb-no-targets", alb, f"{alb.name} has no targets",
                   "Connect it to an EC2 group, or every request returns 503.")
        zones = {s["az"] for s in subnets}
        for target in targets:
            zone = design.subnets_of(target)[0]["az"]
            if zones and zone not in zones:
                report("error", "target-zone", alb, f"{alb.name} cannot use {target.name}",
                       f"The target is in zone {zone}, which the load balancer does not cover.")

    for rds in design.of("rds"):
        subnets = design.subnets_of(rds)
        if rds["publicly_accessible"] and subnets and not all(map(design.is_public, subnets)):
            report("warning", "rds-public-private", rds, f"{rds.name} is public but its subnets are not",
                   "All subnets in the group must be public for the public address to work.",
                   fix("Make private", (rds, "publicly_accessible", False)))

    # --- security group references
    for node in [*design.of("ec2"), *design.of("alb"), *design.of("rds")]:
        for rule in node["ingress"]:
            source = rule["source"]
            if source.startswith("sg:"):
                peer = design.nodes.get(source[3:])
                valid = peer and "ingress" in peer.config and design.vpc_of(peer) is design.vpc_of(node)
                message = "It refers to a security group that is missing or in another VPC."
            else:
                valid = parse_cidr(source)
                message = f"“{source}” is not a network address such as 203.0.113.4/32."
            if not valid:
                keep = [r for r in node["ingress"] if r is not rule]
                report("error", "rule-source", node, f"{node.name} has an invalid inbound rule", message,
                       fix("Remove rule", (node, "ingress", keep)))

    for edge in design.edges:
        check_edge(design, edge, report)

    order = {"error": 0, "warning": 1, "info": 2}
    return sorted(issues, key=lambda i: order[i["level"]])


def check_edge(design: Design, edge: Edge, report) -> None:
    """Can traffic on this connection really get through?"""
    source, target = design.nodes[edge.source], design.nodes[edge.target]
    route = f"{source.name} → {target.name}"

    if target.type == "s3":
        if source.type == "internet":
            if target["block_public_access"] or not target["public_read"]:
                report("warning", "s3-private", target, f"{route} is blocked",
                       "Anonymous visitors cannot read this bucket. That is the safe default. Serve "
                       "public files through a CDN or signed links.", edge=edge)
            return
        subnet, vpc = design.subnets_of(source)[0], design.vpc_of(source)
        if not (vpc["s3_endpoint"] or design.has_public_address(source) or design.nat_for(subnet)):
            report("error", "s3-unreachable", source, f"{route} has no route",
                   "The subnet has no way out. An S3 gateway endpoint is free and solves this.",
                   fix("Add S3 endpoint", (vpc, "s3_endpoint", True)), edge)
        elif not vpc["s3_endpoint"] and design.nat_for(subnet):
            report("info", "s3-via-nat", source, f"{route} goes through the NAT gateway",
                   "NAT processing is billed per GB. An S3 gateway endpoint is free.",
                   fix("Add S3 endpoint", (vpc, "s3_endpoint", True)), edge)
        return

    if source.type == "internet":
        if not design.has_public_address(target):
            report("error", "not-public", target, f"{route} has no route",
                   f"{target.name} has no address that the internet can reach.", edge=edge)
            return
    elif design.vpc_of(source) is not design.vpc_of(target):
        report("error", "cross-vpc", target, f"{route} crosses VPCs",
               "Peering is not modelled. Put both resources in the same VPC.", edge=edge)
        return

    for port in design.ports_for(edge):
        if not design.allows(target, port, source):
            report("error", "sg-blocked", target, f"{route} is blocked on port {port}",
                   f"No inbound rule on {target.name} admits this traffic.",
                   allow_rule(target, port, source), edge)
