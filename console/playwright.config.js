import { defineConfig } from "@playwright/test";
export default defineConfig({
  use: { channel: "chrome" },
  webServer: process.env.IG_LIVE
    ? { command: "cd .. && python3 dashboard.py", url: "http://127.0.0.1:8765" }
    : undefined,
});
