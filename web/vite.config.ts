import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev server on 4481 forwards /api to the local Python server on 4480.
// The production build is served by that Python server from web/dist.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 4481,
    strictPort: true,
    proxy: { "/api": { target: `http://127.0.0.1:${process.env.CONTRASTIA_PORT ?? 4480}`, changeOrigin: true } },
  },
  build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 600 },
});
