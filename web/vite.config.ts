import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Proxy API and OAuth routes so the session cookie is same-origin with the app.
const api = "http://localhost:8001";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": api,
      "/auth": api,
    },
  },
});
