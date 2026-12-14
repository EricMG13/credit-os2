import assert from "node:assert/strict";
import { test } from "node:test";
import { adminFixture, assertHeightEnvelope } from "./motion-proof-s5a.mjs";

async function runSettingsRoute(html) {
  const routes = new Map();
  const page = {
    route(url, handler) {
      routes.set(url, handler);
    },
  };
  const settingsUrl = await adminFixture(page, "http://127.0.0.1:4173");
  const handler = routes.get(settingsUrl);
  assert.ok(handler, "adminFixture must register the /settings?s5a=admin route");

  let fulfilled;
  await handler({
    async fetch() {
      return {
        ok: () => true,
        text: async () => html,
        headers: () => ({ "content-length": "123", "content-type": "text/html" }),
      };
    },
    async fulfill(payload) {
      fulfilled = payload;
    },
  });
  return fulfilled;
}

test("adminFixture rewrites credit-os-mode from synthetic to live and sets credit-os-sign-in to on", async () => {
  const baseHtml =
    '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="style-src \'self\';" /><meta name="credit-os-mode" content="synthetic"></head><body></body></html>';
  const fulfilled = await runSettingsRoute(baseHtml);

  assert.doesNotMatch(fulfilled.body, /name="credit-os-mode"\s+content="synthetic"/u);
  assert.match(fulfilled.body, /<meta\b[^>]*name="credit-os-mode"\s+content="live"/u);
  assert.match(fulfilled.body, /<meta\b[^>]*name="credit-os-sign-in"\s+content="on"/u);
  assert.equal("content-length" in fulfilled.headers, false);
});

test("adminFixture replaces existing credit-os-sign-in=off and synthetic mode", async () => {
  const htmlWithSignIn =
    '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="style-src \'self\';" /><meta name="credit-os-mode" content="synthetic" /><meta name="credit-os-sign-in" content="off" /></head><body></body></html>';
  const fulfilled = await runSettingsRoute(htmlWithSignIn);

  assert.doesNotMatch(fulfilled.body, /content="synthetic"/u);
  assert.doesNotMatch(fulfilled.body, /content="off"/u);
  assert.match(fulfilled.body, /<meta\b[^>]*name="credit-os-mode"\s+content="live"/u);
  assert.match(fulfilled.body, /<meta\b[^>]*name="credit-os-sign-in"\s+content="on"/u);
});

const TICK_60HZ = 16.699999999999932;

function makeFrames(rows) {
  return rows.map(([time, height, styleHeight]) => ({ time, height, styleHeight }));
}

function easeProgress(step, totalSteps) {
  return 1 - (1 - step / totalSteps) ** 2;
}

// Causal Edge S5a opening trace (0 -> 450 px):
// t0 = 20.5 ms (pre-transition frame), t1 = 37.2 ms (54.0 px), 60 Hz steps, settling at 237.2 ms.
const edgeS5aOpen = (() => {
  const rows = [
    [20.5, 0, "0px"],
    [37.2, 54.0, "54px"],
  ];
  for (let i = 1; i <= 11; i++) {
    const height = Number((54 + (450 - 54) * easeProgress(i, 12)).toFixed(2));
    rows.push([37.2 + i * TICK_60HZ, height, `${height}px`]);
  }
  rows.push([237.2, 450, "auto"], [237.2 + TICK_60HZ, 450, "auto"]);
  return makeFrames(rows);
})();

test("passes on causal Edge S5a opening trace clocked from transition start", () => {
  assertHeightEnvelope(edgeS5aOpen, 0, 450, "0px", "Optional portfolios");
});

test("detects closing subpixel styleHeight start and enforces 0.1 ms rounded 3*tick boundary", () => {
  const closingRows = [
    [20.5, 450, "auto"],
    [37.2, 450, "449.95px"],
  ];
  for (let i = 1; i <= 11; i++) {
    const height = Number((450 * (1 - easeProgress(i, 12))).toFixed(2));
    closingRows.push([37.2 + i * TICK_60HZ, height, `${height}px`]);
  }
  closingRows.push([237.2, 0, "0px"], [237.2 + TICK_60HZ, 0, "0px"]);
  assertHeightEnvelope(makeFrames(closingRows), 450, 0, "auto", "Optional portfolios");

  const boundaryRows = [
    [20.5, 0, "0px"],
    [37.2, 30, "30px"],
  ];
  for (let i = 1; i <= 14; i++) {
    const height = Number((30 + (450 - 30) * easeProgress(i, 15)).toFixed(2));
    boundaryRows.push([37.2 + i * TICK_60HZ, height, `${height}px`]);
  }
  const atLimit = makeFrames([
    ...boundaryRows,
    [37.2 + 250.1, 450, "auto"],
    [37.2 + 250.1 + TICK_60HZ, 450, "auto"],
  ]);
  assertHeightEnvelope(atLimit, 0, 450, "0px", "Boundary 250.1ms");

  const pastLimit = makeFrames([
    ...boundaryRows,
    [37.2 + 250.2, 450, "auto"],
    [37.2 + 250.2 + TICK_60HZ, 450, "auto"],
  ]);
  assert.throws(
    () => assertHeightEnvelope(pastLimit, 0, 450, "0px", "Boundary 250.2ms"),
    /200 ms envelope/u,
  );
});

test("rejects fast, slow, instant jump, and unsettled traces", () => {
  const fast = makeFrames([
    [16.7, 0, "0px"],
    [33.4, 70, "70px"],
    [50.1, 180, "180px"],
    [66.8, 300, "300px"],
    [83.5, 390, "390px"],
    [100.2, 435, "435px"],
    [116.9, 448, "448px"],
    [133.6, 450, "auto"],
    [150.3, 450, "auto"],
  ]);
  assert.throws(() => assertHeightEnvelope(fast, 0, 450, "0px", "Fast"), /200 ms envelope/u);

  const slowRows = [[16.7, 0, "0px"]];
  for (let i = 0; i < 19; i++) {
    const time = 33.4 + i * 16.7;
    const height = Number((450 * easeProgress(i + 1, 20)).toFixed(2));
    slowRows.push([Number(time.toFixed(1)), height, `${height}px`]);
  }
  slowRows.push([353.4, 450, "auto"], [370.1, 450, "auto"]);
  assert.throws(
    () => assertHeightEnvelope(makeFrames(slowRows), 0, 450, "0px", "Slow"),
    /200 ms envelope/u,
  );

  const instant = makeFrames([
    [16.7, 0, "0px"],
    [33.4, 450, "auto"],
    [50.1, 450, "auto"],
  ]);
  assert.throws(() => assertHeightEnvelope(instant, 0, 450, "0px", "Instant"), /intermediate/u);

  const unsettled = edgeS5aOpen.slice(0, 13);
  assert.throws(
    () => assertHeightEnvelope(unsettled, 0, 450, "0px", "Unsettled"),
    /200 ms envelope/u,
  );
});
