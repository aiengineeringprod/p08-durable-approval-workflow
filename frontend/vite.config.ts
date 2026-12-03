import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Local runs point the dev and preview proxy at a backend on another port with P08_API_URL.
const apiTarget = process.env.P08_API_URL || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(
      ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map(
        (path) => [path, apiTarget],
      ),
    ),
  },
});
