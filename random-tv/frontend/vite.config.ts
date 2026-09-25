import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// During `npm run dev`, proxy API and media to the running stack (nginx on 8080).
// In production the built files are served behind the same origin, so calls are relative.
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    proxy: {
      "/api": "http://localhost:8080",
      "/media": "http://localhost:8080",
    },
  },
});
