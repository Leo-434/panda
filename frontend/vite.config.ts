/// <reference types="vitest/config" />
import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

/**
 * Vite config.
 *
 * Three important details:
 *
 * 1. **Backend proxy.** During `npm run dev` the frontend runs on
 *    :5173 and the FastAPI backend on :8000. Every API path the
 *    backend exposes is proxied so the browser never sees a CORS
 *    preflight. Add new endpoints to ``proxyPaths`` here when the
 *    backend grows.
 *
 * 2. **`@/` alias** points at ``src/``. Matches shadcn/ui's default
 *    so ``npx shadcn@latest add <component>`` writes to the right
 *    place.
 *
 * 3. **Vitest** lives in this same config so unit tests inherit the
 *    alias + the React plugin without a separate vitest.config.
 */

const proxyPaths = [
  "/healthz",
  "/info",
  "/chat",
  "/threads",
  "/tasks",
  "/teammates",
  "/protocol",
  "/runtime",
  "/pending",
  "/agent",
];

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    port: 5173,
    strictPort: false,
    proxy: Object.fromEntries(
      proxyPaths.map((p) => [
        p,
        {
          target: "http://127.0.0.1:8000",
          changeOrigin: true,
          // SSE: don't buffer the response — Vite's default is fine
          // for streaming, but be explicit so future Vite tweaks
          // don't break ``POST /chat``.
          ws: false,
          configure: (proxy) => {
            proxy.on("error", (err) => {
              // eslint-disable-next-line no-console
              console.error("[vite proxy]", p, err.message);
            });
          },
        },
      ]),
    ),
  },
  build: {
    outDir: "dist",
    sourcemap: true,
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./tests/setup.ts"],
    include: ["tests/**/*.{test,spec}.{ts,tsx}"],
  },
});
