// Pure functions over a design. The store wraps these with undo and persistence.
import { TYPES, canConnect, defaults, settings } from "./catalog";
import type { Design, DesignNode, Fix, NodeType, Point, Rule, Size } from "./types";

export const LEAF: Size = { width: 170, height: 58 };
const CONTAINER: Partial<Record<NodeType, Size>> = {
  vpc: { width: 628, height: 460 }, subnet: { width: 270, height: 150 },
};
export const isContainer = (type: NodeType) => type in CONTAINER;
export const sizeOf = (n: DesignNode): Size => (isContainer(n.type) ? n.size ?? CONTAINER[n.type]! : LEAF);
export const newId = () => crypto.randomUUID().slice(0, 8);

export const find = (d: Design, id: string | null | undefined) => d.nodes.find((n) => n.id === id);

export function absolute(d: Design, node: DesignNode): Point {
  let { x, y } = node.position;
  for (let p = find(d, node.parent); p; p = find(d, p.parent)) { x += p.position.x; y += p.position.y; }
  return { x, y };
}

export function vpcOf(d: Design, node: DesignNode | undefined): DesignNode | undefined {
  while (node && node.type !== "vpc") node = find(d, node.parent);
  return node;
}

/** Deepest container under a point that may hold this type. undefined means there is none. */
export function containerAt(d: Design, type: NodeType, at: Point): string | null | undefined {
  const inside = d.nodes.filter((n) => {
    const { x, y } = absolute(d, n), s = sizeOf(n);
    return TYPES[type].parents.includes(n.type) && at.x >= x && at.x <= x + s.width && at.y >= y && at.y <= y + s.height;
  });
  if (inside.length) return inside.at(-1)!.id;
  return TYPES[type].parents.includes(null) ? null : undefined;
}

const toNumber = (ip: string) => ip.split(".").reduce((n, part) => n * 256 + Number(part), 0);
const toIp = (n: number) => [24, 16, 8, 0].map((shift) => Math.floor(n / 2 ** shift) % 256).join(".");

function range(cidr: string): [number, number] | null {
  const m = /^(\d{1,3}(?:\.\d{1,3}){3})\/(\d{1,2})$/.exec(cidr);
  if (!m || Number(m[2]) > 32) return null;
  const start = toNumber(m[1]);
  return [start, start + 2 ** (32 - Number(m[2]))];
}

/** First free /24 in the VPC, so a new subnet is valid from the start. */
export function nextCidr(d: Design, vpc: DesignNode): string {
  const block = range(settings(vpc).cidr as string);
  if (!block) return "10.0.0.0/24";
  const taken = d.nodes.filter((n) => n.parent === vpc.id && n.type === "subnet")
    .map((n) => range(settings(n).cidr as string)).filter((r) => r !== null);
  for (let start = block[0]; start + 256 <= block[1]; start += 256) {
    if (!taken.some(([a, b]) => start < b && a < start + 256)) return `${toIp(start)}/24`;
  }
  return `${toIp(block[0])}/24`;
}

const overlaps = (a: Point & Size, b: Point & Size) =>
  a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

