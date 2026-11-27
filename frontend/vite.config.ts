import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run build` writes straight into the Python package, which serves it.
// `npm run dev` proxies the API to `amberkit serve --token dev` on port 8765.
const core = "http://127.0.0.1:8765";

export default defineConfig({
  plugins: [react()],
  base: "./",
  build: {
    outDir: "../src/amberkit/web",
    emptyOutDir: true,
    assetsInlineLimit: 0,
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: core, changeOrigin: true },
      "/ws": { target: core, changeOrigin: true, ws: true },
    },
  },
});
