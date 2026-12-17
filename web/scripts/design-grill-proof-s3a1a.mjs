import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";

const FILING = new URL("../../proof/northbridge-filing.txt", import.meta.url);
const CASES = ["light", "dim", "dark"].flatMap((t) => [1024, 1280, 1440].map((w) => [t, w]));

const fitsViewport = (page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

/** Visual and DOM proof for Start run Context, ReadinessRail, ReviewStep, and confirmation. */
export async function checkDesignGrillS3a1a({ context, endpoint, artifacts, channel }) {
  const buffer = await readFile(FILING);
  const readings = [];
  for (const [theme, width] of CASES) {
    const page = await context.newPage();
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
      const caps = [];
      page.on("request", (req) => {
        if (/\/api\/submissions\/[^/]+\/summary$/u.test(new URL(req.url()).pathname))
          caps.push(req.headers()["x-shown-cap"]);
      });
      await page.goto(new URL("/start", endpoint).href);
      await page.locator(`html[data-theme=${theme}]`).waitFor();
      const readiness = page.getByRole("complementary", { name: "Readiness", exact: true });
      await readiness.getByText("Before Submit", { exact: true }).waitFor();
      assert.doesNotMatch(await readiness.innerText(), /USD|Spending cap|Unavailable/i);
      await page.getByLabel("Issuer name", { exact: true }).fill("Northbridge Synthetic Group");
      await page.getByLabel("As-of date", { exact: true }).fill("2025-03-31");
      await page.getByLabel("Your name", { exact: true }).fill("Ana L");
      const file = { name: "northbridge-filing.txt", mimeType: "text/plain", buffer };
      await page.getByLabel("Documents", { exact: true }).setInputFiles([file]);
      await page.getByRole("button", { name: "Inspect documents", exact: true }).click();
      await page.getByText("1 document inspected, 0 ignored.", { exact: true }).waitFor();
      await page.getByRole("button", { name: "Continue to purpose", exact: true }).click();
      await page.getByRole("heading", { name: "Purpose", exact: true }).waitFor();
      await page.getByRole("button", { name: "Continue to context", exact: true }).click();
      await page.getByRole("heading", { name: "More context", exact: true }).waitFor();
      assert.doesNotMatch(await readiness.innerText(), /USD|Spending cap|Unavailable/i);
      assert.equal(await fitsViewport(page), true);
      if (theme === "light" || width === 1440) {
        const ctxShot = `${channel}-dg-s3a1a-${theme}-${width}-context.png`;
        await page.screenshot({ path: path.join(artifacts, ctxShot), animations: "disabled" });
      }
      await page.getByRole("button", { name: "Review run", exact: true }).click();
      const submitBtn = page.getByRole("button", { name: "Submit run", exact: true });
      await submitBtn.waitFor();
      assert.equal(await fitsViewport(page), true);
      assert.equal(await page.getByRole("region", { name: "What it will cost" }).count(), 0);
      assert.doesNotMatch(await page.locator("main").innerText(), /USD|Spending cap/i);
      assert.equal(caps.length, 1);
      assert.ok(caps.every((value) => value === undefined));
      const revShot = `${channel}-dg-s3a1a-${theme}-${width}-review.png`;
      await page.screenshot({ path: path.join(artifacts, revShot), animations: "disabled" });
      const limits = page.getByRole("region", { name: "Limits to decide" });
      for (const box of await limits.getByRole("checkbox").all()) await box.check();
      await page.getByRole("checkbox", { name: /^Approve: I have read this summary/u }).check();
      await submitBtn.click();
      const dialog = page.getByRole("dialog");
      await dialog.waitFor();
      assert.doesNotMatch(await dialog.innerText(), /USD|Spending cap/i);
      if (theme === "light" || width === 1440) {
        await page.screenshot({
          path: path.join(artifacts, `${channel}-dg-s3a1a-${theme}-${width}-confirm.png`),
          animations: "disabled",
        });
      }
      await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
      await dialog.waitFor({ state: "hidden" });
      readings.push({ theme, width, summaryHeadersOk: true });
    } finally {
      await page.close();
    }
  }
  return readings;
}
