import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import browserLauncher from "../../docs/design/preview/test-browser.cjs";

test(
  "a reduced-motion exit is invisible on the first frame even when vsync precedes the click",
  { timeout: 60_000 },
  async (t) => {
    const output = await mkdtemp(path.join(os.tmpdir(), "motion-probe-exit-"));
    t.after(() => rm(output, { recursive: true, force: true }));
    execFileSync(
      process.execPath,
      [
        "node_modules/vite/bin/vite.js",
        "build",
        "--config",
        "scripts/motion-probe.vite.config.mjs",
        "--mode",
        "offline",
      ],
      {
        cwd: path.resolve(import.meta.dirname, ".."),
        env: { ...process.env, MOTION_PROBE_OUT: output },
        timeout: 30_000,
      },
    );

    const browser = await browserLauncher.launchBrowser();
    try {
      const page = await browser.newPage({ reducedMotion: "reduce" });
      await page.goto(pathToFileURL(path.join(output, "offline/index.html")).href);
      await page.locator("[data-motion-probe-page]").waitFor();

      const opacities = await page.evaluate(async () => {
        const frame = () =>
          new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));
        const root = document.querySelector('[data-scene="exit"]');
        const button = root.querySelector("[data-trigger]");
        const outgoing = () => root.querySelector('[data-sample="outgoing"]');
        const results = [];
        for (let trial = 0; trial < 20; trial += 1) {
          for (let i = 0; i < 5; i += 1) await frame();
          if (root.dataset.sceneState !== "off" || !outgoing())
            throw new Error("Exit scene did not reset");

          // Request a frame, then keep this task busy past vsync so its timestamp predates the click.
          requestAnimationFrame(() => {});
          const deadline = performance.now() + 20;
          while (performance.now() < deadline) {}
          button.click();
          await frame();
          if (root.dataset.sceneState !== "on")
            throw new Error("Exit did not commit on the first frame");
          const card = outgoing();
          results.push(card ? getComputedStyle(card).opacity : "removed");

          for (let i = 0; i < 5; i += 1) await frame();
          button.click();
        }
        return results;
      });

      assert.equal(opacities.length, 20);
      assert.deepEqual(
        opacities.filter((opacity) => opacity !== "0" && opacity !== "removed"),
        [],
        `Outgoing card opacity in each trial: ${opacities.join(", ")}`,
      );
    } finally {
      await browser.close();
    }
  },
);
