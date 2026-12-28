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

  const lateSlowdown = [
    { time: 0, x: 1000, cssSlide: true, rate: 1 },
    { time: 16, x: 1020, cssSlide: true, rate: 1 },
    { time: 32, x: 1040, cssSlide: true, rate: 1 },
    { time: 48, x: 1060, cssSlide: true, rate: 1 },
    { time: 64, x: 1080, cssSlide: true, rate: 0.25 },
    { time: 80, x: null, cssSlide: true, rate: null },
  ];
  assert.throws(
    () => assertTravel({ probe, frames: lateSlowdown, start: 1000 }, false, "late", 0.25),
    /exit slowed too late/u,
  );

  const singleTrailingNull = [
    { time: 0, x: 1000, cssSlide: true, rate: 0.25 },
    { time: 16, x: 1020, cssSlide: true, rate: 0.25 },
    { time: 32, x: 1060, cssSlide: true, rate: null },
    { time: 48, x: null, cssSlide: true, rate: null },
  ];
  assert.doesNotThrow(() => {
    assertTravel({ probe, frames: singleTrailingNull, start: 1000 }, false, "trailing", 0.25);
  });
});

async function withMockedBrowserGlobals(fn) {
  const previous = {
    window: globalThis.window,
    document: globalThis.document,
    getComputedStyle: globalThis.getComputedStyle,
  };
  try {
    return await fn();
  } finally {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) Reflect.deleteProperty(globalThis, key);
      else globalThis[key] = value;
    }
  }
}

function setupMidExitCase({
  throwOnScreenshot = false,
  throwOnSlowdown = false,
  throwOnRestore = false,
  dropOnPrint = false,
} = {}) {
  const events = [];
  const state = { media: "screen", exiting: false, disposed: false };
  const handles = new WeakMap();
  const overlay = {
    matches: () => false,
    querySelectorAll: () => [],
    contains: (target) => target === overlay || target === node,
  };
  const modal = { parentElement: overlay };
  const node = {
    isConnected: true,
    parentElement: modal,
    closest: (selector) => {
      if (selector === "[data-exiting]" || selector === '[data-motion="leaving"]') {
        return state.exiting ? overlay : null;
      }
      return null;
    },
  };
  const animation = {
    playState: "running",
    effect: { target: overlay },
    playbackRate: 1,
    updatePlaybackRate(rate) {
      events.push(["rate", rate, state.media]);
      this.playbackRate = rate;
      if (throwOnSlowdown && rate === 0.1) throw new Error("slowdown failed");
      if (throwOnRestore && rate === 1) throw new Error("context destroyed");
    },
  };
  globalThis.window = {};
  globalThis.document = {
    fonts: { ready: Promise.resolve() },
    getAnimations: () => [animation],
  };
  globalThis.getComputedStyle = () => ({ display: state.media === "print" ? "none" : "block" });

  const page = {
    isClosed: () => false,
    async evaluate(fn, arg) {
      if (typeof fn === "string") {
        assert.match(fn, /^window\.__s7aSetOverlayPlaybackRate = /u);
        events.push("install");
        globalThis.window.__s7aSetOverlayPlaybackRate = (target, rate) =>
          setOverlayPlaybackRate(target, rate);
        return undefined;
      }
      return fn(arg);
    },
    keyboard: {
      async press(key) {
        events.push(["key", key]);
        if (key === "Escape") state.exiting = true;
      },
    },
    async waitForFunction(fn, arg) {
      const target = handles.get(arg) ?? arg;
      if (!fn(target) && animation.playbackRate === 1) {
        node.isConnected = false;
      }
      assert.ok(fn(target), "waitForFunction condition did not become true");
      return { async dispose() {} };
    },
    async emulateMedia({ media: next }) {
      state.media = next;
      events.push(["media", next]);
      if (dropOnPrint && next === "print") {
        node.isConnected = false;
        animation.playState = "idle";
      }
    },
    async screenshot({ path: capturePath }) {
      events.push(["screenshot", capturePath]);
      if (throwOnScreenshot) throw new Error("screenshot failed");
    },
  };
  const dialog = {
    async waitFor() {},
    locator: () => ({ async waitFor() {} }),
    async evaluate(fn) {
      return fn(node);
    },
    async elementHandle() {
      const handle = {
        async evaluate(fn) {
          return fn(node);
        },
        async dispose() {
          state.disposed = true;
        },
      };
      handles.set(handle, node);
      return handle;
    },
  };
  return {
    run: () => checkDrawerPrintMidExit(page, dialog, "mid-exit.png"),
    events,
    animation,
    state,
  };
}

test("checkDrawerPrintMidExit restores playbackRate to 1 and installs before Escape", async () => {
  await withMockedBrowserGlobals(async () => {
    const normal = setupMidExitCase();
    await normal.run();
    assert.deepEqual(normal.events, [
      "install",
      ["key", "Escape"],
      ["rate", 0.1, "screen"],
      ["media", "print"],
      ["screenshot", "mid-exit.png"],
      ["media", "screen"],
      ["rate", 1, "screen"],
    ]);
    assert.equal(normal.animation.playbackRate, 1);
    assert.equal(normal.state.disposed, true);
    assert.equal(normal.state.media, "screen");

    const failing = setupMidExitCase({ throwOnScreenshot: true });
    await assert.rejects(failing.run, /screenshot failed/u);
    assert.deepEqual(failing.events, [
      "install",
      ["key", "Escape"],
      ["rate", 0.1, "screen"],
      ["media", "print"],
      ["screenshot", "mid-exit.png"],
      ["media", "screen"],
      ["rate", 1, "screen"],
    ]);
    assert.equal(failing.animation.playbackRate, 1);
    assert.equal(failing.state.disposed, true);
    assert.equal(failing.state.media, "screen");

    const slowdownFailing = setupMidExitCase({ throwOnSlowdown: true });
    await assert.rejects(slowdownFailing.run, /slowdown failed/u);
    assert.deepEqual(slowdownFailing.events, [
      "install",
      ["key", "Escape"],
      ["rate", 0.1, "screen"],
      ["rate", 1, "screen"],
    ]);
    assert.equal(slowdownFailing.animation.playbackRate, 1);
    assert.equal(slowdownFailing.state.disposed, true);

    const droppedOnPrint = setupMidExitCase({ dropOnPrint: true });
    await droppedOnPrint.run();
    assert.deepEqual(droppedOnPrint.events, [
      "install",
      ["key", "Escape"],
      ["rate", 0.1, "screen"],
      ["media", "print"],
      ["screenshot", "mid-exit.png"],
      ["media", "screen"],
    ]);
    assert.equal(droppedOnPrint.state.disposed, true);
    assert.equal(droppedOnPrint.state.media, "screen");

    const warnings = [];
    const previousWarn = console.warn;
    console.warn = (...args) => warnings.push(args);
    try {
      const masked = setupMidExitCase({ throwOnScreenshot: true, throwOnRestore: true });
      await assert.rejects(masked.run, /screenshot failed/u);
      assert.equal(masked.state.disposed, true);
      assert.equal(masked.state.media, "screen");

      const restoreOnly = setupMidExitCase({ throwOnRestore: true });
      await assert.rejects(restoreOnly.run, /context destroyed/u);
      assert.equal(restoreOnly.state.disposed, true);
      assert.equal(warnings.length, 2);
    } finally {
      console.warn = previousWarn;
    }
  });
});
