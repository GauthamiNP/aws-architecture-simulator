import { useRef, useState, type FocusEvent } from "react";
import { ChevronDown, Copy, Download, FilePlus2, Trash2, Upload } from "lucide-react";
import { REGIONS, TEMPLATES } from "./catalog";
import { readDesign } from "./design";
import { download, slug } from "./format";
import { addDesign, blank, deleteDesign, notify, openDesign, setName, setRegion, useDesign, useStore } from "./store";

export function DesignMenu() {
  const design = useDesign();
  const designs = useStore((s) => s.designs);
  const [open, setOpen] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  const run = (action: () => void) => () => { action(); setOpen(false); };
  const onBlur = (event: FocusEvent) => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false); };
  const importFile = async (chosen: File | undefined) => {
    if (!chosen) return;
    try {
      if (chosen.size > 1_000_000) throw new Error("This file is too large to be a design.");
      addDesign(readDesign(await chosen.text()));
    } catch (error) { notify((error as Error).message); }
  };

  return (
    <div className="design-menu">
      <div className="menu" onBlur={onBlur} onKeyDown={(e) => { if (e.key === "Escape") { setOpen(false); trigger.current?.focus(); } }}>
        <input aria-label="Design name" value={design.name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        <button ref={trigger} className="icon-button" aria-label="Designs" aria-expanded={open} onClick={() => setOpen(!open)}><ChevronDown size={17} aria-hidden /></button>
        {open && (
          <div className="popover">
            <h2>Your designs</h2>
            {designs.map((d) => (
              <button key={d.id} aria-current={d.id === design.id || undefined} onClick={run(() => openDesign(d.id))}>{d.name || "Untitled"}</button>
            ))}
            <h2>New from template</h2>
            {TEMPLATES.map((t) => (
              <button key={t.id} onClick={run(() => addDesign(t.design))}><span>{t.design.name}<small>{t.blurb}</small></span></button>
            ))}
            <button onClick={run(() => addDesign(blank()))}><FilePlus2 size={15} aria-hidden />Blank design</button>
            <h2>This design</h2>
            <button onClick={run(() => addDesign({ ...design, name: `${design.name} copy` }))}><Copy size={15} aria-hidden />Duplicate</button>
            <button onClick={run(() => {
              const { id: _, ...data } = design;
              download(`${slug(design.name)}.json`, JSON.stringify(data, null, 2), "application/json");
            })}><Download size={15} aria-hidden />Export as JSON</button>
            <button onClick={run(() => file.current?.click())}><Upload size={15} aria-hidden />Import JSON</button>
            <button className="danger" onClick={run(() => { if (window.confirm(`Delete “${design.name}”? This cannot be undone.`)) deleteDesign(); })}><Trash2 size={15} aria-hidden />Delete</button>
          </div>
        )}
      </div>
      <select aria-label="Region" value={design.region} onChange={(e) => setRegion(e.target.value)}>
        {REGIONS.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
      </select>
      <input ref={file} type="file" accept="application/json,.json" hidden onChange={(e) => { void importFile(e.target.files?.[0]); e.target.value = ""; }} />
    </div>
  );
}
