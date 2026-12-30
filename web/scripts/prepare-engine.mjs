// Packs the Python engine and the Pyodide runtime into public/, so the static
// site runs the same code as the server and loads nothing from a CDN.
import { cpSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { zipSync } from "fflate";

const web = fileURLToPath(new URL("..", import.meta.url));
const engine = join(web, "../engine");
const target = join(web, "public");

const files = {};
for (const entry of readdirSync(join(engine, "archsim"), { recursive: true, withFileTypes: true })) {
  const path = join(entry.parentPath, entry.name);
  if (entry.isFile() && /\.(py|json|tf)$/.test(entry.name)) {
    files[relative(engine, path).replaceAll("\\", "/")] = readFileSync(path);
  }
}
mkdirSync(join(target, "pyodide"), { recursive: true });
writeFileSync(join(target, "engine.zip"), zipSync(files, { level: 9 }));

for (const name of ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) {
  cpSync(join(web, "node_modules/pyodide", name), join(target, "pyodide", name));
}
console.log(`Packed ${Object.keys(files).length} engine files`);
