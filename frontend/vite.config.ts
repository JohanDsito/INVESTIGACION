/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// La interfaz la sirve la misma API (mismo origen, sin CORS). En desarrollo (`npm run dev`),
// Vite reenvía las llamadas a la API local (`python -m api.web`, puerto 8000).
const API = "http://127.0.0.1:8000";
const API_PATHS = ["/auth", "/health", "/search", "/verify", "/documents", "/uploads", "/lists", "/evidences"];

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "dist",
    sourcemap: false,
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: Object.fromEntries(API_PATHS.map((p) => [p, { target: API, changeOrigin: false }])),
  },
  test: {
    environment: "jsdom",
    restoreMocks: true,
    // styles.test.ts lee la hoja de estilos (?raw) para comprobar las reglas del movimiento.
    css: { include: [/styles\.css/] },
  },
});
