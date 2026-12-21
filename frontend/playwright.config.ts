import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 360000,
  expect: { timeout: 60000 },
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:5177",
    headless: true,
    viewport: { width: 1440, height: 900 },
    launchOptions: {
      executablePath: process.env.SONARIS_CHROME,
      args: ["--disable-webgl"],
    },
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: process.env.SONARIS_PYTHON
        ? '"' + process.env.SONARIS_PYTHON + '" scripts/studio_server.py'
        : "uv run --locked python scripts/studio_server.py",
      cwd: "..",
      url: "http://127.0.0.1:8127/api/v1/readyz",
      timeout: 120000,
    },
    {
      command: "npm run dev -- --port 5177",
      env: { SONARIS_API: "http://127.0.0.1:8127" },
      url: "http://127.0.0.1:5177",
      timeout: 90000,
    },
  ],
});
