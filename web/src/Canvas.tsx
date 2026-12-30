import { useCallback, useEffect, useMemo, type DragEvent } from "react";
import {
  Background, BaseEdge, ConnectionMode, Controls, EdgeLabelRenderer, Handle, MarkerType, NodeResizer, Position, ReactFlow,
  getBezierPath, useReactFlow, type Edge, type EdgeProps, type Node, type NodeChangeset, type EdgeChangeset, type NodeProps,
} from "@xyflow/react";
import { TriangleAlert } from "lucide-react";
import { TYPES, canConnect, settings } from "./catalog";
import { absolute, find, isContainer, sizeOf } from "./design";
import { money } from "./format";
import { ICONS } from "./icons";
import { MIME } from "./Palette";
import { add, drop, link, move, remove, resize, select, useDesign, useStore } from "./store";
import type { Analysis, Design, DesignNode, NodeType } from "./types";

type Data = { node: DesignNode; detail: string; cost?: number; alert?: string; tone: string; lit: boolean; dim: boolean };
type FlowNode = Node<Data>;
type FlowEdge = Edge<{ label: string; blocked: boolean; lit: boolean }>;
const SIDES = [["t", Position.Top], ["r", Position.Right], ["b", Position.Bottom], ["l", Position.Left]] as const;

function detail(d: Design, node: DesignNode): string {
  const c = settings(node);
  const zones = () => [...new Set((c.subnets as string[]).map((id) => find(d, id)).filter((s) => !!s).map((s) => settings(s).az))].sort().join(" + ");
  switch (node.type) {
    case "vpc": return c.cidr as string;
    case "subnet": return `${c.cidr}  zone ${c.az}`;
    case "ec2": return `${c.count} × ${c.instance_type}`;
    case "rds": return `${c.instance_class}, ${zones() || "no zones"}`;
    case "alb": return `${c.https ? "HTTPS" : "HTTP"}, ${zones() || "no zones"}`;
    case "s3": return `${(c.storage_gb as number).toLocaleString("en-US")} GB`;
    default: return TYPES[node.type].blurb;
  }
}

function Handles() {
  return SIDES.map(([id, position]) => <Handle key={id} id={id} type="source" position={position} />);
}

function Leaf({ data, selected }: NodeProps<FlowNode>) {
  const Icon = ICONS[data.node.type];
  return (
    <div className={`leaf ${data.node.type}`} data-selected={selected} data-lit={data.lit} data-dim={data.dim}>
      <Handles />
      <Icon size={20} aria-hidden />
      <div><b>{data.node.name}</b><small>{data.detail}</small></div>
      {data.cost !== undefined && <span className="cost">{money(data.cost)}</span>}
      {data.alert && <span className="alert" title={data.alert}><TriangleAlert size={13} aria-label={data.alert} /></span>}
    </div>
  );
}

function Container({ id, data, selected }: NodeProps<FlowNode>) {
  const vpc = data.node.type === "vpc";
  return (
    <div className={`container ${data.tone}`} data-selected={selected} data-dim={data.dim}>
      <NodeResizer
        isVisible={selected} minWidth={vpc ? 320 : 200} minHeight={vpc ? 220 : 116}
        onResize={(_, p) => resize(id, { width: p.width, height: p.height }, { x: p.x, y: p.y })}
      />
      <header>
        <b>{data.node.name}</b><small>{data.detail}</small>
        {data.alert && <span className="alert" title={data.alert}><TriangleAlert size={13} aria-label={data.alert} /></span>}
      </header>
    </div>
  );
}

