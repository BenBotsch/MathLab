// Browser tests (F-26.24): the built client in Chromium against the API with recorded runs.
// jsdom has neither the browser's connection limit nor a layout.
import { defineConfig, devices } from "@playwright/test";

const API_PORT = 8765;
const WEB_PORT = 4183;
const API_URL = `http://127.0.0.1:${API_PORT}`;

export default defineConfig({
  testDir: "e2e",
  // One server with one event store; the tests would see each other's live events.
  workers: 1,
  forbidOnly: !!process.env["CI"],
  outputDir: "test-results",
  reporter: "list",
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  metadata: { apiUrl: API_URL },
  webServer: [
    {
      command: `uv run --no-sync python ../tests/e2e_server.py --port ${API_PORT}`,
      url: `${API_URL}/api/v1/runs`,
    },
    {
      command: `npx vite build && npx vite preview --host 127.0.0.1 --port ${WEB_PORT} --strictPort`,
      url: `http://127.0.0.1:${WEB_PORT}`,
      env: { MATHLAB_API_URL: API_URL },
      timeout: 120_000,
    },
  ],
});
