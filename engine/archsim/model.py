"""Design model: parses untrusted JSON into typed nodes and answers topology questions."""

from __future__ import annotations

import ipaddress
import json
import math
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path

DATA = Path(__file__).parent / "data"
CATALOG = json.loads((DATA / "catalog.json").read_text(encoding="utf-8"))
PRICING = json.loads((DATA / "pricing.json").read_text(encoding="utf-8"))
DB_PORTS = {"postgres": 5432, "mysql": 3306}
MAX_NODES = 300


class DesignError(ValueError):
    """The submitted design is malformed (as opposed to merely misconfigured)."""


@dataclass
class Node:
    id: str
    type: str
    name: str
    parent: str | None
    config: dict

    def __getitem__(self, key: str):
        return self.config[key]


@dataclass
class Edge:
    id: str
    source: str
    target: str
    port: int | None = None


@dataclass
class Design:
    name: str
    region: str
    nodes: dict[str, Node]
    edges: list[Edge] = field(default_factory=list)

    # --- topology -------------------------------------------------------
    def of(self, kind: str) -> list[Node]:
        return [n for n in self.nodes.values() if n.type == kind]

    def children(self, parent: Node, kind: str) -> list[Node]:
        return [n for n in self.of(kind) if n.parent == parent.id]

    def vpc_of(self, node: Node) -> Node | None:
        while node and node.type != "vpc":
            node = self.nodes.get(node.parent or "")
        return node

    def subnets_of(self, node: Node) -> list[Node]:
        """Subnets a resource lives in: its parent, or the ones it selects."""
        ids = node["subnets"] if node.type in ("alb", "rds") else [node.parent]
        found = (self.nodes.get(i or "") for i in ids)
        return [n for n in found if n and n.type == "subnet"]

    def is_public(self, subnet: Node) -> bool:
        vpc = self.vpc_of(subnet)
        return bool(subnet["public"] and vpc and vpc["internet_gateway"])

    def nat_for(self, subnet: Node) -> Node | None:
        """The NAT gateway this subnet can really use, or None."""
        nat = self.nodes.get(subnet["nat"])
        if subnet["public"] or not nat or nat.type != "nat":
            return None
        home = self.nodes.get(nat.parent or "")
        same_vpc = home and self.vpc_of(home) is self.vpc_of(subnet)
        return nat if same_vpc and self.is_public(home) else None

    def has_public_address(self, node: Node) -> bool:
        """True when internet traffic can be routed to this resource."""
        subnets = self.subnets_of(node)
        if not subnets:
            return False
        if node.type == "ec2":
            return node["public_ip"] and self.is_public(subnets[0])
        if node.type == "alb":
            return not node["internal"] and any(map(self.is_public, subnets))
        if node.type == "rds":
            return node["publicly_accessible"] and any(map(self.is_public, subnets))
        return False

    def ports_for(self, edge: Edge) -> list[int]:
        """Ports that a connection needs open on its target."""
        target = self.nodes[edge.target]
        if target.type == "rds":
            return [DB_PORTS[target["engine"]]]
        if target.type == "alb":
            return [443 if target["https"] else 80]
        if target.type == "ec2":
            return [edge.port or 80]
        return []

    def allows(self, target: Node, port: int, source: Node) -> bool:
        """Does the target's security group admit the source on this port?"""
        return any(
            r["from"] <= port <= r["to"] and self.rule_matches(r, source)
            for r in target["ingress"]
        )

    def rule_matches(self, rule: dict, source: Node) -> bool:
        if source.type == "internet":
            return is_world(rule["source"])
        if rule["source"] == f"sg:{source.id}":
            return True
        block = parse_cidr(rule["source"])
        ranges = [parse_cidr(s["cidr"]) for s in self.subnets_of(source)]
        return bool(block and ranges and all(r and r.subnet_of(block) for r in ranges))


def parse_cidr(text: str) -> ipaddress.IPv4Network | None:
    try:
        return ipaddress.IPv4Network(text) if "/" in text else None
    except ValueError:
        return None


def is_world(source: str) -> bool:
    """Open to the internet at large. Splitting 0.0.0.0/0 into halves does not hide it."""
    block = parse_cidr(source)
    return bool(block and block.prefixlen < 8)


# --- parsing ------------------------------------------------------------
def _text(value, what: str, limit: int = 80) -> str:
    if not isinstance(value, str) or len(value) > limit:
        raise DesignError(f"{what} must be text of at most {limit} characters")
    return value


