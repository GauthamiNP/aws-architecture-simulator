import { useEffect, useState } from "react";
import { REGIONS } from "./catalog";
import { compare } from "./engine";
import { money } from "./format";
import { SEVERITY } from "./Panels";
import { useStore } from "./store";
import type { Comparison, Severity, Summary } from "./types";

const CATEGORIES = ["Compute", "Database", "Storage", "Networking", "Data transfer"];
const NAMES: Record<string, [string, string]> = {
  vpc: ["VPC", "VPCs"], subnet: ["subnet", "subnets"], nat: ["NAT gateway", "NAT gateways"], alb: ["load balancer", "load balancers"],
  ec2: ["EC2 group", "EC2 groups"], rds: ["database", "databases"], s3: ["bucket", "buckets"],
};

function Bars({ sides }: { sides: Summary[] }) {
  const top = Math.max(...sides.map((s) => s.monthly), 0.01);
  return (
    <figure className="stacks">
      <figcaption>Monthly cost by category</figcaption>
      <ul className="legend">{CATEGORIES.map((c, i) => <li key={c}><i className={`series-${i + 1}`} />{c}</li>)}</ul>
      {sides.map((side, index) => (
        <div className="stack" key={index}>
          <span>{side.name}</span>
          <div role="img" aria-label={`${side.name}: ${CATEGORIES.map((c) => `${c} ${money(side.categories[c])}`).join(", ")}`}>
            {CATEGORIES.map((c, i) => side.categories[c] > 0 && (
              <i key={c} className={`series-${i + 1}`} style={{ width: `${(side.categories[c] / top) * 100}%` }} title={`${c}: ${money(side.categories[c])}`} />
            ))}
          </div>
          <b>{money(side.monthly)}</b>
        </div>
      ))}
    </figure>
  );
}

const ROWS: [string, (s: Summary) => string][] = [
  ...CATEGORIES.map((c): [string, (s: Summary) => string] => [c, (s) => money(s.categories[c])]),
  ["Security grade", (s) => (s.score === null ? "–" : `${s.grade} (${s.score} of 100)`)],
  ["Critical and high findings", (s) => String(s.counts.critical + s.counts.high)],
  ["Directly on the internet", (s) => `${s.exposed} ${s.exposed === 1 ? "resource" : "resources"}`],
  ["Network errors", (s) => String(s.network_errors)],
  ["Zones with servers", (s) => String(s.compute_zones)],
  ["Database standby", (s) => (s.database_standby === null ? "No database" : s.database_standby ? "Yes" : "No")],
  ["Region", (s) => REGIONS.find((r) => r.id === s.region)?.label ?? s.region],
  ["Resources", (s) => Object.entries(s.resources).filter(([, n]) => n).map(([k, n]) => `${n} ${NAMES[k][n === 1 ? 0 : 1]}`).join(", ") || "None"],
];

function verdict({ a, b, monthly_delta: delta }: Comparison): string {
  const cost = Math.abs(delta) < 0.005 ? "Both cost the same" : `${b.name} costs ${money(Math.abs(delta))} ${delta > 0 ? "more" : "less"} a month than ${a.name}`;
  if (a.score === null || b.score === null) return `${cost}.`;
  if (a.score === b.score) return `${cost}, and both score ${a.score} on security.`;
  const better = a.score > b.score ? a : b;
  return `${cost}. ${better.name} scores higher on security, ${better.score} against ${(better === a ? b : a).score} out of 100.`;
}

export function Compare() {
  const { designs, current } = useStore();
  const [left, setLeft] = useState(current);
  const [right, setRight] = useState(() => designs.find((d) => d.id !== current)?.id ?? current);
  const [result, setResult] = useState<Comparison | null>(null);
  const [error, setError] = useState("");
  const a = designs.find((d) => d.id === left) ?? designs[0], b = designs.find((d) => d.id === right) ?? designs[0];

  useEffect(() => {
    let stale = false;
    compare(a, b).then((r) => { if (!stale) { setResult(r); setError(""); } }).catch((e: Error) => !stale && setError(e.message));
    return () => { stale = true; };
  }, [a, b]);

  const picker = (label: string, value: string, change: (id: string) => void) => (
    <label>{label}<select value={value} onChange={(e) => change(e.target.value)}>{designs.map((d) => <option key={d.id} value={d.id}>{d.name || "Untitled"}</option>)}</select></label>
  );
  const cell = (found: { title: string }[]) => (found.length ? <ul>{found.map((f, i) => <li key={i}>{f.title}</li>)}</ul> : <span className="quiet">Not found here</span>);

  return (
    <main className="page">
      <div className="pickers">{picker("Compare", a.id, setLeft)}{picker("with", b.id, setRight)}</div>
      {error && <p className="error" role="alert">{error}</p>}
      {!result && !error && <p className="quiet" role="status">Comparing…</p>}
      {result && (
        <>
          <p className="verdict">{verdict(result)}</p>
          <Bars sides={[result.a, result.b]} />
          <div className="scroll"><table className="versus">
            <thead><tr><td /><th scope="col">{result.a.name}</th><th scope="col">{result.b.name}</th></tr></thead>
            <tbody>{ROWS.map(([label, read]) => {
              const x = read(result.a), y = read(result.b);
              return <tr key={label} data-same={x === y}><th scope="row">{label}</th><td>{x}</td><td>{y}</td></tr>;
            })}</tbody>
          </table></div>
          <h2>Security findings</h2>
          {result.findings.length === 0 ? <p className="quiet">Neither design has any.</p> : (
            <div className="scroll"><table className="versus findings">
              <thead><tr><th scope="col">Severity</th><th scope="col">{result.a.name}</th><th scope="col">{result.b.name}</th></tr></thead>
              <tbody>{result.findings.map((f) => {
                const { icon: Icon, label } = SEVERITY[f.severity as Severity];
                return <tr key={f.code}><th scope="row" className={f.severity}><Icon size={15} aria-hidden />{label}</th><td>{cell(f.a)}</td><td>{cell(f.b)}</td></tr>;
              })}</tbody>
            </table></div>
          )}
        </>
      )}
    </main>
  );
}
