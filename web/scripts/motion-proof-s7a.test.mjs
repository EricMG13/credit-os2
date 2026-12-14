import assert from "node:assert/strict";
import { existsSync, mkdtempSync, rmSync, statSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import browserLauncher from "../../docs/design/preview/test-browser.cjs";
import { buildDisclosureFixture, checkDrawerPrintMidExit } from "./motion-proof-s7a.mjs";

test(
  "checkDrawerPrintMidExit: a print taken while a drawer leaves undraws it and it still unmounts",
  { timeout: 90_000 },
  async (t) => {
    const dir = mkdtempSync(path.join(os.tmpdir(), "s7a-proof-test-"));
    let browser;
    t.after(async () => {
      try {
        await browser?.close();
      } finally {
        rmSync(dir, { recursive: true, force: true });
      }
    });
    const fixture = await buildDisclosureFixture(dir);
    browser = await browserLauncher.launchBrowser();
    const context = await browser.newContext({ serviceWorkers: "block" });
    const page = await context.newPage();
    page.setDefaultTimeout(15_000);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.goto(pathToFileURL(path.join(fixture.outDir, "index.html")).href);
    await page.getByRole("button", { name: "Earnings view, continued", exact: true }).click();
    const source = page.getByRole("button", {
      name: "Show sources for this passage",
      exact: true,
    });
    await source.press("Enter");
    const dialog = page.getByRole("dialog", { name: "Sources for Bottom line", exact: true });
    const capture = path.join(dir, "mid-exit.png");
    await checkDrawerPrintMidExit(page, dialog, capture);
    assert.ok(existsSync(capture) && statSync(capture).size > 0, "The print capture is written");
    assert.equal(await page.getByRole("dialog").count(), 0);
  },
);
