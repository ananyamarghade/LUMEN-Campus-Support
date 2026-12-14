import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiTarget = process.env.LUMEN_API_URL || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: Number(process.env.FRONTEND_PORT || 5173),
    host: "127.0.0.1",
    proxy: {
      "/v1": apiTarget,
      "/capsule": {
        target: apiTarget,
        bypass(req) {
          if (req.headers.accept && req.headers.accept.includes("text/html")) {
            return "/index.html";
          }
          return undefined;
        }
      }
    }
  }
});
