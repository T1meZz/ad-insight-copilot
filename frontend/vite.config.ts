/// <reference types="vitest" />
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react({ jsxImportSource: "@i18n" }), {
    // The React plugin pre-bundles the JSX runtime. Ours holds the chosen language, so a second copy would never switch.
    name: "single-i18n-runtime",
    configResolved(c) { c.optimizeDeps.include = c.optimizeDeps.include?.filter((d) => !d.startsWith("@i18n")); },
  }],
  optimizeDeps: { include: ["react/jsx-dev-runtime", "react/jsx-runtime"] },
  resolve: { alias: { "@i18n": fileURLToPath(new URL("./src/i18n", import.meta.url)) } },
  server: {
    port: 5173,
    proxy: { "/api": { target: process.env.VITE_API_TARGET ?? "http://127.0.0.1:8000", changeOrigin: true } },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          charts: ["recharts"],
          markdown: ["react-markdown", "remark-gfm"],
          vendor: ["react", "react-dom", "react-router-dom", "@tanstack/react-query"],
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
