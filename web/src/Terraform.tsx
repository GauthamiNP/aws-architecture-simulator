import { useEffect, useState, type ReactNode } from "react";
import { strToU8, zipSync } from "fflate";
import { CircleCheck, Copy, Download, TriangleAlert } from "lucide-react";
import { API, terraform, validate } from "./engine";
import { download, slug } from "./format";
import { notify, showPanel, showView, useDesign, useStore } from "./store";
import type { Validation } from "./types";

const TOKENS = /(#.*$)|("(?:[^"\\]|\\.)*")|\b(module|resource|data|variable|output|provider|terraform|locals|dynamic|content|lifecycle|validation)\b(?=[^=\n]*\{)|\b(true|false|null|\d+)\b/gm;

function highlight(code: string): ReactNode[] {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const m of code.matchAll(TOKENS)) {
    parts.push(code.slice(last, m.index), <span key={m.index} className={m[1] ? "comment" : m[2] ? "string" : m[3] ? "keyword" : "literal"}>{m[0]}</span>);
    last = m.index + m[0].length;
  }
  return [...parts, code.slice(last)];
}

export function Terraform() {
  const design = useDesign();
  const errors = useStore((s) => s.analysis?.network.filter((i) => i.level === "error").length ?? 0);
  const [files, setFiles] = useState<Record<string, string> | null>(null);
  const [open, setOpen] = useState("main.tf");
  const [error, setError] = useState("");
  const [check, setCheck] = useState<Validation | "running" | null>(null);

  useEffect(() => {
    let stale = false;
    setCheck(null);
    terraform(design).then((r) => { if (!stale) { setFiles(r.files); setError(""); } }).catch((e: Error) => !stale && setError(e.message));
    return () => { stale = true; };
  }, [design]);

  if (error) return <main className="page"><p className="error" role="alert">{error}</p></main>;
  if (!files) return <main className="page"><p className="quiet" role="status">Writing the files…</p></main>;

  const shown = files[open] !== undefined ? open : "main.tf";
  const folder = `${slug(design.name)}-terraform`;
  const save = () => download(`${folder}.zip`, zipSync(Object.fromEntries(Object.entries(files).map(([n, c]) => [`${folder}/${n}`, strToU8(c)]))), "application/zip");
  const runCheck = () => {
    setCheck("running");
    validate(design).then(setCheck).catch((e: Error) => setCheck({ available: true, valid: false, messages: [e.message] }));
  };

  return (
    <main className="page terraform">
      <div className="bar">
        <p>These files describe the design. The simulator never runs <code>plan</code> or <code>apply</code>.</p>
        <button className="primary" onClick={save}><Download size={16} aria-hidden />Download zip</button>
        {API && <button onClick={runCheck} disabled={check === "running"}>{check === "running" ? "Validating…" : "Run terraform validate"}</button>}
      </div>
      {errors > 0 && <p className="banner"><TriangleAlert size={16} aria-hidden />This design has {errors} network {errors === 1 ? "problem" : "problems"}, so AWS would reject it or traffic would not flow.
        <button className="text" onClick={() => { showView("design"); showPanel("network"); }}>Show me</button></p>}
      {check && check !== "running" && (
        <div className={check.valid ? "result ok" : "result"} role="status">
          <p>{check.valid ? <><CircleCheck size={16} aria-hidden />Terraform accepted this configuration.</> : <><TriangleAlert size={16} aria-hidden />{check.available ? "Terraform found problems." : "Validation did not run."}</>}</p>
          {check.messages.length > 0 && <pre>{check.messages.join("\n")}</pre>}
        </div>
      )}
      <div className="files">
        <ul aria-label="Files">
          {Object.keys(files).map((name) => <li key={name}><button aria-current={name === shown || undefined} onClick={() => setOpen(name)}>{name}</button></li>)}
        </ul>
        <div className="code">
          <header><span>{shown}</span>
            <button className="text" onClick={() => navigator.clipboard.writeText(files[shown]).then(() => notify(`Copied ${shown}`), () => notify("Your browser blocked copying. Select the text instead."))}><Copy size={14} aria-hidden />Copy</button></header>
          <pre tabIndex={0}><code>{highlight(files[shown])}</code></pre>
        </div>
      </div>
      {!API && <p className="fine">To check the files yourself, unzip them and run <code>terraform init -backend=false</code>, then <code>terraform validate</code>. Neither needs an AWS account.</p>}
    </main>
  );
}
