import { fileURLToPath, URL } from "node:url";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vitest/config";

// The built app is served by FastAPI from interfaces/api/static (one origin, strict CSP).
// The output is committed so the machine running JobRadar needs no Node.
export default defineConfig({
  base: "/static/",
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    outDir: "../backend/src/jobradar/interfaces/api/static",
    emptyOutDir: true,
    assetsDir: "assets",
    sourcemap: false,
    chunkSizeWarningLimit: 900,
  },
  server: {
    port: 5173,
    // Dev only: the API checks that writes come from its own origin, so present that origin.
    proxy: { "/api": { target: "http://127.0.0.1:8765", changeOrigin: true, headers: { Origin: "http://127.0.0.1:8765" } } },
  },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
