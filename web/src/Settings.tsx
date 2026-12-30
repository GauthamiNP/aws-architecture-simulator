import { useEffect, useState } from "react";
import { Plus, Trash2, X } from "lucide-react";
import { TYPES, options, settings } from "./catalog";
import { find, vpcOf } from "./design";
import { configure, remove, rename, setPort, useDesign } from "./store";
import type { Design, DesignNode, Field, Rule, Value } from "./types";

/** Keeps half-typed numbers local and only stores values the engine will accept. */
function NumberInput({ value, min, max, whole, onChange, label, id }: {
  value: number; min: number; max: number; whole: boolean; onChange: (n: number) => void; label?: string; id?: string;
}) {
  const [text, setText] = useState(String(value));
  const [last, setLast] = useState(value);
  if (value !== last) { setLast(value); setText(String(value)); }
  const parsed = Number(text);
  const valid = text.trim() !== "" && Number.isFinite(parsed) && parsed >= min && parsed <= max && (!whole || Number.isInteger(parsed));
  return (
    <>
      <input
        id={id} aria-label={label} inputMode={whole ? "numeric" : "decimal"} value={text} aria-invalid={!valid}
        onChange={(e) => {
          setText(e.target.value);
          const n = Number(e.target.value);
          if (e.target.value.trim() !== "" && Number.isFinite(n) && n >= min && n <= max && (!whole || Number.isInteger(n))) { setLast(n); onChange(n); }
        }}
        onBlur={() => setText(String(value))}
      />
      {!valid && <small className="invalid">{whole ? "A whole number" : "A number"} from {min.toLocaleString("en-US")} to {max.toLocaleString("en-US")}</small>}
    </>
  );
}

const PRESETS: [string, number, number][] = [["HTTP", 80, 80], ["HTTPS", 443, 443], ["App", 8080, 8080], ["SSH", 22, 22], ["PostgreSQL", 5432, 5432], ["MySQL", 3306, 3306]];

function Rules({ design, node, rules, onChange }: { design: Design; node: DesignNode; rules: Rule[]; onChange: (rules: Rule[]) => void }) {
  const vpc = vpcOf(design, node);
  const peers = design.nodes.filter((n) => ["ec2", "alb", "rds"].includes(n.type) && vpcOf(design, n) === vpc);
  const update = (index: number, change: Partial<Rule>) => onChange(rules.map((r, i) => (i === index ? { ...r, ...change } : r)));
  return (
    <div className="rules">
      {rules.length === 0 && <p className="quiet">No inbound rules, so nothing can connect.</p>}
      {rules.map((rule, index) => {
        const group = rule.source.startsWith("sg:");
        const kind = rule.source === "0.0.0.0/0" ? "world" : group ? rule.source : "cidr";
        return (
          <div className="rule" key={index} role="group" aria-label={`Rule ${index + 1}`}>
            <label>Port<NumberInput value={rule.from} min={0} max={rule.to === rule.from ? 65535 : rule.to} whole
              onChange={(n) => update(index, rule.from === rule.to ? { from: n, to: n } : { from: n })} /></label>
            <label>to<NumberInput value={rule.to} min={rule.from} max={65535} whole onChange={(n) => update(index, { to: n })} /></label>
            <label className="source">From
              <select value={kind} onChange={(e) => update(index, { source: { world: "0.0.0.0/0", cidr: "10.0.0.0/16" }[e.target.value] ?? e.target.value })}>
                <option value="world">Anywhere</option>
                <option value="cidr">Address range</option>
                {peers.map((p) => <option key={p.id} value={`sg:${p.id}`}>{p.id === node.id ? "Itself" : p.name}</option>)}
                {group && !peers.some((p) => `sg:${p.id}` === rule.source) && <option value={rule.source}>Missing group</option>}
              </select>
            </label>
            <button className="icon-button" aria-label={`Remove rule ${index + 1}`} onClick={() => onChange(rules.filter((_, i) => i !== index))}><X size={15} aria-hidden /></button>
            {kind === "cidr" && <input className="mono wide" aria-label="Address range" value={rule.source} maxLength={18} onChange={(e) => update(index, { source: e.target.value })} />}
          </div>
        );
      })}
      <label className="add-rule"><Plus size={15} aria-hidden />
        <select value="" aria-label="Add inbound rule" onChange={(e) => {
          const [, from, to] = PRESETS[Number(e.target.value)];
          onChange([...rules, { from, to, source: "10.0.0.0/16" }]);
        }}>
          <option value="" disabled>Add a rule</option>
          {PRESETS.map(([name, port], i) => <option key={name} value={i}>{name} ({port})</option>)}
        </select>
      </label>
    </div>
  );
}

