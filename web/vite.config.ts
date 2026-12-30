import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  base: "./", // works at any path, including GitHub Pages project sites
  plugins: [react()],
  worker: { format: "es" },
  server: { fs: { allow: [".."] }, proxy: { "/api": "http://localhost:8000" } },
});