function freeSpot(d: Design, type: NodeType, parent: DesignNode | undefined): Point {
  const size = CONTAINER[type] ?? LEAF;
  // Load balancers and databases sit on top of subnets, so only peers of a kind block a spot.
  const taken = d.nodes.filter((n) => n.parent === (parent?.id ?? null) && isContainer(n.type) === isContainer(type))
    .map((n) => ({ ...n.position, ...sizeOf(n) }));
  const width = parent ? sizeOf(parent).width : 1400;
  const bottom = Math.max(0, ...d.nodes.filter((n) => n.parent === parent?.id && n.type === "subnet").map((n) => n.position.y + sizeOf(n).height));
  if (!parent && !isContainer(type)) {
    // Outside the VPCs: users above, buckets to the right.
    const vpcs = d.nodes.filter((n) => n.type === "vpc");
    const right = Math.max(0, ...vpcs.map((n) => n.position.x + sizeOf(n).width));
    const spot = type === "internet"
      ? { x: vpcs.length ? vpcs[0].position.x + (sizeOf(vpcs[0]).width - LEAF.width) / 2 : 0, y: Math.min(0, ...vpcs.map((n) => n.position.y)) - 120 }
      : { x: right + 72, y: 120 };
    while (taken.some((t) => overlaps({ ...spot, ...LEAF }, t))) spot.y += type === "internet" ? -72 : 72;
    return spot;
  }
  const left = parent ? (type === "alb" || type === "rds" ? (width - size.width) / 2 : type === "subnet" ? 24 : 14) : 0;
  const top = parent ? (type === "subnet" ? 108 : type === "rds" ? Math.max(320, bottom + 22) : type === "alb" ? 36 : 44) : 0;
  for (let y = top; ; y += size.height + 14) {
    for (let x = left; x === left || x + size.width <= width; x += size.width + 40) {
      if (!taken.some((t) => overlaps({ x, y, ...size }, t))) return { x, y };
    }
  }
}

const PREFIX: Record<NodeType, string> = {
  internet: "Internet", vpc: "vpc", subnet: "subnet", nat: "nat", alb: "alb", ec2: "servers", rds: "database", s3: "bucket",
};

function freshName(d: Design, type: NodeType): string {
  const used = new Set(d.nodes.map((n) => n.name));
  if (type === "internet") return PREFIX.internet;
  for (let i = 1; ; i++) if (!used.has(`${PREFIX[type]}-${i}`)) return `${PREFIX[type]}-${i}`;
}

/** Subnets in different zones, public ones first for a load balancer, private first for a database. */
function pickSubnets(d: Design, vpc: DesignNode, wantPublic: boolean): string[] {
  const all = d.nodes.filter((n) => n.type === "subnet" && n.parent === vpc.id);
  const suited = all.filter((n) => settings(n).public === wantPublic);
  const chosen = new Map<string, string>();
  for (const n of suited.length > 1 ? suited : all) {
    const zone = settings(n).az as string;
    if (!chosen.has(zone)) chosen.set(zone, n.id);
  }
  return [...chosen.values()].slice(0, 2);
}

export function addNode(d: Design, type: NodeType, parentId: string | null, at?: Point): [Design, string] {
  const parent = find(d, parentId);
  const config = defaults(type);
  const siblings = d.nodes.filter((n) => n.parent === parentId && n.type === type);
  if (type === "subnet" && parent) {
    config.cidr = nextCidr(d, parent);
    config.az = "abc"[siblings.length % 2];
    config.public = siblings.length < 2;
  }
  if (type === "vpc") config.cidr = `10.${Math.min(siblings.length, 255)}.0.0/16`;
  if (parent && type === "alb") config.subnets = pickSubnets(d, parent, true);
  if (parent && type === "rds") config.subnets = pickSubnets(d, parent, false);

  const size = CONTAINER[type];
  const spot = at && parent ? clamp(at, size ?? LEAF, sizeOf(parent)) : at ?? freeSpot(d, type, parent);
  const node: DesignNode = {
    id: newId(), type, name: freshName(d, type), parent: parentId, position: spot, ...(size && { size }), config,
  };
  // Grow the containers when a clicked-in resource does not fit.
  let nodes = d.nodes, child = node;
  for (let p = parent; p; p = find(d, p.parent)) {
    const own = sizeOf(p), inner = sizeOf(child);
    const grown = {
      width: Math.max(own.width, child.position.x + inner.width + 14),
      height: Math.max(own.height, child.position.y + inner.height + 14),
    };
    const next = { ...p, size: grown };
    if (grown.width !== own.width || grown.height !== own.height) nodes = nodes.map((n) => (n.id === next.id ? next : n));
    child = next;
  }
  return [{ ...d, nodes: [...nodes, node] }, node.id];
}

export const clamp = (p: Point, size: Size, within: Size): Point => ({
  x: Math.max(8, Math.min(p.x, within.width - size.width - 8)),
  y: Math.max(30, Math.min(p.y, within.height - size.height - 8)),
});

