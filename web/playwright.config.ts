import { defineConfig } from "@playwright/test";

// Needs the built site on :3000 (npm run build && npm run serve) and the API, seeded, on :8000.
export default defineConfig({
  testDir: "e2e",
  timeout: 45_000,
  retries: 0,
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    channel: process.env.CI ? undefined : "chrome",
    screenshot: "only-on-failure",
  },
  webServer: { command: "npm run serve", url: "http://localhost:3000", reuseExistingServer: true },
});
