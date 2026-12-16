import assert from "node:assert/strict";
import path from "node:path";

const CASES = ["light", "dim", "dark"].flatMap((t) => [1024, 1280, 1440].map((w) => [t, w]));
const NO_PRICE = /Spend|Cap usage|Fresh spending cap|Single-call hold|USD/i;
const fits = (page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
const section = (root, name) =>
  root.locator("section").filter({ has: root.getByRole("heading", { name, exact: true }) });
const BASE = { issuer_name: "Northbridge", as_of: "2025-03-31", pathway: "credit_snapshot" };

async function expand(button) {
  await button.waitFor();
  if ((await button.getAttribute("aria-expanded")) !== "true") await button.click();
}

async function checkResume(page, endpoint, run, artifacts, channel) {
  const id = "20261216-000001-01";
  let shownCap = null;
  await page.route(
    (url) => url.pathname === `/connected/activity/${id}`,
    (route) =>
      route.fulfill({
        json: {
          ...BASE,
          id,
          status: "failed",
          reason: "Draft rejected.",
          modules: [
            ["CP-0", "done"],
            ["CP-1", "stopped"],
          ],
          cap: "30",
          spent: "6.4",
          observed_at: "2026-12-16T00:00:00Z",
          stopped_by: "checker",
          events: [],
          resumable: true,
        },
      }),
  );
  await page.route(
    (url) => url.pathname === `/api/runs/${id}/resume`,
    (route) => {
      if (route.request().method() === "POST") {
        shownCap = route.request().headers()["x-shown-cap"] ?? null;
        return route.fulfill({
          json: { run, status: "queued", resumed_from: id, retained_modules: ["CP-0"] },
        });
      }
      return route.fulfill({
        json: {
          ...BASE,
          run_id: id,
          accepted_modules: ["CP-0"],
          remaining_modules: ["CP-1"],
          cap: "20",
          hold: "2.5",
          estimated_remaining: "6.25",
          previous_spent: "6.4",
          prior: null,
          prior_choice: "auto",
          actor_locked: true,
          submitted_by: "Ana L",
          digest: "sha256:s3a1b",
        },
      });
    },
  );
  await page.goto(new URL(`/run/${id}`, endpoint).href);
  await page.getByRole("button", { name: "Resume stopped run", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Resume stopped run" });
  await dialog.getByText("Skipped (already accepted)", { exact: true }).waitFor();
  assert.doesNotMatch(await dialog.innerText(), NO_PRICE);
  const shot = path.join(artifacts, `${channel}-dg-s3a1b-resume.png`);
  await page.screenshot({ path: shot, animations: "disabled" });
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: "Approve and resume run", exact: true }).click();
  await page.waitForURL((url) => url.pathname === `/run/${encodeURIComponent(run)}`);
  assert.equal(shownCap, null);
}

/** Visual and DOM proof for Run progress, Resume modal, and Evidence › Record (`AK-DG10`). */
export async function checkDesignGrillS3a1b({ context, endpoint, run, artifacts, channel }) {
  const readings = [];
  for (const [theme, width] of CASES) {
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
      await page.goto(new URL(`/run/${encodeURIComponent(run)}`, endpoint).href);
      await page.locator(`html[data-theme=${theme}]`).waitFor();
      const pipeline = page.getByRole("region", { name: "Pipeline", exact: true });
      const meter = pipeline.getByRole("progressbar", { name: "Modules finished", exact: true });
      await meter.waitFor();
      assert.equal(await meter.getAttribute("aria-valuetext"), "18 of 18 modules");
      assert.equal(await pipeline.getByRole("region", { name: "Spend", exact: true }).count(), 0);
      assert.doesNotMatch(await page.locator("main").innerText(), NO_PRICE);
      assert.equal(await fits(page), true);
      const runShot = path.join(artifacts, `${channel}-dg-s3a1b-${theme}-${width}-run.png`);
      await page.screenshot({ path: runShot, animations: "disabled" });
      await page.goto(new URL(`/report/${encodeURIComponent(run)}#evidence/audit`, endpoint).href);
      const report = page.locator("main");
      const loaded = page.waitForResponse(
        (res) =>
          /\/connected\/activity\/[^/]+$/u.test(new URL(res.url()).pathname) &&
          res.request().method() === "GET",
      );
      await expand(report.getByRole("button", { name: /^Audit records$/u }));
      const recordResponse = await loaded;
      assert.equal(recordResponse.status(), 200);
      assert.equal((await recordResponse.json()).execution, "synthetic");
      await expand(report.getByRole("button", { name: /^Show the run record/u }));
      const summary = section(report, "Run record");
      await summary
        .getByRole("definition")
        .filter({ hasText: /^Synthetic test$/u })
        .waitFor();
      await summary.getByText(/^(?:\d+ min )?\d+ s$/u).waitFor();
      await summary.getByText(/^Report delivered /u).waitFor();
      const modules = section(report, "Module records");
      await expand(modules.getByRole("button", { name: /^Financial foundation\b/u }));
      await modules.getByRole("columnheader", { name: "Adapter status", exact: true }).waitFor();
      assert.equal(await report.getByRole("progressbar").count(), 0);
      assert.equal(await modules.getByRole("columnheader", { name: "Settled USD" }).count(), 0);
      assert.doesNotMatch(await summary.innerText(), NO_PRICE);
      assert.doesNotMatch(await modules.innerText(), NO_PRICE);
      assert.equal(await fits(page), true);
      await summary.scrollIntoViewIfNeeded();
      const recShot = path.join(artifacts, `${channel}-dg-s3a1b-${theme}-${width}-record.png`);
      await page.screenshot({ path: recShot, animations: "disabled" });
      if (theme === "light" && width === 1440)
        await checkResume(page, endpoint, run, artifacts, channel);
      readings.push({ theme, width, ok: true });
    } finally {
      await page.close();
    }
  }
  return readings;
}
