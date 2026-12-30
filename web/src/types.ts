export type NodeType = "internet" | "vpc" | "subnet" | "nat" | "alb" | "ec2" | "rds" | "s3";
export type Rule = { from: number; to: number; source: string };
export type Value = string | number | boolean | string[] | Rule[];
export type Point = { x: number; y: number };
export type Size = { width: number; height: number };

export type DesignNode = {
  id: string;
  type: NodeType;
  name: string;
  parent: string | null;
  position: Point;
  size?: Size;
  config: Record<string, Value>;
};
export type DesignEdge = { id: string; source: string; target: string; port?: number };
export type Design = { id: string; name: string; region: string; nodes: DesignNode[]; edges: DesignEdge[] };

export type Field = {
  key: string;
  label: string;
  type: "bool" | "int" | "number" | "select" | "cidr" | "node" | "nodes" | "rules";
  default: Value;
  options?: string[] | "ec2" | "rds";
  of?: NodeType;
  unit?: string;
  min?: number;
  max?: number;
  help?: string;
  when?: Record<string, Value>;
};

export type Fix = { label: string; set: { node: string; key: string; value: Value }[] };
export type Severity = "critical" | "high" | "medium" | "low";
export type Finding = {
  severity: Severity; code: string; node: string; title: string; detail: string;
  control: string | null; fix: Fix | null;
};
export type Issue = {
  level: "error" | "warning" | "info"; code: string; node: string | null; edge: string | null;
  title: string; detail: string; fix: Fix | null;
};
export type Hop = { node: string; name: string; via: string };
export type Exposure = { node: string; type: NodeType; hops: number; path: Hop[] };
export type Categories = Record<string, number>;
export type Analysis = {
  cost: {
    monthly: number; yearly: number; categories: Categories; by_node: Record<string, number>;
    items: { node: string | null; name: string; category: string; label: string; quantity: number; unit: string; rate: number; monthly: number }[];
    tips: { node: string; saving: number; title: string; detail: string; fix: Fix | null }[];
    not_included: string[];
    pricing: { retrieved: string; published: Record<string, string>; region: string; source: string };
  };
  network: Issue[];
  security: {
    score: number | null; grade: string | null; counts: Record<Severity, number>;
    findings: Finding[]; exposure: Exposure[];
  };
};
export type Summary = {
  name: string; region: string; monthly: number; categories: Categories; score: number | null;
  grade: string | null; counts: Record<Severity, number>; network_errors: number; exposed: number;
  compute_zones: number; database_standby: boolean | null; resources: Record<string, number>;
};
export type Comparison = {
  a: Summary; b: Summary; monthly_delta: number;
  findings: { code: string; severity: Severity; a: { title: string; severity: Severity }[]; b: { title: string; severity: Severity }[] }[];
};
export type Validation = { available: boolean; valid: boolean; messages: string[] };
