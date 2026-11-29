import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The proxy is only for `npm run dev`; in Docker nginx does this.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://localhost:8000",
      "/ws": { target: "ws://localhost:8000", ws: true },
    },
  },
});
