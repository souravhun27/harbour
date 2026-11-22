import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// The dev server forwards /api to the FastAPI backend, so the website and the
// API share one address. That avoids CORS in development and lets a phone on
// the same Wi-Fi open the site (and scan room QR codes) via the PC's IP.
const apiTarget = process.env.HARBOUR_API_PROXY_TARGET ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: apiTarget, changeOrigin: false },
    },
  },
  preview: {
    proxy: {
      "/api": { target: apiTarget, changeOrigin: false },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    restoreMocks: true,
    // Tests mock fetch with absolute URLs.
    env: { VITE_API_BASE_URL: "http://127.0.0.1:8000/api/v1" },
  },
});