function Traffic({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data, markerEnd, selected }: EdgeProps<FlowEdge>) {
  const [path, x, y] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition });
  return (
    <>
      <BaseEdge path={path} markerEnd={markerEnd} className={`traffic${data!.blocked ? " blocked" : ""}${data!.lit ? " lit" : ""}${selected ? " selected" : ""}`} />
      {data!.label && (
        <EdgeLabelRenderer>
          <span className={`edge-label${data!.blocked ? " blocked" : ""}`} style={{ transform: `translate(-50%, -50%) translate(${x}px, ${y}px)` }}>{data!.label}</span>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

const nodeTypes = { leaf: Leaf, container: Container };
const edgeTypes = { traffic: Traffic };

function toNodes(d: Design, analysis: Analysis | null, selected: string | null, highlight: string[]): FlowNode[] {
  const depth = (n: DesignNode) => (n.type === "vpc" ? 0 : n.type === "subnet" ? 1 : 2);
  const errors = new Map(analysis?.network.filter((i) => i.level === "error" && i.node).map((i) => [i.node!, i.title]));
  const critical = new Map(analysis?.security.findings.filter((f) => f.severity === "critical").map((f) => [f.node, f.title]));
  return [...d.nodes].sort((a, b) => depth(a) - depth(b)).map((node) => {
    const size = sizeOf(node), lit = highlight.includes(node.id);
    return {
      id: node.id, type: isContainer(node.type) ? "container" : "leaf", position: node.position,
      ...(node.parent && { parentId: node.parent }), ...(node.type !== "ec2" && node.type !== "nat" && node.parent && { extent: "parent" as const }),
      ...size, measured: size, zIndex: depth(node) * 10, selected: node.id === selected,
      ariaLabel: `${TYPES[node.type].label} ${node.name}`,
      data: {
        node, detail: detail(d, node), cost: analysis?.cost.by_node[node.id], alert: errors.get(node.id) ?? critical.get(node.id),
        tone: node.type === "vpc" ? "vpc" : settings(node).public ? "public" : "private", lit,
        dim: highlight.length > 0 && !lit && !isContainer(node.type) && node.type !== "internet",
      },
    };
  });
}

function toEdges(d: Design, analysis: Analysis | null, selected: string | null, highlight: string[]): FlowEdge[] {
  const blocked = new Set(analysis?.network.filter((i) => i.edge && i.level !== "info").map((i) => i.edge));
  return d.edges.flatMap((edge) => {
    const a = find(d, edge.source), b = find(d, edge.target);
    if (!a || !b) return [];
    const from = absolute(d, a), to = absolute(d, b);
    const dx = to.x - from.x, dy = to.y - from.y;
    // Leave from the sides that face each other. Boxes are wide, so prefer vertical.
    const sideways = Math.abs(dx) > 190 && Math.abs(dy) < 70 || Math.abs(dx) > Math.abs(dy) * 2.2;
    const [out, into] = sideways ? (dx > 0 ? ["r", "l"] : ["l", "r"]) : dy > 0 ? ["b", "t"] : ["t", "b"];
    const c = settings(b);
    const port = b.type === "rds" ? (c.engine === "mysql" ? 3306 : 5432) : b.type === "alb" ? (c.https ? 443 : 80) : b.type === "ec2" ? edge.port ?? 80 : null;
    const at = highlight.indexOf(a.id), bad = blocked.has(edge.id);
    const lit = at >= 0 && highlight[at + 1] === b.id;
    return [{
      id: edge.id, source: edge.source, target: edge.target, sourceHandle: out, targetHandle: into, type: "traffic",
      selected: edge.id === selected, zIndex: 15, ariaLabel: `${a.name} to ${b.name}`,
      markerEnd: { type: MarkerType.ArrowClosed, color: bad ? "#c22f2f" : "#4d6675", width: 16, height: 16 },
      data: { label: bad ? `${port ?? ""} blocked`.trim() : port ? String(port) : "", blocked: bad, lit },
    }];
  });
}

export function Canvas() {
  const design = useDesign();
  const { analysis, selected, highlight } = useStore();
  const { screenToFlowPosition, fitView } = useReactFlow();
  const nodes = useMemo(() => toNodes(design, analysis, selected, highlight), [design, analysis, selected, highlight]);
  const edges = useMemo(() => toEdges(design, analysis, selected, highlight), [design, analysis, selected, highlight]);

  useEffect(() => { requestAnimationFrame(() => fitView({ padding: "28px", maxZoom: 1.1 })); }, [design.id, fitView]);

  const onNodesChange = useCallback((changes: NodeChangeset<FlowNode>) => {
    for (const change of changes) {
      if (change.type === "position" && change.position) move(change.id, change.position);
      if (change.type === "remove") remove(change.id);
      if (change.type === "select" && change.selected) select(change.id);
    }
  }, []);
  const onEdgesChange = useCallback((changes: EdgeChangeset<FlowEdge>) => {
    for (const change of changes) {
      if (change.type === "remove") remove(change.id);
      if (change.type === "select" && change.selected) select(change.id);
    }
  }, []);
  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    const type = event.dataTransfer.getData(MIME) as NodeType;
    if (Object.hasOwn(TYPES, type)) add(type, screenToFlowPosition({ x: event.clientX, y: event.clientY }));
  };

  return (
    <section className="canvas" aria-label="Architecture diagram" onDrop={onDrop} onDragOver={(e) => e.preventDefault()}>
      <ReactFlow
        nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} zIndexMode="manual"
        onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onNodeDragStop={(_, node) => drop(node.id)}
        onConnect={(c) => link(c.source, c.target)} connectionMode={ConnectionMode.Loose}
        isValidConnection={(c) => {
          const a = find(design, c.source), b = find(design, c.target);
          return !!a && !!b && a !== b && canConnect(a.type, b.type);
        }}
        onPaneClick={() => select(null)} multiSelectionKeyCode={null} selectionKeyCode={null}
        deleteKeyCode={["Delete", "Backspace"]} minZoom={0.2} maxZoom={2} connectionRadius={30}
      >
        <Background gap={20} size={1.4} color="#c5d2d8" />
        <Controls showInteractive={false} />
      </ReactFlow>
      {design.nodes.length === 0 && (
        <div className="empty">
          <h2>Start with a VPC</h2>
          <p>Then add subnets, servers and a database. Nothing you build here touches an AWS account.</p>
          <button className="primary" onClick={() => add("vpc")}>Add a VPC</button>
        </div>
      )}
    </section>
  );
}
