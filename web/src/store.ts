import { create } from "zustand";
import { TEMPLATES, TYPES } from "./catalog";
import { addNode, applyFix, connect, containerAt, find, isContainer, newId, removeNode, settle } from "./design";
import type { Analysis, Design, DesignEdge, DesignNode, Fix, NodeType, Point, Size, Value } from "./types";

export type Panel = "settings" | "cost" | "network" | "security";
export type View = "design" | "compare" | "terraform";
const KEY = "archsim.designs.v1";

type State = {
  designs: Design[];
  current: string;
  selected: string | null;
  view: View;
  panel: Panel;
  highlight: string[];
  analysis: Analysis | null;
  error: string | null;
  notice: string | null;
  past: Design[];
  future: Design[];
};

function load(): Design[] {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (Array.isArray(saved) && saved.length) return saved;
  } catch { /* unreadable storage: start fresh */ }
  return TEMPLATES.map((t) => ({ ...structuredClone(t.design), id: newId() }));
}

const designs = load();
export const useStore = create<State>(() => ({
  designs, current: designs[0].id, selected: null, view: "design", panel: "cost",
  highlight: [], analysis: null, error: null, notice: null, past: [], future: [],
}));

const { setState: set, getState: get } = useStore;
export const design = (s: State = get()) => s.designs.find((d) => d.id === s.current)!;
export const useDesign = () => useStore(design);

let saveTimer = 0;
useStore.subscribe((now, before) => {
  if (now.designs === before.designs) return;
  clearTimeout(saveTimer);
  saveTimer = window.setTimeout(() => {
    try { localStorage.setItem(KEY, JSON.stringify(get().designs)); } catch { notify("Your browser storage is full, so changes are not saved."); }
  }, 300);
});

let noticeTimer = 0;
export function notify(text: string) {
  clearTimeout(noticeTimer);
  set({ notice: text });
  noticeTimer = window.setTimeout(() => set({ notice: null }), 5000);
}

// Edits that share a tag within a second (typing, dragging) become one undo step.
let lastTag = "", lastTime = 0;
function edit(change: (d: Design) => Design, tag = "") {
  const before = design(), after = change(before);
  if (after === before) return;
  const merge = tag !== "" && tag === lastTag && Date.now() - lastTime < 1000;
  lastTag = tag; lastTime = Date.now();
  set((s) => ({
    designs: s.designs.map((d) => (d.id === after.id ? after : d)),
    past: merge ? s.past : [...s.past.slice(-99), before], future: [],
  }));
}

function travel(from: "past" | "future", to: "past" | "future") {
  const s = get(), target = s[from].at(-1);
  if (!target) return;
  lastTag = "";
  set({
    designs: s.designs.map((d) => (d.id === target.id ? target : d)),
    [from]: s[from].slice(0, -1), [to]: [...s[to], design()],
    selected: find(target, s.selected) ? s.selected : null, highlight: [],
  });
}
export const undo = () => travel("past", "future");
export const redo = () => travel("future", "past");

const patch = (id: string, change: Partial<DesignNode>, tag?: string) =>
  edit((d) => ({ ...d, nodes: d.nodes.map((n) => (n.id === id ? { ...n, ...change } : n)) }), tag);

export const setName = (name: string) => edit((d) => ({ ...d, name }), "design-name");
export const setRegion = (region: string) => edit((d) => ({ ...d, region }));
export const rename = (id: string, name: string) => patch(id, { name }, `name:${id}`);
export const move = (id: string, position: Point) => patch(id, { position }, `move:${id}`);
export const resize = (id: string, size: Size, position?: Point) =>
  patch(id, { size, ...(position && { position }) }, `move:${id}`);
export const drop = (id: string) => edit((d) => settle(d, id), `move:${id}`);
export const setPort = (id: string, port: number) =>
  edit((d) => ({ ...d, edges: d.edges.map((e): DesignEdge => (e.id === id ? { ...e, port } : e)) }), `port:${id}`);
export const configure = (id: string, key: string, value: Value) =>
  edit((d) => applyFix(d, { label: "", set: [{ node: id, key, value }] }), `set:${id}:${key}`);
export const fixIt = (fix: Fix) => edit((d) => applyFix(d, fix));

export const select = (id: string | null) =>
  set((s) => ({ selected: id, highlight: [], panel: id ? "settings" : s.panel === "settings" ? "cost" : s.panel }));
export const showPanel = (panel: Panel) => set({ panel });
export const showView = (view: View) => set({ view });
export const setHighlight = (highlight: string[]) => set({ highlight });

export function remove(id: string) {
  edit((d) => (find(d, id) ? removeNode(d, id) : { ...d, edges: d.edges.filter((e) => e.id !== id) }), "remove");
  if (get().selected && !find(design(), get().selected) && !design().edges.some((e) => e.id === get().selected)) select(null);
}

export function link(source: string, target: string) {
  const result = connect(design(), source, target);
  if (typeof result === "string") notify(result);
  else edit(() => result);
}

/** Add from the palette. Without a drop point, use the selected container or the first that fits. */
export function add(type: NodeType, at?: Point) {
  const d = design(), parents = TYPES[type].parents;
  let parent: string | null | undefined;
  if (at) parent = containerAt(d, type, at);
  else if (parents.includes(null)) parent = null;
  else {
    for (let n = find(d, get().selected); n && !parent; n = find(d, n.parent)) if (parents.includes(n.type)) parent = n.id;
    parent ??= d.nodes.find((n) => parents.includes(n.type))?.id;
  }
  if (parent === undefined) {
    notify(`${TYPES[type].label} needs a ${TYPES[parents[0]!].label}. ${at ? "Drop it inside one." : "Add one first."}`);
    return;
  }
  let spot = at;
  const home = find(d, parent);
  if (at && home) {
    let x = at.x, y = at.y;
    for (let n: DesignNode | undefined = home; n; n = find(d, n.parent)) { x -= n.position.x; y -= n.position.y; }
    spot = { x, y };
  }
  if (spot && !isContainer(type)) spot = { x: spot.x - 85, y: spot.y - 29 };
  const [next, id] = addNode(d, type, parent, spot);
  edit(() => next);
  select(id);
}

// --- the list of designs
const open = (id: string) => ({ current: id, selected: null, highlight: [], analysis: null, error: null, past: [], future: [] });
export const openDesign = (id: string) => set(open(id));
export function addDesign(source: Omit<Design, "id">) {
  const names = new Set(get().designs.map((d) => d.name));
  let name = source.name;
  for (let i = 2; names.has(name); i++) name = `${source.name} ${i}`;
  const created = { ...structuredClone(source), id: newId(), name };
  set((s) => ({ designs: [...s.designs, created], ...open(created.id), view: "design" as View }));
}
export const blank = (): Omit<Design, "id"> => ({ name: "New design", region: "us-east-1", nodes: [], edges: [] });
export function deleteDesign() {
  const rest = get().designs.filter((d) => d.id !== get().current);
  if (rest.length) set({ designs: rest, ...open(rest[0].id) });
  else {
    const fresh = { ...blank(), id: newId() };
    set({ designs: [fresh], ...open(fresh.id) });
  }
}
