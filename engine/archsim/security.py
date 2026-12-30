"""Security review: configuration checks, internet exposure paths and a summary score."""

from __future__ import annotations

from collections import deque

from .model import Design, Node, is_world, parse_cidr
from .network import fix

WEIGHTS = {"critical": 30, "high": 15, "medium": 6, "low": 2}
GRADES = [(90, "A"), (75, "B"), (55, "C"), (35, "D"), (0, "F")]
ADMIN_PORTS = {22: "SSH", 3389: "RDP"}
RISKY_PORTS = {
    **ADMIN_PORTS, 21: "FTP", 23: "Telnet", 445: "SMB", 1433: "SQL Server", 2375: "Docker",
    3306: "MySQL", 5432: "PostgreSQL", 5601: "Kibana", 6379: "Redis", 9200: "Elasticsearch",
    27017: "MongoDB",
}


def assess(design: Design) -> dict:
    findings: list[dict] = []

    def report(severity, code, node, title, detail, control=None, fix=None):
        findings.append({"severity": severity, "code": code, "node": node.id, "title": title,
                         "detail": detail, "control": control, "fix": fix})

    for vpc in design.of("vpc"):
        if not vpc["flow_logs"]:
            report("medium", "flow-logs", vpc, f"{vpc.name} keeps no traffic record",
                   "Without flow logs you cannot investigate who connected to what.", "EC2.6",
                   fix("Turn on flow logs", (vpc, "flow_logs", True)))

    for node in [*design.of("ec2"), *design.of("alb"), *design.of("rds")]:
        check_open_rules(design, node, report)

    for ec2 in design.of("ec2"):
        if not ec2["imdsv2"]:
            report("high", "imdsv1", ec2, f"{ec2.name} allows metadata without a token",
                   "A request forgery bug in your app could leak the server's AWS credentials.",
                   "EC2.8", fix("Require IMDSv2", (ec2, "imdsv2", True)))
        if design.has_public_address(ec2):
            report("medium", "ec2-public", ec2, f"{ec2.name} is directly on the internet",
                   "Prefer private subnets with a load balancer in front, and Session Manager for access.",
                   "EC2.9")
        if not ec2["encrypted"]:
            report("medium", "ebs-plain", ec2, f"{ec2.name} has an unencrypted disk",
                   "Encryption at rest costs nothing extra.", "EC2.3",
                   fix("Encrypt volume", (ec2, "encrypted", True)))

    for alb in design.of("alb"):
        if not alb["https"]:
            report("low" if alb["internal"] else "high", "alb-http", alb,
                   f"{alb.name} serves plain HTTP",
                   "Passwords and session cookies travel unencrypted.", "ELB.1",
                   fix("Use HTTPS and redirect HTTP", (alb, "https", True), (alb, "http_redirect", True)))
        elif not alb["http_redirect"]:
            report("medium", "alb-redirect", alb, f"{alb.name} does not redirect HTTP to HTTPS",
                   "Visitors who type the plain address do not get an encrypted page.", "ELB.1",
                   fix("Redirect HTTP", (alb, "http_redirect", True)))
        if not alb["drop_invalid_headers"]:
            report("low", "alb-headers", alb, f"{alb.name} forwards malformed headers",
                   "Malformed headers are used in request smuggling attacks.", "ELB.4",
                   fix("Drop invalid headers", (alb, "drop_invalid_headers", True)))
        if not alb["deletion_protection"]:
            report("low", "alb-delete", alb, f"{alb.name} can be deleted by mistake",
                   "Deletion protection adds a deliberate extra step.", "ELB.6",
                   fix("Turn on protection", (alb, "deletion_protection", True)))

    for rds in design.of("rds"):
        if rds["publicly_accessible"]:
            report("high", "rds-public", rds, f"{rds.name} has a public address",
                   "A database should only be reachable from inside the VPC.", "RDS.2",
                   fix("Make private", (rds, "publicly_accessible", False)))
        if not rds["encrypted"]:
            report("high", "rds-plain", rds, f"{rds.name} is not encrypted at rest",
                   "This cannot be switched on later without a snapshot and restore.", "RDS.3",
                   fix("Encrypt storage", (rds, "encrypted", True)))
        if rds["backup_days"] < 7:
            none = rds["backup_days"] == 0
            report("high" if none else "low", "rds-backup", rds,
                   f"{rds.name} has {'no backups' if none else 'short backup retention'}",
                   "Seven days leaves time to notice bad data and restore.", "RDS.11",
                   fix("Keep 7 days", (rds, "backup_days", 7)))
        if not rds["multi_az"]:
            report("medium", "rds-single-az", rds, f"{rds.name} has no standby",
                   "A zone failure takes the database offline. A standby roughly doubles its cost.",
                   "RDS.5", fix("Add standby", (rds, "multi_az", True)))
        if not rds["deletion_protection"]:
            report("low", "rds-delete", rds, f"{rds.name} can be deleted by mistake",
                   "Deletion protection adds a deliberate extra step.", "RDS.8",
                   fix("Turn on protection", (rds, "deletion_protection", True)))
        wide = [r for r in rds["ingress"] if not is_world(r["source"])
                and (block := parse_cidr(r["source"])) and block.num_addresses > 256]
        if wide:
            report("low", "rds-wide", rds, f"{rds.name} trusts a whole address range",
                   f"{wide[0]['source']} covers more than the servers that need it. "
                   "Refer to their security group instead.")

    for s3 in design.of("s3"):
        if s3["public_read"] and not s3["block_public_access"]:
            report("critical", "s3-public", s3, f"Anyone can read {s3.name}",
                   "Every object in the bucket is public.", "S3.2",
                   fix("Block public access", (s3, "public_read", False), (s3, "block_public_access", True)))
        elif not s3["block_public_access"]:
            report("high", "s3-bpa", s3, f"{s3.name} could be made public",
                   "One wrong policy or ACL would expose it. Block Public Access prevents that.", "S3.8",
                   fix("Block public access", (s3, "block_public_access", True)))
        if not s3["tls_only"]:
            report("medium", "s3-tls", s3, f"{s3.name} accepts unencrypted requests",
                   "A bucket policy can refuse plain HTTP.", "S3.5",
                   fix("Require HTTPS", (s3, "tls_only", True)))
        if not s3["versioning"]:
            report("low", "s3-versioning", s3, f"{s3.name} keeps no old versions",
                   "Overwritten or deleted files cannot be recovered.", "S3.14",
                   fix("Turn on versioning", (s3, "versioning", True)))

    order = list(WEIGHTS)
    findings.sort(key=lambda f: order.index(f["severity"]))
    counts = {s: sum(f["severity"] == s for f in findings) for s in WEIGHTS}
    score = max(0, 100 - sum(WEIGHTS[s] * n for s, n in counts.items()))
    if counts["critical"]:
        score = min(score, 49)  # one critical hole outweighs any amount of tidiness
    resources = [n for n in design.nodes.values() if n.type != "internet"]
    return {
        "score": score if resources else None,
        "grade": next(g for limit, g in GRADES if score >= limit) if resources else None,
        "counts": counts, "findings": findings, "exposure": exposure(design),
    }


