/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The client talks to the local FastAPI backend only through the versioned API (ADR-0001).
// In development Vite forwards /api to it, so the browser sees one origin and needs no CORS.
const backend = process.env["MATHLAB_API_URL"] ?? "http://127.0.0.1:8000";

// No other page may frame the UI and drive it by clicks (F-24.13). The API sets the same headers.
const headers = {
  "Content-Security-Policy": "frame-ancestors 'none'",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
};

export default defineConfig({
  plugins: [react()],
  // The proxy sends the backend's own name as Host, and Vite itself refuses foreign hosts.
  server: { headers, proxy: { "/api": backend } },
  preview: { headers },
  // Tests that render the whole app exceed the default limit of 5 s on a loaded machine (F-00.11).
  test: {
    environment: "jsdom",
    // e2e/ belongs to Playwright (F-26.24).
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["src/testSetup.ts"],
    testTimeout: 30_000,
  },
});
