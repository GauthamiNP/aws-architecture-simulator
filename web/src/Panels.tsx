import { CircleAlert, CircleCheck, Info, OctagonAlert, ShieldAlert, TriangleAlert, Wrench } from "lucide-react";
import type { ReactNode } from "react";
import { find } from "./design";
import { count, day, money, rate } from "./format";
import { Settings } from "./Settings";
import { fixIt, select, setHighlight, showPanel, showView, useDesign, useStore, type Panel } from "./store";
import type { Analysis, Fix, Severity } from "./types";

const TABS: [Panel, string][] = [["settings", "Settings"], ["cost", "Cost"], ["network", "Network"], ["security", "Security"]];
export const SEVERITY: Record<Severity, { label: string; icon: typeof Info }> = {
  critical: { label: "Critical", icon: OctagonAlert }, high: { label: "High", icon: ShieldAlert },
  medium: { label: "Medium", icon: TriangleAlert }, low: { label: "Low", icon: Info },
};
const LEVEL = { error: CircleAlert, warning: TriangleAlert, info: Info };

function Card({ tone, icon: Icon, title, detail, tag, node, fix }: {
  tone: string; icon: typeof Info; title: string; detail: string; tag?: ReactNode; node: string | null; fix: Fix | null;
}) {
  return (
    <li className={`card ${tone}`}>
      <Icon size={17} aria-hidden />
      <div>
        <h3>{title}</h3>
        <p>{detail}</p>
        <div className="actions">
          {fix && <button className="fix" onClick={() => fixIt(fix)}><Wrench size={13} aria-hidden />{fix.label}</button>}
          {node && <button className="text" onClick={() => select(node)}>Open settings</button>}
          {tag}
        </div>
      </div>
    </li>
  );
}

function Cost({ cost }: { cost: Analysis["cost"] }) {
  const top = Math.max(...Object.values(cost.categories), 0.01);
  const rows = new Map<string, Analysis["cost"]["items"]>();
  for (const item of cost.items) rows.set(item.name, [...(rows.get(item.name) ?? []), item]);
  return (
    <>
      <p className="headline"><strong>{money(cost.monthly)}</strong> a month, or {money(cost.yearly)} a year</p>
      <dl className="bars">
        {Object.entries(cost.categories).map(([name, value]) => (
          <div key={name}><dt>{name}</dt><dd><i style={{ width: `${(value / top) * 100}%` }} /><span>{money(value)}</span></dd></div>
        ))}
      </dl>
      {cost.tips.length > 0 && (
        <><h2>Ways to save</h2><ul className="cards">
          {cost.tips.map((t) => <Card key={t.title} tone="tip" icon={Info} title={t.title} detail={t.detail} node={t.node} fix={t.fix} tag={<span className="saving">Saves {money(t.saving)} a month</span>} />)}
        </ul></>
      )}
      <h2>Line by line</h2>
      <table className="lines">
        <thead><tr><th scope="col">Item</th><th scope="col">Monthly</th></tr></thead>
        {[...rows].map(([name, items]) => (
          <tbody key={name}>
            <tr className="group"><th scope="rowgroup" colSpan={2}>{name}</th></tr>
            {items.map((i) => (
              <tr key={i.label}>
                <td>{i.label}<small>{count(i.quantity)} {i.unit} × {rate(i.rate)}{/tier|Data out|S3 Standard/.test(i.label) && i.quantity * i.rate - i.monthly > 0.005 ? ", less at volume" : ""}</small></td>
                <td>{money(i.monthly)}</td>
              </tr>
            ))}
          </tbody>
        ))}
      </table>
      <div className="fine">
        <p>Rates: AWS on-demand prices for {cost.pricing.region}, retrieved {day(cost.pricing.retrieved)}. This is an estimate, not a quote.</p>
        <p>Not included:</p>
        <ul>{cost.not_included.map((n) => <li key={n}>{n}</li>)}</ul>
      </div>
    </>
  );
}

