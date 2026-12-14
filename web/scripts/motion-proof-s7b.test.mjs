import assert from "node:assert/strict";
import { cpSync, existsSync, mkdtempSync, rmSync, statSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import browserLauncher from "../../docs/design/preview/test-browser.cjs";
import { writeDataFile } from "./fixture-data.mjs";
import { animationCounts, installProbe, motionState } from "./motion-probe.mjs";
import { checkToastPrintAndReplacement } from "./motion-proof-s7b.mjs";

const web = path.resolve(import.meta.dirname, "..");

test(
  "checkToastPrintAndReplacement captures print media during exit and handles copy replacement",
  { timeout: 60_000 },
  async (t) => {
    const dist = path.join(web, "dist");
    assert.ok(
      existsSync(path.join(dist, "index.html")),
      "Built web/dist/index.html is required; run npm --prefix web run build",
    );

    const dir = mkdtempSync(path.join(os.tmpdir(), "s7b-proof-test-"));
    const folder = path.join(dir, "dist");
    let context;
    let browser;
    t.after(async () => {
      try {
        await context?.close();
      } finally {
        try {
          await browser?.close();
        } finally {
          rmSync(dir, { recursive: true, force: true });
        }
      }
    });

    cpSync(dist, folder, { recursive: true });
    writeDataFile(folder);

    browser = await browserLauncher.launchBrowser();
    context = await browser.newContext({ serviceWorkers: "block" });
    await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
    await context.addInitScript((theme) => localStorage.setItem("credit-os:theme", theme), "light");

    const page = await context.newPage();
    page.setDefaultTimeout(15_000);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ reducedMotion: "no-preference" });

    const offline = new URL(
      "#/library/halden-aerostructures/2026-09-30/evidence",
      pathToFileURL(path.join(folder, "index.html")),
    );
    await page.goto(offline.href);
    await page.locator('html[data-theme="light"]').waitFor();
    await page.getByRole("button", { name: "Copy run code", exact: true }).waitFor();
    await page.evaluate(() => document.fonts.ready);

    const capture = path.join(dir, "toast-print.png");
    await checkToastPrintAndReplacement(page, capture);

    assert.ok(
      existsSync(capture) && statSync(capture).size > 0,
      "Print screenshot must be written",
    );

    const { atRest, diagnostics } = await page.evaluate(async () => {
      const probe = window.__motionProbe;
      const { atRest } = await probe.sample(document.body, undefined, { markedOnly: true });
      return { atRest, diagnostics: probe.diagnostics };
    });
    assert.deepEqual(atRest, []);
    assert.deepEqual(diagnostics, { csp: [], styleElementsAdded: 0 });
  },
);
