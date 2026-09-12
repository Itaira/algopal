import { defineConfig } from "vite";

// Build straight into the Python package so FastAPI serves it; dev server proxies the API.
export default defineConfig({
  oxc: { jsx: { runtime: "automatic" } },
  base: "/",
  build: { outDir: "../auto_invest/dashboard", emptyOutDir: true, sourcemap: false, chunkSizeWarningLimit: 900 },
  server: {
    port: 5173,
    proxy: { "/api": "http://localhost:8000", "/ws": { target: "ws://localhost:8000", ws: true } },
  },
});
