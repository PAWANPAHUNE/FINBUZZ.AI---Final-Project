import { defineConfig, devices } from "@playwright/test";

// Without it uv would make a second environment of its own.
if (!process.env.UV_PROJECT_ENVIRONMENT) throw new Error("set UV_PROJECT_ENVIRONMENT first, as frontend/README.md says");
const PORT = Number(process.env.FINBUZZ_TEST_PORT ?? 8733);

/** One browser, one worker, a Finbuzz of its own (tests/serve.py). Build first: `npm run build`. */
export default defineConfig({
  testDir: "tests",
  outputDir: "test-results",
  workers: 1,
  fullyParallel: false,
  timeout: 30_000,
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${PORT}`, trace: "off", screenshot: "off" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `uv run python frontend/tests/serve.py --port ${PORT}`,
    cwd: "..",
    url: `http://127.0.0.1:${PORT}/health`,
    timeout: 60_000,
    reuseExistingServer: false,
    gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
  },
});