def _number(value, spec: dict, what: str):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise DesignError(f"{what} must be a number")
    if not spec["min"] <= value <= spec["max"]:
        raise DesignError(f"{what} must be between {spec['min']} and {spec['max']}")
    if spec["type"] == "int":
        if value != int(value):
            raise DesignError(f"{what} must be a whole number")
        return int(value)
    return value


def _rules(value, what: str) -> list[dict]:
    if not isinstance(value, list) or len(value) > 60:
        raise DesignError(f"{what} must be a list of at most 60 rules")
    port = {"type": "int", "min": 0, "max": 65535}
    rules = []
    for item in value:
        if not isinstance(item, dict):
            raise DesignError(f"{what} contains an invalid rule")
        start = _number(item.get("from"), port, f"{what} port")
        end = _number(item.get("to"), port, f"{what} port")
        if end < start:
            raise DesignError(f"{what}: port range {start}-{end} is backwards")
        rules.append({"from": start, "to": end, "source": _text(item.get("source"), f"{what} source")})
    return rules


def options_for(spec: dict, region: str) -> list[str]:
    options = spec["options"]
    return list(PRICING["regions"][region][options]) if isinstance(options, str) else options


def _field(value, spec: dict, region: str, what: str):
    what = f"{what}: {spec['label']}"
    kind = spec["type"]
    if kind == "bool":
        if not isinstance(value, bool):
            raise DesignError(f"{what} must be true or false")
        return value
    if kind in ("int", "number"):
        return _number(value, spec, what)
    if kind == "select":
        if value not in options_for(spec, region):
            raise DesignError(f"{what} has an unsupported value")
        return value
    if kind == "nodes":
        if not isinstance(value, list) or len(value) > MAX_NODES:
            raise DesignError(f"{what} must be a list")
        return list(dict.fromkeys(_text(v, what) for v in value))
    if kind == "rules":
        return _rules(value, what)
    return _text(value, what)  # cidr, node


def parse(raw: dict) -> Design:
    if not isinstance(raw, dict):
        raise DesignError("A design must be a JSON object")
    region = raw.get("region")
    if region not in CATALOG["regions"]:
        raise DesignError("Unknown region")
    raw_nodes, raw_edges = raw.get("nodes"), raw.get("edges", [])
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise DesignError("A design needs a list of nodes and a list of edges")
    if len(raw_nodes) > MAX_NODES or len(raw_edges) > MAX_NODES * 4:
        raise DesignError("The design is too large")

    nodes: dict[str, Node] = {}
    for item in raw_nodes:
        if not isinstance(item, dict) or item.get("type") not in CATALOG["types"]:
            raise DesignError("The design contains an unknown resource type")
        kind = item["type"]
        node_id = _text(item.get("id"), "Resource id")
        if not node_id or node_id in nodes:
            raise DesignError("Resource ids must be unique")
        name = _text(item.get("name"), "Resource name").strip() or CATALOG["types"][kind]["label"]
        given = item.get("config", {})
        if not isinstance(given, dict):
            raise DesignError(f"{name}: settings must be an object")
        config = {
            spec["key"]: _field(given[spec["key"]], spec, region, name)
            if spec["key"] in given else deepcopy(spec["default"])
            for spec in CATALOG["types"][kind]["fields"]
        }
        nodes[node_id] = Node(node_id, kind, name, item.get("parent"), config)

    for node in nodes.values():
        parent = nodes.get(node.parent) if isinstance(node.parent, str) else None
        if node.parent is not None and parent is None:
            raise DesignError(f"{node.name} is inside a resource that does not exist")
        if (parent.type if parent else None) not in CATALOG["types"][node.type]["parents"]:
            raise DesignError(f"{node.name} is not in a valid container")

    edges, seen = [], set()
    port = {"type": "int", "min": 1, "max": 65535}
    for item in raw_edges:
        if not isinstance(item, dict):
            raise DesignError("The design contains an invalid connection")
        source, target = item.get("source"), item.get("target")
        if not isinstance(source, str) or not isinstance(target, str) \
                or source not in nodes or target not in nodes:
            raise DesignError("A connection points to a resource that does not exist")
        if [nodes[source].type, nodes[target].type] not in CATALOG["connections"]:
            raise DesignError(f"{nodes[source].name} cannot connect to {nodes[target].name}")
        number = item.get("port")
        if number is not None:
            number = _number(number, port, "Connection port")
        if (source, target, number) in seen:
            continue
        seen.add((source, target, number))
        edges.append(Edge(_text(item.get("id"), "Connection id"), source, target, number))

    return Design(_text(raw.get("name"), "Design name").strip() or "Untitled", region, nodes, edges)
