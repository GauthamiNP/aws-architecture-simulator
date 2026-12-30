import catalogJson from "../../engine/archsim/data/catalog.json";
import pricing from "../../engine/archsim/data/pricing.json";
import templatesJson from "../../engine/archsim/data/templates.json";
import type { Design, DesignNode, Field, NodeType, Value } from "./types";

type TypeInfo = { label: string; blurb: string; parents: (NodeType | null)[]; fields: Field[] };

export const TYPES = catalogJson.types as unknown as Record<NodeType, TypeInfo>;
export const CONNECTIONS = catalogJson.connections as [NodeType, NodeType][];
export const REGIONS = catalogJson.regions.map((id) => ({
  id, label: pricing.regions[id as keyof typeof pricing.regions].label,
}));
export const TEMPLATES = templatesJson as unknown as { id: string; blurb: string; design: Omit<Design, "id"> }[];

export const defaults = (type: NodeType): Record<string, Value> =>
  Object.fromEntries(TYPES[type].fields.map((f) => [f.key, structuredClone(f.default)]));

/** Settings with defaults filled in, for display. The engine does the same on its side. */
export const settings = (node: DesignNode) => ({ ...defaults(node.type), ...node.config });

export const canConnect = (from: NodeType, to: NodeType) =>
  CONNECTIONS.some(([a, b]) => a === from && b === to);

type Machine = { vcpu: number; memory_gib: number };

export function options(field: Field, region: string): { value: string; label: string }[] {
  if (Array.isArray(field.options)) {
    const names: Record<string, string> = { postgres: "PostgreSQL", mysql: "MySQL" };
    return field.options.map((value) => ({ value, label: names[value] ?? (field.key === "az" ? `${region}${value}` : value) }));
  }
  const table = pricing.regions[region as keyof typeof pricing.regions][field.options!] as Record<string, Machine>;
  return Object.entries(table).map(([value, m]) => ({ value, label: `${value} (${m.vcpu} vCPU, ${m.memory_gib} GiB)` }));
}
