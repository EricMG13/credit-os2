import assert from "node:assert/strict";
import { existsSync, mkdtempSync, rmSync, statSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import browserLauncher from "../../docs/design/preview/test-browser.cjs";
import {
  assertTravel,
  buildDisclosureFixture,
  checkDrawerPrintMidExit,
  frameCapForRate,
  setOverlayPlaybackRate,
} from "./motion-proof-s7a.mjs";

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

test("frameCapForRate scales frame cap with 1/rate so 0.25x covers 120Hz exits", () => {
  assert.equal(frameCapForRate(1), 90);
  assert.equal(frameCapForRate(0.25), 360);
  assert.equal(frameCapForRate(0.1), 900);
  assert.throws(() => frameCapForRate(0), RangeError);
  assert.throws(() => frameCapForRate(-0.5), RangeError);
});

test("setOverlayPlaybackRate updates running overlay animations only and returns count", () => {
  const child = {};
  const outside = {};
  const overlay = { contains: (target) => target === child };
  const updated = [];
  const untouched = {
    playState: "running",
    effect: { target: outside },
    playbackRate: 1,
    updatePlaybackRate(rate) {
      this.playbackRate = rate;
    },
  };
  const finished = {
    playState: "finished",
    effect: { target: child },
    playbackRate: 1,
    updatePlaybackRate(rate) {
      this.playbackRate = rate;
    },
  };
  const activeOverlay = {
    playState: "running",
    effect: { target: overlay },
    playbackRate: 1,
    updatePlaybackRate(rate) {
      updated.push(["overlay", rate]);
      this.playbackRate = rate;
    },
  };
  const activeChild = {
    playState: "running",
    effect: { target: child },
    playbackRate: 1,
  };
  const previousDocument = globalThis.document;
  globalThis.document = {
    getAnimations: () => [untouched, finished, activeOverlay, activeChild],
  };
  try {
    assert.equal(setOverlayPlaybackRate(null, 0.1), 0);
    assert.equal(setOverlayPlaybackRate(overlay, 0.1), 2);
    assert.deepEqual(updated, [["overlay", 0.1]]);
    assert.equal(activeOverlay.playbackRate, 0.1);
    assert.equal(activeChild.playbackRate, 0.1);
    assert.equal(untouched.playbackRate, 1);
    assert.equal(finished.playbackRate, 1);
  } finally {
    globalThis.document = previousDocument;
  }
});

test("assertTravel requires sustained slowed playbackRate and rejects rate reversion", () => {
  const probe = { settled: true, overflow: false, state: "moved" };
  const sustained = [
    { time: 0, x: 1000, cssSlide: true, rate: 1 },
    { time: 16, x: 1020, cssSlide: true, rate: 0.25 },
    { time: 32, x: 1060, cssSlide: true, rate: 0.25 },
    { time: 48, x: null, cssSlide: true, rate: null },
  ];
  assert.doesNotThrow(() => {
    assertTravel({ probe, frames: sustained, start: 1000 }, false, "sustained", 0.25);
  });

  const reverted = [
    { time: 0, x: 1000, cssSlide: true, rate: 0.25 },
    { time: 16, x: 1020, cssSlide: true, rate: 1 },
    { time: 32, x: 1060, cssSlide: true, rate: 1 },
    { time: 48, x: null, cssSlide: true, rate: null },
  ];
  assert.throws(
    () => assertTravel({ probe, frames: reverted, start: 1000 }, false, "reverted", 0.25),
    /exit rate did not stay at 0\.25/u,
  );

  const droppedMidTravel = [
    { time: 0, x: 1000, cssSlide: true, rate: 0.25 },
    { time: 16, x: 1020, cssSlide: true, rate: null },
    { time: 32, x: 1060, cssSlide: true, rate: null },
    { time: 48, x: null, cssSlide: true, rate: null },
  ];
  assert.throws(
    () => assertTravel({ probe, frames: droppedMidTravel, start: 1000 }, false, "dropped", 0.25),
    /exit rate did not stay at 0\.25/u,
  );
});
