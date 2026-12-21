import { defineConfig } from "vite";
import { resolve } from "node:path";
const proxy = {
  "/api": {
    target: process.env.SONARIS_API || "http://127.0.0.1:8000",
    changeOrigin: false,
  },
};
export default defineConfig({
  server: {
    host: "127.0.0.1",
    strictPort: true,
    proxy,
    fs: {
      allow: [resolve("."), resolve("../sonaris/application/meridian.geojson")],
    },
  },
  preview: { host: "127.0.0.1", strictPort: true, proxy },
  build: { chunkSizeWarningLimit: 1200 },
});