/** Remove a resource, everything inside it, and every reference to any of them. */
export function removeNode(d: Design, id: string): Design {
  const gone = new Set([id]);
  for (let before = 0; before !== gone.size;) {
    before = gone.size;
    for (const n of d.nodes) if (n.parent && gone.has(n.parent)) gone.add(n.id);
  }
  return {
    ...d,
    edges: d.edges.filter((e) => !gone.has(e.source) && !gone.has(e.target)),
    nodes: d.nodes.filter((n) => !gone.has(n.id)).map((n) => {
      const config = { ...n.config };
      if (typeof config.nat === "string" && gone.has(config.nat)) config.nat = "";
      if (Array.isArray(config.subnets)) config.subnets = (config.subnets as string[]).filter((s) => !gone.has(s));
      if (Array.isArray(config.ingress)) {
        config.ingress = (config.ingress as Rule[]).filter((r) => !(r.source.startsWith("sg:") && gone.has(r.source.slice(3))));
      }
      return { ...n, config };
    }),
  };
}

export function connect(d: Design, source: string, target: string): Design | string {
  const a = find(d, source), b = find(d, target);
  if (!a || !b || a === b) return "Connect two different resources.";
  if (!canConnect(a.type, b.type)) return `${TYPES[a.type].label} cannot send traffic to ${TYPES[b.type].label}.`;
  if (d.edges.some((e) => e.source === source && e.target === target)) return "These are already connected.";
  return { ...d, edges: [...d.edges, { id: newId(), source, target, ...(b.type === "ec2" && { port: 80 }) }] };
}

/** Where a dragged resource ends up: a new container, or back inside its old one. */
export function settle(d: Design, id: string): Design {
  const node = find(d, id);
  if (!node?.parent) return d;
  const at = absolute(d, node), size = sizeOf(node);
  const found = containerAt(d, node.type, { x: at.x + size.width / 2, y: at.y + size.height / 2 });
  // Moving a subnet between VPCs would invalidate its addresses, so only leaves change home.
  const home = find(d, node.type === "subnet" || !found ? node.parent : found)!;
  const origin = absolute(d, home);
  const position = clamp({ x: at.x - origin.x, y: at.y - origin.y }, size, sizeOf(home));
  return { ...d, nodes: d.nodes.map((n) => (n.id === id ? { ...n, parent: home.id, position } : n)) };
}

export const applyFix = (d: Design, fix: Fix): Design => ({
  ...d,
  nodes: d.nodes.map((n) => {
    const changes = fix.set.filter((s) => s.node === n.id).map((s) => [s.key, s.value]);
    return changes.length ? { ...n, config: { ...n.config, ...Object.fromEntries(changes) } } : n;
  }),
});

/** Check the shape of an imported file. The engine then checks the values. */
export function readDesign(text: string): Design {
  let raw: unknown;
  try { raw = JSON.parse(text); } catch { throw new Error("This file is not valid JSON."); }
  const d = raw as Partial<Design> | null;
  const point = (p: unknown) => Number.isFinite((p as Point)?.x) && Number.isFinite((p as Point)?.y);
  const ok = d && typeof d.name === "string" && typeof d.region === "string" && Array.isArray(d.nodes) && Array.isArray(d.edges)
    && d.nodes.every((n) => n && typeof n.id === "string" && typeof n.name === "string" && Object.hasOwn(TYPES, n.type)
      && (n.parent === null || d.nodes!.some((p) => p.id === n.parent && isContainer(p.type) && p.id !== n.id))
      && TYPES[n.type].parents.includes(n.parent === null ? null : d.nodes!.find((p) => p.id === n.parent)!.type)
      && point(n.position) && typeof n.config === "object" && n.config !== null
      && (!n.size || (n.size.width > 0 && n.size.height > 0)))
    && d.edges.every((e) => e && typeof e.id === "string" && typeof e.source === "string" && typeof e.target === "string");
  if (!ok) throw new Error("This file is not a design exported from this simulator.");
  return { id: newId(), name: d.name!, region: d.region!, nodes: d.nodes!, edges: d.edges! };
}
