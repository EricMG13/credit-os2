import assert from "node:assert/strict";
import { cpSync, existsSync, mkdtempSync, rmSync, statSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import browserLauncher from "../../docs/design/preview/test-browser.cjs";
import { writeDataFile } from "./fixture-data.mjs";
import { animationCounts, installProbe, motionState } from "./motion-probe.mjs";
import { checkToastPrintAndReplacement, checkTravel } from "./motion-proof-s7b.mjs";

const web = path.resolve(import.meta.dirname, "..");

function auditCloseOptions(target = 0) {
  return {
    from: 360,
    to: target,
    completion: ({ value }) => Math.abs(value - target) <= 0.5,
    settle: ({ value, hidden }) => Math.abs(value - target) <= 0.5 && hidden === "until-found",
    bound: 200,
    settleMargin: 3,
    label: "Audit close",
  };
}

function toastExitOptions() {
  return {
    from: 1,
    to: 0,
    completion: ({ leaving }) => leaving === 0,
    bound: 500,
    settleMargin: 3,
    label: "Toast exit",
  };
}

const edgeDark1440AuditClose = [
  { time: 8.5, value: 360, hidden: null },
  { time: 25.1, value: 310, hidden: null },
  { time: 41.8, value: 220, hidden: null },
  { time: 58.4, value: 140, hidden: null },
  { time: 75.1, value: 80, hidden: null },
  { time: 91.7, value: 42, hidden: null },
  { time: 108.4, value: 20, hidden: null },
  { time: 125.0, value: 9, hidden: null },
  { time: 141.7, value: 4, hidden: null },
  { time: 158.3, value: 1.5, hidden: null },
  { time: 175.0, value: 0.6, hidden: null },
  { time: 199.0, value: 0, hidden: null },
  { time: 216.6, value: 0, hidden: null },
  { time: 234.2, value: 0, hidden: "until-found" },
];

const cloudAuditClose240 = [
  { time: 16.0, value: 360, hidden: null },
  { time: 32.7, value: 305, hidden: null },
  { time: 49.3, value: 215, hidden: null },
  { time: 66.0, value: 135, hidden: null },
  { time: 82.7, value: 75, hidden: null },
  { time: 99.3, value: 38, hidden: null },
  { time: 116.0, value: 18, hidden: null },
  { time: 132.7, value: 8, hidden: null },
  { time: 149.3, value: 3.5, hidden: null },
  { time: 166.0, value: 1.4, hidden: null },
  { time: 182.7, value: 0.7, hidden: null },
  { time: 199.3, value: 0.6, hidden: null },
  { time: 216.0, value: 0, hidden: null },
  { time: 240.2, value: 0, hidden: "until-found" },
];

const chromeToastExit = [
  { time: 6.0, value: 1, leaving: 1 },
  ...Array.from({ length: 30 }, (_, index) => ({
    time: Number((22.6 + index * 16.65).toFixed(1)),
    value: Number(Math.max(0.01, (1 - (index + 1) / 31) ** 2).toFixed(3)),
    leaving: 1,
  })),
  { time: 515.4, value: 0, leaving: 1 },
  { time: 532.0, value: 0, leaving: 0 },
];

test("checkTravel accepts captured Audit close traces with post-completion React settle", () => {
  checkTravel(edgeDark1440AuditClose, auditCloseOptions());
  checkTravel(cloudAuditClose240, auditCloseOptions());
});

test("checkTravel accepts captured Chrome Toast exit trace and +10 ms shifted variant", () => {
  checkTravel(chromeToastExit, toastExitOptions());
  const shifted = chromeToastExit.map((frame) => ({
    ...frame,
    time: Number((frame.time + 10).toFixed(1)),
  }));
  assert.equal(shifted[0].time, 16.0);
  assert.equal(shifted.at(-1).time, 542.0);
  checkTravel(shifted, toastExitOptions());
});

test("checkTravel rejects slow ease, stalled start, instant jump, and unsettled traces", () => {
  const slowEase = Array.from({ length: 18 }, (_, index) => ({
    time: Number((8.0 + index * 16.47).toFixed(1)),
    value: index === 17 ? 0 : Math.round(360 * (1 - index / 17)),
    hidden: index === 17 ? "until-found" : null,
  }));
  assert.equal(Number((slowEase.at(-1).time - slowEase[0].time).toFixed(1)), 280.0);
  assert.throws(() => checkTravel(slowEase, auditCloseOptions()), /Audit close/u);

  const stalledStart = [
    ...[0, 16.7, 33.3, 50.0, 66.7, 83.3].map((time) => ({ time, value: 360, hidden: null })),
    { time: 100.0, value: 260, hidden: null },
    { time: 116.7, value: 140, hidden: null },
    { time: 133.3, value: 50, hidden: null },
    { time: 150.0, value: 0, hidden: null },
    { time: 166.7, value: 0, hidden: "until-found" },
  ];
  assert.throws(() => checkTravel(stalledStart, auditCloseOptions()), /Audit close/u);

  const instantJump = [
    { time: 0, value: 360, hidden: null },
    { time: 16.7, value: 180, hidden: null },
    { time: 33.3, value: 0, hidden: null },
    { time: 50.0, value: 0, hidden: "until-found" },
  ];
  assert.throws(() => checkTravel(instantJump, auditCloseOptions()), /must ease/u);

  const neverCompleted = edgeDark1440AuditClose.slice(0, -3);
  assert.throws(() => checkTravel(neverCompleted, auditCloseOptions()), /Audit close/u);

  const neverSettled = edgeDark1440AuditClose.map((frame) => ({ ...frame, hidden: null }));
  assert.throws(() => checkTravel(neverSettled, auditCloseOptions()), /Audit close/u);

  const lateSettle = [
    ...edgeDark1440AuditClose.slice(0, -1),
    { time: 280.0, value: 0, hidden: "until-found" },
  ];
  assert.throws(() => checkTravel(lateSettle, auditCloseOptions()), /to settle/u);
});

test("checkTravel honours settleMargin: 3 on Toast exit and 0.1 ms tick rounding", () => {
  const twoPlusGapExit = [...chromeToastExit.slice(0, -1), { time: 545.0, value: 0, leaving: 0 }];
  checkTravel(twoPlusGapExit, toastExitOptions());
  assert.throws(
    () => checkTravel(twoPlusGapExit, { ...toastExitOptions(), settleMargin: 2 }),
    /Toast exit/u,
  );
});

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
