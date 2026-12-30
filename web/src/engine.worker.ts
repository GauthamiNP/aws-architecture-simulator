/// <reference lib="webworker" />
// Runs the Python engine off the main thread, so typing and dragging stay smooth.
type Call = (operation: string, payload: string) => string;

async function start(base: string): Promise<Call> {
  const { loadPyodide } = await import(/* @vite-ignore */ `${base}pyodide/pyodide.mjs`);
  const [python, archive] = await Promise.all([
    loadPyodide({ indexURL: `${base}pyodide/` }),
    fetch(`${base}engine.zip`).then((response) => {
      if (!response.ok) throw new Error("The engine files did not load");
      return response.arrayBuffer();
    }),
  ]);
  python.unpackArchive(archive, "zip", { extractDir: "/engine" });
  python.runPython("import sys; sys.path.insert(0, '/engine')");
  return python.pyimport("archsim.api").call;
}

let engine: Promise<Call> | undefined;

self.onmessage = async ({ data }: MessageEvent<{ id: number; base: string; operation: string; payload: string }>) => {
  try {
    engine ??= start(data.base);
    const call = await engine;
    self.postMessage({ id: data.id, response: call(data.operation, data.payload) });
  } catch (error) {
    self.postMessage({ id: data.id, response: JSON.stringify({ ok: false, error: `Engine error: ${(error as Error).message}` }) });
  }
};
