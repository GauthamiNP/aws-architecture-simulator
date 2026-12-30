import { expect, test } from "vitest";
import { TEMPLATES, TYPES } from "./catalog";
import { LEAF, absolute, addNode, connect, containerAt, find, nextCidr, readDesign, removeNode, settle, sizeOf } from "./design";
import type { Design, NodeType } from "./types";

const load = (id: string): Design => ({ id: "d", ...structuredClone(TEMPLATES.find((t) => t.id === id)!.design) });

test("a new subnet gets the first free /24", () => {
  const d = load("three-tier");
  expect(nextCidr(d, find(d, "vpc")!)).toBe("10.0.2.0/24");
});

test("a design can be built from nothing by clicking", () => {
  let d: Design = { id: "d", name: "x", region: "us-east-1", nodes: [], edges: [] };
  const ids: Partial<Record<NodeType, string>> = {};
  const parents: [NodeType, NodeType | null][] = [["vpc", null], ["subnet", "vpc"], ["subnet", "vpc"], ["alb", "vpc"], ["rds", "vpc"], ["ec2", "subnet"]];
  for (const [type, parent] of parents) [d, ids[type]] = addNode(d, type, parent ? ids[parent]! : null);
  [d, ids.internet] = addNode(d, "internet", null);
  expect(find(d, ids.internet)!.position.y).toBeLessThan(-LEAF.height);
  const lowest = Math.max(...d.nodes.filter((n) => n.type === "subnet").map((n) => n.position.y + sizeOf(n).height));
  expect(find(d, ids.rds)!.position.y).toBeGreaterThan(lowest);
  expect(find(d, ids.alb)!.config.subnets).toHaveLength(2);
  const subnets = d.nodes.filter((n) => n.type === "subnet");
  expect(new Set(subnets.map((s) => s.config.az)).size).toBe(2);
  expect(new Set(subnets.map((s) => s.config.cidr)).size).toBe(2);
});

test("removing a resource leaves no dangling references", () => {
  const d = removeNode(load("three-tier"), "pub-a");
  const text = JSON.stringify(d);
  expect(text).not.toContain('"pub-a"');
  expect(text).not.toContain('"nat-a"');
  expect(JSON.stringify(removeNode(load("three-tier"), "alb"))).not.toContain("sg:alb");
});

test("dragging a server into another subnet moves it there", () => {
  const d = load("three-tier");
  const server = find(d, "web-a")!, target = absolute(d, find(d, "app-b")!), from = absolute(d, find(d, "app-a")!);
  server.position = { x: target.x - from.x + 50, y: 50 };
  const moved = find(settle(d, "web-a"), "web-a")!;
  expect(moved.parent).toBe("app-b");
  server.position = { x: 5000, y: 5000 };
  const back = find(settle(d, "web-a"), "web-a")!;
  expect(back.parent).toBe("app-a");
  expect(back.position.x).toBeLessThan(270);
});

test("containers accept only what belongs in them", () => {
  const d = load("three-tier");
  const inside = absolute(d, find(d, "app-a")!);
  const at = { x: inside.x + 5, y: inside.y + 5 };
  expect(containerAt(d, "ec2", at)).toBe("app-a");
  expect(containerAt(d, "alb", at)).toBe("vpc");
  expect(containerAt(d, "ec2", { x: -900, y: -900 })).toBeUndefined();
  expect(containerAt(d, "s3", at)).toBeNull();
});

test("connections follow the catalog", () => {
  const d = load("three-tier");
  expect(connect(d, "db", "alb")).toMatch(/cannot send traffic/);
  expect(connect(d, "web-a", "assets")).toMatchObject({ edges: expect.any(Array) });
  expect(connect(d, "internet", "alb")).toMatch(/already/);
});

test("import accepts an export and rejects anything else", () => {
  const d = load("lean");
  expect(readDesign(JSON.stringify(d)).nodes).toEqual(d.nodes);
  for (const bad of ["{", "null", "[]", '{"name":"x"}', JSON.stringify({ ...d, nodes: [{ ...d.nodes[0], type: "constructor" }] }),
    JSON.stringify({ ...d, nodes: d.nodes.map((n) => (n.id === "web" ? { ...n, parent: "web" } : n)) })]) {
    expect(() => readDesign(bad)).toThrow();
  }
});

test("every template uses known settings", () => {
  for (const { design } of TEMPLATES) for (const n of design.nodes) {
    const known = TYPES[n.type].fields.map((f) => f.key);
    expect(known).toEqual(expect.arrayContaining(Object.keys(n.config)));
  }
});
