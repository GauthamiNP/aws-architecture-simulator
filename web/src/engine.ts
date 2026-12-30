import type { Analysis, Comparison, Design, Validation } from "./types";

/** Set by the local server. Empty on the static site, where Python runs in the browser. */
export const API = document.querySelector<HTMLMetaElement>('meta[name="archsim-api"]')?.content ?? "";

let worker: Worker | undefined;
let counter = 0;
const waiting = new Map<number, (response: string) => void>();

function inBrowser(operation: string, payload: string): Promise<string> {
  if (!worker) {
    worker = new Worker(new URL("./engine.worker.ts", import.meta.url), { type: "module" });
    worker.onmessage = ({ data }) => {
      waiting.get(data.id)?.(data.response);
      waiting.delete(data.id);
    };
    worker.onerror = () => {
      for (const resolve of waiting.values()) resolve('{"ok":false,"error":"The engine could not start. Reload the page."}');
      waiting.clear();
    };
  }
  return new Promise((resolve) => {
    waiting.set(++counter, resolve);
    worker!.postMessage({ id: counter, base: new URL("./", document.baseURI).href, operation, payload });
  });
}

async function call<T>(operation: string, body: unknown): Promise<T> {
  const payload = JSON.stringify(body);
  if (API) {
    const response = await fetch(`${API}/${operation}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: payload,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "The server refused the design");
    return data;
  }
  const answer = JSON.parse(await inBrowser(operation, payload));
  if (!answer.ok) throw new Error(answer.error);
  return answer.result;
}

/** Drop layout, which the engine ignores. Also lets callers skip work when only positions moved. */
export const essence = (d: Design) => ({
  name: d.name, region: d.region, edges: d.edges,
  nodes: d.nodes.map(({ id, type, name, parent, config }) => ({ id, type, name, parent, config })),
});

export const analyze = (d: Design) => call<Analysis>("analyze", essence(d));
export const compare = (a: Design, b: Design) => call<Comparison>("compare", { a: essence(a), b: essence(b) });
export const terraform = (d: Design) => call<{ files: Record<string, string> }>("terraform", essence(d));
export const validate = (d: Design) => call<Validation>("terraform/validate", essence(d));