function Network({ issues }: { issues: Analysis["network"] }) {
  const errors = issues.filter((i) => i.level === "error").length;
  return (
    <>
      <p className="headline">{errors ? <><strong>{errors} {errors === 1 ? "problem" : "problems"}</strong> would stop this from working</> : <><strong>Ready to deploy.</strong> Addresses, routes and connections check out</>}</p>
      <ul className="cards">
        {issues.map((i, index) => <Card key={`${i.code}-${i.node}-${i.edge}-${index}`} tone={i.level} icon={LEVEL[i.level]} title={i.title} detail={i.detail} node={i.node} fix={i.fix} />)}
      </ul>
    </>
  );
}

function Security({ security }: { security: Analysis["security"] }) {
  const highlight = useStore((s) => s.highlight);
  if (security.score === null) return <p className="quiet pad">Add a resource to review its security.</p>;
  return (
    <>
      <p className="headline"><strong>Grade {security.grade}</strong>, {security.score} out of 100</p>
      {security.exposure.length > 0 && (
        <>
          <h2>Reachable from the internet</h2>
          <p className="quiet">How far an attacker could get by following your security group rules. Select a path to see it on the canvas.</p>
          <ul className="paths">
            {security.exposure.map((e) => {
              const ids = e.path.map((h) => h.node), on = ids.join() === highlight.join();
              return (
                <li key={e.node}>
                  <button aria-pressed={on} onClick={() => setHighlight(on ? [] : ids)}>
                    <b>{e.path.at(-1)!.name}</b>
                    <span>{e.hops === 1 ? "directly" : `through ${e.path.slice(0, -1).map((h) => h.name).join(", ")}`}, {e.path.at(-1)!.via}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </>
      )}
      <h2>Findings</h2>
      {security.findings.length === 0 && <p className="quiet">None of the checks found a problem. They cover common misconfigurations, not your application code or IAM users.</p>}
      <ul className="cards">
        {security.findings.map((f, index) => (
          <Card key={`${f.code}-${f.node}-${index}`} tone={f.severity} icon={SEVERITY[f.severity].icon} title={f.title} detail={f.detail} node={f.node} fix={f.fix}
            tag={<span className="tag">{SEVERITY[f.severity].label}{f.control && <> · <abbr title="AWS Security Hub control">{f.control}</abbr></>}</span>} />
        ))}
      </ul>
      <p className="fine">The score starts at 100 and loses 30 for each critical finding, 15 for high, 6 for medium and 2 for low. Any critical finding caps it at 49.</p>
    </>
  );
}

export function Panels() {
  const { panel, analysis, error, selected } = useStore();
  const design = useDesign();
  const errors = analysis?.network.filter((i) => i.level === "error").length ?? 0;
  const known = find(design, selected) || design.edges.some((e) => e.id === selected);
  return (
    <aside className="panels" aria-label="Results and settings">
      <div className="stats">
        <button onClick={() => showPanel("cost")}><small>Monthly</small><b>{analysis ? money(analysis.cost.monthly) : "…"}</b></button>
        <button onClick={() => showPanel("security")}><small>Security</small><b data-grade={analysis?.security.grade ?? ""}>{analysis ? analysis.security.grade ?? "–" : "…"}</b></button>
        <button onClick={() => showPanel("network")}><small>Network</small>
          <b className={errors ? "bad" : "good"}>{!analysis ? "…" : errors ? <><CircleAlert size={16} aria-hidden />{errors} to fix</> : <><CircleCheck size={16} aria-hidden />Valid</>}</b></button>
      </div>
      <div className="tabs" role="tablist">
        {TABS.map(([id, label]) => <button key={id} role="tab" id={`tab-${id}`} aria-selected={panel === id} aria-controls="panel" onClick={() => showPanel(id)}>{label}</button>)}
      </div>
      <div className="panel" role="tabpanel" id="panel" aria-labelledby={`tab-${panel}`}>
        {error && <p className="error" role="alert">{error}</p>}
        {panel === "settings" && <Settings id={known ? selected : null} />}
        {panel !== "settings" && !analysis && !error && <p className="quiet pad" role="status">Starting the engine. The first visit takes a few seconds.</p>}
        {panel === "cost" && analysis && <Cost cost={analysis.cost} />}
        {panel === "network" && analysis && <Network issues={analysis.network} />}
        {panel === "security" && analysis && <Security security={analysis.security} />}
      </div>
      <button className="primary export" onClick={() => showView("terraform")}>Get the Terraform</button>
    </aside>
  );
}
