import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Built once and served as files by src/finbuzz/web/spa.py. There is no Node while Finbuzz runs.
export default defineConfig({
  base: "/app/",
  publicDir: false,
  plugins: [react()],
  build: {
    outDir: "../src/finbuzz/web/app",
    emptyOutDir: true,
    // The sign-in page is one of the server. It finds its code and looks by this list.
    manifest: "manifest.json",
    rolldownOptions: { input: ["index.html", "src/way-in/way-in.ts"] },
    // The content policy allows our own files only, so nothing may be written into a page as data:.
    assetsInlineLimit: 0,
    // The guide's relief and the charts are large and come only with their pages.
    chunkSizeWarningLimit: 800,
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["src/lib/test-setup.ts"],
    // 8 GB: one at a time.
    maxWorkers: 1,
  },
});
