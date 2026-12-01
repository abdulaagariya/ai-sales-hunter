import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The dev server proxies /api to the FastAPI backend, so the browser talks to one origin.
// API_TARGET / PORT allow a second, separate instance (e.g. a demo environment for screenshots).
const API_TARGET = process.env.API_TARGET || "http://127.0.0.1:8000";
const PORT = Number(process.env.PORT || 5173);

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: { manualChunks: { react: ["react", "react-dom", "react-router-dom"], charts: ["recharts"] } },
    },
  },
  server: {
    host: "127.0.0.1",
    port: PORT,
    strictPort: true,
    proxy: { "/api": { target: API_TARGET, changeOrigin: false } },
  },
  preview: { host: "127.0.0.1", port: PORT, strictPort: true,
             proxy: { "/api": { target: API_TARGET } } },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.js"],
    css: false,
  },
});
