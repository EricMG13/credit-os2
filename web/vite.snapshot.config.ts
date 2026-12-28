import path from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// credit_snapshot_html.py strips the @font-face blocks by their quoted url("/fonts/ prefix, and the
// CSS minifier drops the quotes.
function quotedFontUrls(): Plugin {
  return {
    name: "credit-os-quoted-font-urls",
    enforce: "post",
    generateBundle(_options, bundle) {
      for (const file of Object.values(bundle)) {
        if (file.type !== "asset" || !file.fileName.endsWith(".css")) continue;
        file.source = String(file.source).replace(/url\((\/fonts\/[^)"']+)\)/g, 'url("$1")');
      }
    },
  };
}

// The standalone Credit Snapshot bundle: one classic script and one stylesheet, which
// credit_snapshot_html.py inlines into a single file.
export default defineConfig({
  base: "./",
  // The report inlines its own fonts, so nothing of public/ is copied or rewritten.
  publicDir: false,
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  plugins: [react(), tailwindcss(), quotedFontUrls()],
  build: {
    outDir: "dist",
    emptyOutDir: false,
    assetsInlineLimit: 0,
    modulePreload: false,
    cssCodeSplit: false,
    rollupOptions: {
      input: path.resolve(import.meta.dirname, "snapshot.html"),
      output: {
        format: "iife",
        inlineDynamicImports: true,
        entryFileNames: "snapshot-assets/snapshot.js",
        assetFileNames: "snapshot-assets/snapshot[extname]",
      },
    },
  },
});
