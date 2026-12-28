import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The signed-out front page: its own bundle, served at /sign-in with its files under
// /front-assets/. Absolute base, because the page is not served from the folder its files are in.
export default defineConfig({
  base: "/",
  publicDir: false,
  plugins: [react()],
  build: {
    outDir: "dist",
    emptyOutDir: false,
    assetsInlineLimit: 0,
    cssCodeSplit: false,
    rollupOptions: {
      input: path.resolve(import.meta.dirname, "front.html"),
      output: {
        entryFileNames: "front-assets/[name]-[hash].js",
        chunkFileNames: "front-assets/[name]-[hash].js",
        assetFileNames: "front-assets/[name]-[hash][extname]",
      },
    },
  },
});
