import { realpathSync } from "node:fs";
import path from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const repo = realpathSync(path.resolve(import.meta.dirname, "../.."));
const stylesheet = "virtual:motion-probe.css";

// This stylesheet belongs only to the matrix. The shared motion.css can ship on its own.
function matrixStyles() {
  return {
    name: "motion-probe-styles",
    resolveId(id) {
      if (id === stylesheet) return `\0${stylesheet}`;
    },
    load(id) {
      if (id !== `\0${stylesheet}`) return;
      return `
        body { font: 1rem system-ui, sans-serif; margin: 1.5rem; }
        main { max-width: 48rem; }
        section { border-bottom: 1px solid #adb8c9; padding: 0 0 0.75rem; }
        h2 { font-size: 1rem; }
        .track, .swap { position: relative; margin-top: 0.5rem; width: 17rem; }
        .track { display: flex; gap: 0.5rem; align-items: center; min-height: 2.5rem; }
        .swap { display: grid; }
        .swap > .tile { grid-area: 1 / 1; }
        .tile, .slot { background: #dbe7f9; color: #192438; padding: 0.5rem 0.75rem; }
        .slot { position: relative; flex: 1; }
        .underline, .bar, .mark { position: absolute; background: #315cab; }
        .underline { left: 0; right: 0; bottom: 0; height: 3px; }
        .bar { height: 0.75rem; }
        .mark { width: 0.5rem; top: 0; right: 0; bottom: 0; pointer-events: none; }
        .heat { background: color-mix(in srgb, #739cea calc(var(--heat) * 1%), #eff5ff); }
      `;
    },
  };
}

// Mirrors the offline vite.config.ts tag rewrite. file:// needs the classic IIFE and plain CSS link.
function classicScriptTags() {
  return {
    name: "motion-probe-classic-script-tags",
    transformIndexHtml: {
      order: "post",
      handler(html) {
        return html
          .replace(
            /<script type="module" crossorigin src="([^"]+)"><\/script>/g,
            '<script defer src="$1"></script>',
          )
          .replace(
            /<link rel="stylesheet" crossorigin href="([^"]+)">/g,
            '<link rel="stylesheet" href="$1">',
          );
      },
    },
  };
}

export default defineConfig(({ mode }) => {
  const offline = mode === "offline";
  const requested = process.env.MOTION_PROBE_OUT;
  if (!requested) throw new Error("MOTION_PROBE_OUT is required");
  const output = realpathSync(requested);
  const relative = path.relative(repo, output);
  if (relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative)) {
    throw new Error("MOTION_PROBE_OUT must be outside the repository");
  }

  return {
    root: path.join(repo, "web/src/motion/probe"),
    base: "./",
    publicDir: false,
    plugins: [react(), matrixStyles(), ...(offline ? [classicScriptTags()] : [])],
    build: {
      outDir: path.join(output, offline ? "offline" : "served"),
      emptyOutDir: false,
      assetsInlineLimit: 0,
      modulePreload: false,
      cssCodeSplit: false,
      rollupOptions: {
        output: {
          ...(offline ? { format: "iife", inlineDynamicImports: true } : {}),
          entryFileNames: "assets/motion-probe-[hash].js",
        },
      },
    },
  };
});
