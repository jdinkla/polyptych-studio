/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev server proxies /api to the FastAPI backend (polyptych serve).
// Build output goes to ../build/web, served by the backend in production.
export default defineConfig({
  plugins: [react()],
  server: {
    port: Number.parseInt(process.env.WEB_PORT || "3500", 10),
    proxy: {
      "/api": {
        target: `http://localhost:${process.env.MIDDLEWARE_PORT || "4500"}`,
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: "../build/web",
    emptyOutDir: true,
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    coverage: {
      provider: "v8",
      reporter: ["text", "html"],
    },
  },
});