def ports_text(rule: dict) -> str:
    if (rule["from"], rule["to"]) == (0, 65535):
        return "every port"
    return f"port {rule['from']}" if rule["from"] == rule["to"] else f"ports {rule['from']}-{rule['to']}"


def check_open_rules(design: Design, node: Node, report) -> None:
    reachable = design.has_public_address(node)
    for rule in node["ingress"]:
        if not is_world(rule["source"]):
            continue
        risky = [name for port, name in RISKY_PORTS.items() if rule["from"] <= port <= rule["to"]]
        web = rule["from"] == rule["to"] and rule["from"] in (80, 443)
        remove = fix("Remove rule", (node, "ingress", [r for r in node["ingress"] if r is not rule]))
        where = ports_text(rule)
        if risky:
            many = len(risky) > 2
            names = "admin and database services" if many else " and ".join(risky)
            admin = rule["from"] == rule["to"] and rule["from"] in ADMIN_PORTS
            control = {22: "EC2.13", 3389: "EC2.14"}[rule["from"]] if admin else "EC2.19"
            title = f"{node.name} opens {where} to the whole internet"
            if reachable:
                report("critical", "open-risky", node, title,
                       f"Attackers scan for {names} constantly, and this resource is reachable.",
                       control, remove)
            else:
                report("medium", "open-risky", node, title,
                       f"Nothing routes to it today. One routing change would expose {names}.",
                       control, remove)
        elif not web:
            report("medium" if reachable else "low", "open-port", node,
                   f"{node.name} opens {where} to the whole internet",
                   "Limit it to the addresses or security groups that need it.", "EC2.18", remove)
        elif node.type == "ec2" and rule["from"] == 80 and reachable:
            report("medium", "ec2-http", node, f"{node.name} serves plain HTTP",
                   "Put a load balancer with HTTPS in front, so traffic is encrypted.")


def exposure(design: Design) -> list[dict]:
    """Shortest route an internet attacker could take to each resource.

    Follows security group rules, not drawn connections, because an attacker who
    controls one server can try everything that server is allowed to reach. A load
    balancer only forwards to its registered targets.
    """
    compute = [*design.of("alb"), *design.of("ec2"), *design.of("rds")]
    paths: dict[str, list[dict]] = {}
    queue: deque[Node] = deque()

    for node in compute:
        open_rules = [r for r in node["ingress"] if is_world(r["source"])]
        if open_rules and design.has_public_address(node):
            via = ", ".join(dict.fromkeys(map(ports_text, open_rules)))
            paths[node.id] = [{"node": node.id, "name": node.name, "via": via}]
            queue.append(node)

    while queue:
        source = queue.popleft()
        if source.type == "rds":
            continue
        for target in compute:
            if target.id in paths or design.vpc_of(source) is not design.vpc_of(target):
                continue
            if source.type == "alb":
                edges = [e for e in design.edges if (e.source, e.target) == (source.id, target.id)]
                port = next((p for e in edges for p in design.ports_for(e)
                             if design.allows(target, p, source)), None)
                via = f"port {port}" if port else None
            else:
                rule = next((r for r in target["ingress"] if design.rule_matches(r, source)), None)
                via = ports_text(rule) if rule else None
            if via:
                paths[target.id] = [*paths[source.id],
                                    {"node": target.id, "name": target.name, "via": via}]
                queue.append(target)

    return [
        {"node": key, "type": design.nodes[key].type, "hops": len(path), "path": path}
        for key, path in sorted(paths.items(), key=lambda item: len(item[1]))
    ]
