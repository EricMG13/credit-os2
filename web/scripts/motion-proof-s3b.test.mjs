import assert from "node:assert/strict";
import { test } from "node:test";
import { assertReportHeightEnvelope } from "./motion-proof-s3b.mjs";

function makeFrames(rows) {
  return rows.map(([time, height, styleHeight]) => ({ time, height, styleHeight }));
}

// Reconstructed closing trace modelled on an Edge 159 run-record L589 run (4171 -> 0 px).
// Only four timestamps and the end heights were captured:
// t_f0 = 24.9 ms, t_firstStyle = 32.9 ms, t_lastInter = 234.0 ms, t_finish = 250.4 ms.
// The other rows are synthetic (16.7 ms steps, round heights), not captured values.
// Clocked from click (t = 0) this would measure 250.4 ms and fail 200 ± 3 * 16.7 = 50.1 ms;
// clocked from transition start (32.9 ms) the duration is 217.5 ms.
const runRecordL589 = makeFrames([
  [24.9, 4171, "auto"],
  [32.9, 4162.5, "4162.5px"],
  [49.6, 3680.4, "3680.4px"],
  [66.3, 2740.8, "2740.8px"],
  [83.0, 1785.2, "1785.2px"],
  [99.7, 1080.6, "1080.6px"],
  [116.4, 610.3, "610.3px"],
  [133.1, 315.4, "315.4px"],
  [149.8, 145.9, "145.9px"],
  [166.5, 58.2, "58.2px"],
  [183.2, 19.4, "19.4px"],
  [199.9, 5.1, "5.1px"],
  [216.6, 1.3, "1.3px"],
  [234.0, 0.56, "0.56px"],
  [250.4, 0, "0px"],
  [267.1, 0, "0px"],
]);

// Opening trace for history-modules (0 -> 52 px) over the 200 ms envelope.
const historyModulesOpen = makeFrames([
  [16.7, 0, "0px"],
  [33.4, 7.8, "7.8px"],
  [50.1, 18.4, "18.4px"],
  [66.8, 28.9, "28.9px"],
  [83.5, 37.2, "37.2px"],
  [100.2, 43.1, "43.1px"],
  [116.9, 47.0, "47.0px"],
  [133.6, 49.5, "49.5px"],
  [150.3, 50.9, "50.9px"],
  [167.0, 51.6, "51.6px"],
  [183.7, 51.9, "51.9px"],
  [200.4, 51.97, "51.97px"],
  [217.1, 51.99, "51.99px"],
  [233.8, 52, "auto"],
  [250.5, 52, "auto"],
]);

test("passes on the reconstructed Edge 159 run-record L589 trace when clocked from transition start", () => {
  assertReportHeightEnvelope(runRecordL589, 4171, 0, "auto");
});

test("detects transition start from inline styleHeight when layout height rounds to before", () => {
  const subpixelStart = runRecordL589.map((frame, index) =>
    index === 1 ? { ...frame, height: 4171, styleHeight: "4170.95px" } : frame,
  );
  assertReportHeightEnvelope(subpixelStart, 4171, 0, "auto");
});

test("passes on a 52 px history-modules opening trace", () => {
  assertReportHeightEnvelope(historyModulesOpen, 0, 52, "0px");
});

test("rejects a fast 100 ms ease", () => {
  const fast = makeFrames([
    [16.7, 0, "0px"],
    [33.4, 15, "15px"],
    [50.1, 45, "45px"],
    [66.8, 72, "72px"],
    [83.5, 89, "89px"],
    [100.2, 97, "97px"],
    [116.9, 99.4, "99.4px"],
    [133.6, 100, "auto"],
    [150.3, 100, "auto"],
  ]);
  assert.throws(() => assertReportHeightEnvelope(fast, 0, 100, "0px"), /200 ms envelope/u);
});

test("rejects a slow 320 ms ease", () => {
  const rows = [[16.7, 0, "0px"]];
  for (let i = 0; i < 19; i++) {
    const time = 33.4 + i * 16.7;
    const height = Number(((1 - (1 - (i + 1) / 20) ** 2) * 100).toFixed(2));
    rows.push([Number(time.toFixed(1)), height, `${height}px`]);
  }
  rows.push([353.4, 100, "auto"], [370.1, 100, "auto"]);
  assert.throws(
    () => assertReportHeightEnvelope(makeFrames(rows), 0, 100, "0px"),
    /200 ms envelope/u,
  );
});

test("rejects an instant jump with no intermediate frames", () => {
  const instant = makeFrames([
    [16.7, 0, "0px"],
    [33.4, 200, "auto"],
    [50.1, 200, "auto"],
  ]);
  assert.throws(
    () => assertReportHeightEnvelope(instant, 0, 200, "0px"),
    /Height must ease through intermediate values/u,
  );
});

test("rejects a trace that never settles to after", () => {
  const unsettled = runRecordL589.slice(0, 14);
  assert.throws(() => assertReportHeightEnvelope(unsettled, 4171, 0, "auto"), /200 ms envelope/u);
});