function FieldRow({ design, node, field, value }: { design: Design; node: DesignNode; field: Field; value: Value }) {
  const id = `field-${node.id}-${field.key}`;
  const set = (next: Value) => configure(node.id, field.key, next);
  const vpc = vpcOf(design, node);
  const candidates = field.of ? design.nodes.filter((n) => n.type === field.of && vpcOf(design, n) === vpc) : [];
  const help = field.help && <small id={`${id}-help`}>{field.help}</small>;

  if (field.type === "bool") {
    return (
      <div className="field check">
        <label htmlFor={id}><input id={id} type="checkbox" checked={value as boolean} aria-describedby={help ? `${id}-help` : undefined} onChange={(e) => set(e.target.checked)} />{field.label}</label>
        {help}
      </div>
    );
  }
  if (field.type === "nodes" || field.type === "rules") {
    const chosen = value as string[];
    return (
      <fieldset className="field">
        <legend>{field.label}</legend>
        {field.type === "rules" ? <Rules design={design} node={node} rules={value as Rule[]} onChange={set} /> : (
          <div className="picks">
            {candidates.length === 0 && <p className="quiet">This VPC has no subnets yet.</p>}
            {candidates.map((n) => (
              <label key={n.id}>
                <input type="checkbox" checked={chosen.includes(n.id)} onChange={(e) => set(e.target.checked ? [...chosen, n.id] : chosen.filter((c) => c !== n.id))} />
                {n.name}<small>zone {settings(n).az as string}, {settings(n).public ? "public" : "private"}</small>
              </label>
            ))}
          </div>
        )}
        {help}
      </fieldset>
    );
  }
  return (
    <div className="field">
      <label htmlFor={id}>{field.label}{field.unit && <span className="unit">{field.unit}</span>}</label>
      {field.type === "select" && (
        <select id={id} value={value as string} onChange={(e) => set(e.target.value)}>
          {options(field, design.region).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      )}
      {field.type === "node" && (
        <select id={id} value={value as string} onChange={(e) => set(e.target.value)}>
          <option value="">None</option>
          {candidates.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}
        </select>
      )}
      {field.type === "cidr" && <input id={id} className="mono" value={value as string} maxLength={18} spellCheck={false} onChange={(e) => set(e.target.value)} />}
      {(field.type === "int" || field.type === "number") && (
        <NumberInput id={id} value={value as number} min={field.min!} max={field.max!} whole={field.type === "int"} onChange={set} />
      )}
      {help}
    </div>
  );
}

export function Settings({ id }: { id: string | null }) {
  const design = useDesign();
  const node = find(design, id);
  const edge = design.edges.find((e) => e.id === id);
  const [armed, setArmed] = useState(false);
  useEffect(() => setArmed(false), [id]);

  if (edge) {
    const a = find(design, edge.source)!, b = find(design, edge.target)!;
    return (
      <div className="settings">
        <h2>{a.name} to {b.name}</h2>
        <p className="quiet">This line states that {a.name} needs to reach {b.name}. The network check tests whether routes and security groups allow it.</p>
        {b.type === "ec2" && (
          <div className="field"><label htmlFor="edge-port">Port on {b.name}</label>
            <NumberInput id="edge-port" value={edge.port ?? 80} min={1} max={65535} whole onChange={(n) => setPort(edge.id, n)} /></div>
        )}
        <button className="danger" onClick={() => remove(edge.id)}><Trash2 size={15} aria-hidden />Remove connection</button>
      </div>
    );
  }
  if (!node) return <p className="quiet pad">Select a resource or a connection on the canvas to change it.</p>;

  const values = settings(node);
  const inside = design.nodes.some((n) => n.parent === node.id);
  return (
    <div className="settings" key={node.id}>
      <h2>{TYPES[node.type].label}</h2>
      <div className="field"><label htmlFor="node-name">Name</label>
        <input id="node-name" value={node.name} maxLength={80} onChange={(e) => rename(node.id, e.target.value)} /></div>
      {TYPES[node.type].fields
        .filter((f) => Object.entries(f.when ?? {}).every(([key, wanted]) => values[key] === wanted))
        .map((f) => <FieldRow key={f.key} design={design} node={node} field={f} value={values[f.key]} />)}
      <button className="danger" onClick={() => (inside && !armed ? setArmed(true) : remove(node.id))}>
        <Trash2 size={15} aria-hidden />{armed ? "Remove it and everything inside" : `Remove ${node.name}`}
      </button>
    </div>
  );
}
