import { useEffect, useMemo, useRef } from "react";
import { ReactFlowProvider } from "@xyflow/react";
import { UndoIcon } from "./icons";
import { Canvas } from "./Canvas";
import { Compare } from "./Compare";
import { DesignMenu } from "./DesignMenu";
import { analyze, essence } from "./engine";
import { Palette } from "./Palette";
import { Panels } from "./Panels";
import { redo, showView, undo, useDesign, useStore, type View } from "./store";
import { Terraform } from "./Terraform";

const VIEWS: [View, string][] = [["design", "Design"], ["compare", "Compare"], ["terraform", "Terraform"]];

/** Re-run the engine when anything but the layout changes. Only the newest answer counts. */
function useAnalysis() {
  const design = useDesign();
  const key = useMemo(() => JSON.stringify(essence(design)), [design]);
  const latest = useRef(design);
  latest.current = design;
  useEffect(() => {
    let stale = false;
    const timer = setTimeout(() => {
      analyze(latest.current)
        .then((analysis) => !stale && useStore.setState({ analysis, error: null }))
        .catch((error: Error) => !stale && useStore.setState({ error: error.message }));
    }, 120);
    return () => { stale = true; clearTimeout(timer); };
  }, [key]);
}

const typing = (target: EventTarget | null) =>
  target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|SELECT|TEXTAREA)$/.test(target.tagName));

export function App() {
  useAnalysis();
  const view = useStore((s) => s.view);
  const notice = useStore((s) => s.notice);
  const canUndo = useStore((s) => s.past.length > 0);
  const canRedo = useStore((s) => s.future.length > 0);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "z" || typing(event.target)) return;
      event.preventDefault();
      (event.shiftKey ? redo : undo)();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="app">
      <header className="topbar">
        <h1>AWS Architecture Simulator</h1>
        <DesignMenu />
        <div className="history">
          <button className="icon-button" onClick={undo} disabled={!canUndo} aria-label="Undo" title="Undo (Ctrl+Z)"><UndoIcon /></button>
          <button className="icon-button flip" onClick={redo} disabled={!canRedo} aria-label="Redo" title="Redo (Ctrl+Shift+Z)"><UndoIcon /></button>
        </div>
        <nav aria-label="Views">
          {VIEWS.map(([id, label]) => (
            <button key={id} aria-current={view === id ? "page" : undefined} onClick={() => showView(id)}>{label}</button>
          ))}
        </nav>
      </header>
      {view === "design" && (
        <ReactFlowProvider>
          <main className="workspace"><Palette /><Canvas /><Panels /></main>
        </ReactFlowProvider>
      )}
      {view === "compare" && <Compare />}
      {view === "terraform" && <Terraform />}
      <div className="toast" role="status">{notice && <span>{notice}</span>}</div>
    </div>
  );
}
