import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  timeout: 45000,
  workers: 1,
  reporter: "list",
  use: {
    channel: "chromium",
    baseURL: "http://127.0.0.1:15173",
    headless: true,
    viewport: { width: 1440, height: 1000 },
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: "..\\.venv\\Scripts\\python.exe ..\\tests\\serve_fastapi_e2e.py",
      url: "http://127.0.0.1:18000/api/health",
      reuseExistingServer: false,
      timeout: 30000,
    },
    {
      command: "npm run dev -- --port 15173",
      url: "http://127.0.0.1:15173",
      env: { API_PROXY_TARGET: "http://127.0.0.1:18000" },
      reuseExistingServer: false,
      timeout: 30000,
    },
  ],
});
