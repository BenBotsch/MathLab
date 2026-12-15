/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The client talks to the local FastAPI backend only through the versioned API (ADR-0001).
// In development Vite forwards /api to it, so the browser sees one origin and needs no CORS.
const backend = process.env["MATHLAB_API_URL"] ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": backend } },
  // Tests that render the whole app exceed the default limit of 5 s on a loaded machine (F-00.11).
  test: {
    environment: "jsdom",
    setupFiles: ["src/testSetup.ts"],
    testTimeout: 30_000,
  },
});
