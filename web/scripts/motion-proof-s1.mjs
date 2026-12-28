import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";
import { reducedState } from "./motion-probe.mjs";

// Reuse the PNG decoder bundled with the pinned Playwright version.
const { PNG } = createRequire(import.meta.resolve("playwright"))("playwright-core/lib/utilsBundle");
const marker = "[data-motion]";
const settleLimitMs = 500; // D819 limit from the first committed frame (D839), plus two measured frames in the checks (D886, amending D856).
const printSettleLimitMs = settleLimitMs + 1000 / 60; // Print does not sample a trace (D856).
const mediaSettleTimeoutMs = 1000;
const tolerance = 1; // CSS pixel tolerance for comparisons with fractional layout boxes.

function near(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y) <= tolerance;
}

async function checkTravel(control, from, to, attr, reduced, otherControl) {
  assert.equal(
    await from.locator(marker).count(),
    1,
    "expected a Motion marker in the current item",
  );
  await to.scrollIntoViewIfNeeded();
  const result = await to.evaluate(
    async (item, { root, other, marker, attr }) => {
      function position(control) {
        const node = control.querySelector(marker);
        if (!node) return null;
        const box = node.getBoundingClientRect();
        const origin = control.getBoundingClientRect();
        const { transform } = getComputedStyle(node);
        return {
          x: box.x + box.width / 2 - origin.x,
          y: box.y + box.height / 2 - origin.y,
          still: transform === "none" || new DOMMatrixReadOnly(transform).isIdentity,
        };
      }
      const before = position(root);
      const otherBefore = other && position(other);
      const trace = [];
      const value = attr === "aria-current" ? "page" : "true";
      // The shared sampler waits for the actual selection to commit (D729).
      const commit = new MutationObserver(() => {
        if (item.getAttribute(attr) === value) root.dataset.sceneState = value;
      });
      commit.observe(item, { attributes: true, attributeFilter: [attr] });
      let active = true;
      const next = () =>
        requestAnimationFrame((frame) => {
          const committed = item.getAttribute(attr) === value;
          setTimeout(() => record(frame, committed), 0);
        });
      function record(frame, committed) {
        if (!active) return;
        trace.push({
          frame,
          committed,
          point: position(root),
          other: other && position(other),
        });
        next();
      }
      try {
        const trigger = {
          click() {
            item.click();
            next();
          },
        };
        const sample = await window.__motionProbe.sample(root, trigger, { markedOnly: true });
        return { before, otherBefore, trace, sample };
      } finally {
        active = false;
        commit.disconnect();
        delete root.dataset.sceneState;
      }
    },
    {
      root: await control.elementHandle(),
      other: otherControl && (await otherControl.elementHandle()),
      marker,
      attr,
    },
  );
  const { before, otherBefore, trace, sample } = result;
  assert.ok(sample.settled);
  assert.deepEqual(sample.atRest, []);
  assert.equal(sample.last.length, 1);
  assert.equal(await to.locator(marker).count(), 1, "marker reached the new selection");
  const [box, item] = await Promise.all([to.locator(marker).boundingBox(), to.boundingBox()]);
  assert.ok(
    box?.width && box.height && item,
    "both the marker and the new item have visible boxes",
  );
  const centerX = box.x + box.width / 2;
  const centerY = box.y + box.height / 2;
  assert.ok(
    centerX >= item.x &&
      centerX <= item.x + item.width &&
      centerY >= item.y &&
      centerY <= item.y + item.height + tolerance,
    "the marker is painted within the new item",
  );
  if (otherControl) {
    assert.ok(otherBefore?.still);
    assert.ok(
      trace.every(({ other }) => other?.still && near(other, otherBefore)),
      "the other chart must keep its own marker",
    );
  }
  if (reduced) {
    assert.equal(sample.first.length, 1);
    assert.equal(reducedState(sample), "still", "no movement after the first committed frame");
    return { frames: sample.frames };
  }
  const end = trace.at(-1)?.point;
  assert.ok(before && end?.still && !near(before, end), "the marker reached a new position");
  const distance = Math.hypot(end.x - before.x, end.y - before.y);
  const points = trace.map(({ point }) => point).filter(Boolean);
  const pathLength = ({ x, y }) =>
    Math.hypot(x - before.x, y - before.y) + Math.hypot(x - end.x, y - end.y);
  assert.ok(
    points.every((point) => pathLength(point) <= distance * 1.4 + tolerance),
    "marker stayed near its own path, allowing spring overshoot",
  );
  assert.ok(
    points.some(
      (point) =>
        !point.still &&
        !near(before, point) &&
        !near(end, point) &&
        pathLength(point) <= distance + tolerance,
    ),
    "marker passed through an intermediate position",
  );
  const moving = trace.findLastIndex(({ point }) => !point?.still || !near(point, end));
  const firstCommitted = trace.find(({ committed }) => committed);
  const settleMs = trace[moving + 1].frame - firstCommitted.frame;
  const intervals = trace
    .slice(1)
    .map(({ frame }, index) => frame - trace[index].frame)
    .sort((a, b) => a - b);
  const middle = (intervals.length - 1) / 2;
  const frameInterval = (intervals[Math.floor(middle)] + intervals[Math.ceil(middle)]) / 2;
  // Two measured frame intervals preserve whole 0.1 ms ticks even when the median lands on a half tick.
  const settleTicks = Math.round(settleMs * 10);
  const limitTicks = Math.round(settleLimitMs * 10) + Math.round(frameInterval * 20);
  assert.ok(
    settleTicks <= limitTicks,
    `marker settled ${settleMs.toFixed(1)} ms after the first committed frame (limit ${settleLimitMs} ms plus two ${frameInterval.toFixed(1)} ms measured frame intervals)`,
  );
  return { frames: sample.frames, settleMs };
}

export async function startPrint(page, target) {
  const selected = target.and(page.locator('[aria-current="page"]'));
  await Promise.all([
    selected.waitFor({ state: "attached" }),
    target.evaluate(
      async (item, { marker, printSettleLimitMs }) => {
        // Motion reads performance.now() in every batch, so a stopped clock holds the glide while
        // animation frames, polling and screenshots keep working. The caller restores it.
        window.__s1PrintActive = true;
        let now = performance.now();
        performance.now = () => now;
        try {
          item.click();
          let firstFrame;
          let previous;
          while (window.__s1PrintActive) {
            now += 1000 / 60;
            await new Promise(requestAnimationFrame);
            if (!window.__s1PrintActive) return;
            if (firstFrame !== undefined && now - firstFrame >= printSettleLimitMs) break;
            if (item.getAttribute("aria-current") !== "page") continue;
            firstFrame ??= now;
            const transform = item.querySelector(marker)?.style.transform;
            const moving =
              transform && transform !== "none" && !new DOMMatrixReadOnly(transform).isIdentity;
            // The marker has moved between two frames, so it is mid-glide rather than a one-frame flash.
            if (moving && previous && transform !== previous) return;
            previous = moving ? transform : undefined;
          }
          throw new Error("Print proof did not catch a marker in flight");
        } catch (error) {
          delete performance.now;
          throw error;
        }
      },
      { marker, printSettleLimitMs },
    ),
  ]);
}

function bottomRow(image, box) {
  // Match the enclosing rectangle used by Playwright's CSS-scale element screenshots.
  const left = Math.floor(box.x + 1e-3);
  const right = Math.ceil(box.x + box.width - 1e-3);
  const top = Math.floor(box.y + 1e-3);
  const bottom = Math.ceil(box.y + box.height - 1e-3);
  assert.ok(
    left >= 0 &&
      top >= 0 &&
      right <= image.width &&
      bottom <= image.height &&
      right > left &&
      bottom > top,
    "the entire item must be in the retained screenshot",
  );
  const start = (bottom - 1) * image.width;
  return image.data.subarray(4 * (start + left), 4 * (start + right));
}

function pixelLuminance(pixels, offset) {
  const linear = (byte) => {
    const channel = byte / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  };
  return (
    0.2126 * linear(pixels[offset]) +
    0.7152 * linear(pixels[offset + 1]) +
    0.0722 * linear(pixels[offset + 2])
  );
}

function selectionContrast(selected, unselected) {
  // All three markers paint a bottom stroke. Compare its middle half across item widths
  // so text, rounded corners and isolated antialiased pixels cannot stand in for the stroke.
  const selectedWidth = selected.length / 4;
  const unselectedWidth = unselected.length / 4;
  const samples = Math.floor(Math.min(selectedWidth, unselectedWidth) / 2);
  let minimum = Infinity;
  for (let index = 0; index < samples; index++) {
    const fraction = 0.25 + (index + 0.5) / (2 * samples);
    const offset = 4 * Math.floor(fraction * selectedWidth);
    const on = pixelLuminance(selected, offset);
    const off = pixelLuminance(unselected, 4 * Math.floor(fraction * unselectedWidth));
    minimum = Math.min(minimum, (Math.max(on, off) + 0.05) / (Math.min(on, off) + 0.05));
  }
  assert.ok(samples > 0, "selection contrast requires two nonempty item crops");
  return minimum;
}

async function waitForMediaSettle(page, selection, unselected) {
  const settled = await page.waitForFunction(
    ({ selected, other, marker }) => {
      const measured = new Set(selected.querySelectorAll(marker));
      for (const item of [selected, other]) {
        for (let host = item; host; host = host.parentElement) measured.add(host);
      }
      return !document
        .getAnimations()
        .some(
          (animation) =>
            (animation instanceof CSSTransition || animation instanceof CSSAnimation) &&
            (animation.pending || animation.playState === "running") &&
            measured.has(animation.effect?.target),
        );
    },
    {
      selected: await selection.elementHandle(),
      other: await unselected.elementHandle(),
      marker,
    },
    { timeout: mediaSettleTimeoutMs },
  );
  await settled.dispose();
}

export async function captureMedia(
  page,
  item,
  neighbour,
  name,
  artifacts,
  printPair,
  mediaList = ["forced-colours", "print"],
) {
  for (const media of mediaList) {
    const printing = media === "print";
    const [selection, unselected] = printing && printPair ? printPair : [item, neighbour];
    const glide = Boolean(printing && printPair);
    try {
      if (glide) await startPrint(page, selection);
      await page.emulateMedia(printing ? { media: "print" } : { forcedColors: "active" });
      const state = await selection.locator(marker).evaluate(
        (node, { glide, printing }) => {
          const style = getComputedStyle(node);
          return {
            visible: node.checkVisibility({ visibilityProperty: true }),
            still:
              style.opacity === "1" &&
              (style.transform === "none" || new DOMMatrixReadOnly(style.transform).isIdentity),
            issues: printing ? window.__motionProbe.printIssues(document.body).issues : [],
            inFlight:
              !glide ||
              (!["", "none"].includes(node.style.transform) &&
                !new DOMMatrixReadOnly(node.style.transform).isIdentity),
          };
        },
        { glide, printing },
      );
      assert.deepEqual(state, { visible: true, still: true, issues: [], inFlight: true }, media);
      await selection.scrollIntoViewIfNeeded();
      await unselected.scrollIntoViewIfNeeded();
      await waitForMediaSettle(page, selection, unselected);
      const [selectedBox, unselectedBox] = await Promise.all([
        selection.boundingBox(),
        unselected.boundingBox(),
      ]);
      assert.ok(selectedBox && unselectedBox, `${name} ${media}: expected both item boxes`);
      const image = PNG.sync.read(
        await page.screenshot({
          path: path.join(artifacts, name + "-" + media + ".png"),
          scale: "css",
        }),
      );
      if (glide)
        assert.ok(
          await selection
            .locator(marker)
            .evaluate(
              (node) =>
                !["", "none"].includes(node.style.transform) &&
                !new DOMMatrixReadOnly(node.style.transform).isIdentity,
            ),
          `${name} print: the screenshot was taken after the glide ended`,
        );
      const contrast = selectionContrast(
        bottomRow(image, selectedBox),
        bottomRow(image, unselectedBox),
      );
      assert.ok(
        contrast >= 3,
        `${name} ${media}: selection stroke contrast ${contrast.toFixed(2)}:1 < 3:1`,
      );
      if (printing) {
        assert.ok(
          await selection.evaluate(
            (item, marker) =>
              [item, ...item.querySelectorAll(marker)].every((node) => {
                const style = getComputedStyle(node);
                const { backgroundColor } = style;
                // Computed colors serialize alpha as an rgba() argument or after a slash.
                const transparent =
                  backgroundColor === "transparent" ||
                  /(?:^rgba\(.*,\s*|\/\s*)0(?:\.0+)?%?\)$/.test(backgroundColor);
                return (
                  transparent ||
                  style.printColorAdjust === "exact" ||
                  style.getPropertyValue("-webkit-print-color-adjust") === "exact"
                );
              }),
            marker,
          ),
          `${name} print: a selection marker or item with a background needs print-color-adjust: exact`,
        );
      }
    } finally {
      if (!page.isClosed()) {
        await page.emulateMedia({ media: "screen", forcedColors: "none" });
        // Drop the stopped clock so the own property stops shadowing Performance.prototype.now.
        if (glide) {
          await page.evaluate(() => {
            window.__s1PrintActive = false;
            delete performance.now;
          });
        }
      }
    }
  }
}

async function atRest(page) {
  const screen = await page.evaluate(async () => {
    const probe = window.__motionProbe;
    const { settled, atRest } = await probe.sample(document.body, undefined, { markedOnly: true });
    return { settled, atRest, ...probe.diagnostics };
  });
  assert.deepEqual(screen, { csp: [], styleElementsAdded: 0, atRest: [], settled: true });
  return screen;
}

async function checkScene(page, reportUrl, name, reduced, artifacts) {
  await page.goto(new URL("#overview", reportUrl).href);
  const nav = page.getByRole("navigation", { name: "Report sections" });
  const section = (name) => nav.getByRole("link", { name, exact: true });
  const overview = section("Overview");
  const forecast = section("Forecast");
  const evidence = section("Evidence");
  await overview.waitFor();
  const report = [
    await checkTravel(nav, overview, forecast, "aria-current", reduced),
    await checkTravel(nav, forecast, evidence, "aria-current", reduced),
  ];
  if (!reduced)
    await captureMedia(page, evidence, forecast, name + "-report", artifacts, [
      overview,
      section("Changes"),
    ]);
  const reportRest = await atRest(page);

  await page.goto(new URL("#modules/CP-2E", reportUrl).href);
  const rate = page.getByRole("group", { name: "Rate sensitivity: figure or table" });
  const debt = page.getByRole("group", {
    name: "Hedged and unhedged floating-rate debt: figure or table",
  });
  const figure = rate.getByRole("button", { name: "Figure", exact: true });
  const table = rate.getByRole("button", { name: "Table", exact: true });
  await page.getByRole("list", { name: /^Added annual interest by rate shock/u }).waitFor();
  await page.getByRole("img", { name: /^Floating-rate debt:/u }).waitFor();
  const chart = await checkTravel(rate, figure, table, "aria-pressed", reduced, debt);
  if (!reduced) await captureMedia(page, table, figure, name + "-chart", artifacts);
  const chartRest = await atRest(page);

  await page.goto(new URL("/coverage", reportUrl).href);
  await page.getByRole("button", { name: "Filters", exact: true }).click();
  const tabs = page.getByRole("tablist", { name: "Filter categories" });
  const scope = tabs.getByRole("tab", { name: "Quick & Scope" });
  const financials = tabs.getByRole("tab", { name: "Financials" });
  await scope.waitFor();
  const underline = await checkTravel(tabs, scope, financials, "aria-selected", reduced);
  if (!reduced) await captureMedia(page, financials, scope, name + "-tabs", artifacts);
  return { report, chart, underline, atRest: [reportRest, chartRest, await atRest(page)] };
}

async function buildShiftFixture() {
  // Use the esbuild already installed for Vite, including when it isn't hoisted.
  const { build } = createRequire(import.meta.resolve("vite"))("esbuild");
  const { outputFiles } = await build({
    stdin: {
      loader: "tsx",
      resolveDir: path.resolve(import.meta.dirname, ".."),
      contents: `
        import { useState } from "react";
        import { createRoot } from "react-dom/client";
        import { Segmented } from "@/components/kit/Segmented";
        import { Tabs, TabList, Tab, TabPanel } from "@/components/application/tabs/tabs";
        import { ReportNav } from "@/pages/connected/ReportLibrary";

        const segments = [{ key: "figure", label: "Figure" }, { key: "table", label: "Table" }];
        function App() {
          const [shifted, setShifted] = useState(false);
          const [view, setView] = useState("figure");
          const [tab, setTab] = useState("one");
          const [reportTab, setReportTab] = useState("changes");
          return (
            <>
              <button id="shift" onClick={() => setShifted(true)}>Insert banner</button>
              {shifted && <div style={{ height: 80 }} />}
              <div id="segmented">
                <Segmented label="View" segments={segments} current={view} onSelect={setView} />
              </div>
              <div id="tabs">
                <Tabs selectedKey={tab} onSelectionChange={(key) => setTab(String(key))}>
                  <TabList type="underline"><Tab id="one">One</Tab><Tab id="two">Two</Tab></TabList>
                  <TabPanel id="one">First panel</TabPanel>
                  <TabPanel id="two">Second panel</TabPanel>
                </Tabs>
              </div>
              <div id="report-nav" onClick={(event) => {
                const link = event.target.closest("a");
                if (!link) return;
                event.preventDefault();
                setReportTab(link.hash.slice(1));
              }}>
                <ReportNav tab={reportTab} />
              </div>
            </>
          );
        }
        createRoot(document.getElementById("root")).render(<App />);
      `,
    },
    alias: { "@": path.resolve(import.meta.dirname, "../src") },
    plugins: [
      {
        name: "report-nav-fixture",
        setup(build) {
          // Expose the private component only in this test bundle.
          build.onLoad({ filter: /\/ReportLibrary\.tsx$/ }, async ({ path: filename }) => ({
            contents: (await readFile(filename, "utf8")) + "\nexport { ReportNav };\n",
            loader: "tsx",
            resolveDir: path.dirname(filename),
          }));
        },
      },
    ],
    bundle: true,
    format: "iife",
    jsx: "automatic",
    define: { "process.env.NODE_ENV": '"production"' },
    outdir: path.resolve(import.meta.dirname, "../dist"),
    write: false,
  });
  return outputFiles.find(({ path }) => path.endsWith(".js")).text;
}

async function checkUnrelatedLayoutShift(context) {
  const bundle = await buildShiftFixture();
  const page = await context.newPage();
  try {
    await page.setViewportSize({ width: 1000, height: 700 });
    await page.emulateMedia({ reducedMotion: "no-preference" });
    const html = `<!doctype html><style>
      body { margin: 20px; font: 14px system-ui; }
      #segmented [role=group] { display: flex; gap: 2px; width: fit-content; isolation: isolate; }
      #segmented button { position: relative; padding: 6px 12px; border: 1px solid transparent; }
      #segmented [data-motion] { position: absolute; inset: -1px; background: #eee; }
      #tabs [role=tablist] { display: flex; gap: 12px; }
      #tabs [role=tab] { position: relative; padding: 6px 2px; border-bottom: 2px solid transparent; }
      #tabs [data-motion] { position: absolute; inset: auto 0 -2px; height: 2px; background: blue; }
      #report-nav nav { display: flex; gap: 12px; }
      #report-nav a { position: relative; padding: 6px 2px; border-bottom: 2px solid transparent; }
      #report-nav [data-motion] { position: absolute; inset: auto 0 -2px; height: 2px; background: blue; }
    </style><div id="root"></div>`;
    await page.goto(`data:text/html,${encodeURIComponent(html)}`);
    await page.addScriptTag({ content: bundle });

    const group = page.getByRole("group", { name: "View" });
    const tabs = page.getByRole("tablist");
    const nav = page.getByRole("navigation", { name: "Report sections" });
    const changes = nav.getByRole("link", { name: "Changes", exact: true });
    await group.getByRole("button", { name: "Figure" }).locator(marker).waitFor();
    await tabs.getByRole("tab", { name: "One" }).locator(marker).waitFor();
    await changes.locator(marker).waitFor();
    const positiveControls = {
      segmented: await checkTravel(
        group,
        group.getByRole("button", { name: "Figure" }),
        group.getByRole("button", { name: "Table" }),
        "aria-pressed",
        false,
      ),
      tabs: await checkTravel(
        tabs,
        tabs.getByRole("tab", { name: "One" }),
        tabs.getByRole("tab", { name: "Two" }),
        "aria-selected",
        false,
      ),
      reportNav: await checkTravel(
        nav,
        changes,
        nav.getByRole("link", { name: "Overview", exact: true }),
        "aria-current",
        false,
      ),
    };

    const shift = await page.evaluate(async (marker) => {
      const measure = (root, selected) => {
        const control = document.querySelector(root);
        const item = control.querySelector(selected);
        return () => {
          if (control.querySelector(selected) !== item)
            throw new Error(`${root} changed selection`);
          const mark = control.querySelector(marker).getBoundingClientRect();
          const box = item.getBoundingClientRect();
          return { dx: mark.left - box.left, dy: mark.top - box.top, top: box.top };
        };
      };
      const controls = [
        measure("#segmented", 'button[aria-pressed="true"]'),
        measure("#tabs", '[role="tab"][aria-selected="true"]'),
        measure("#report-nav", 'a[aria-current="page"]'),
      ];
      const before = controls.map((read) => read());
      document.querySelector("#shift").click();
      const frames = [];
      for (let frame = 0; frame < 30; frame++) {
        await new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));
        frames.push(controls.map((read) => read()));
      }
      return before.map((base, index) => ({
        itemMovedPx: frames.at(-1)[index].top - base.top,
        maxMarkerDetachPx: Math.max(
          ...frames.map((frame) =>
            Math.hypot(frame[index].dx - base.dx, frame[index].dy - base.dy),
          ),
        ),
        frames: frames.length,
      }));
    }, marker);
    const [segmented, underline, reportNav] = shift;
    const measurements = { segmented, tabs: underline, reportNav };
    assert.ok(
      shift.every(({ itemMovedPx }) => Math.abs(itemMovedPx - 80) <= tolerance),
      `all selected items must move 80 px: ${JSON.stringify(measurements)}`,
    );
    assert.ok(
      shift.every(({ maxMarkerDetachPx }) => maxMarkerDetachPx <= tolerance),
      `markers must stay within 1 px of their selected items: ${JSON.stringify(measurements)}`,
    );
    return { ...measurements, positiveControls };
  } finally {
    await page.close();
  }
}

// Uses the published Northbridge run and authenticated context from connected-proof.mjs.
// The caller's context already enforces loopback-only requests and installs the shared probe.
export async function checkMotionS1(context, { endpoint, run, artifacts, channel }) {
  const results = { unrelatedLayoutShift: await checkUnrelatedLayoutShift(context) };
  const url = new URL(`/report/${run}`, endpoint);
  for (const [theme, width] of [
    ["light", 1440],
    ["dim", 1440],
    ["dark", 1440],
    ["light", 1024],
  ]) {
    for (const reduced of [false, true]) {
      const name = `${channel}-s1-${theme}-${width}-${reduced ? "reduce" : "default"}`;
      const page = await context.newPage();
      try {
        await page.setViewportSize({ width, height: 1080 });
        await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
        await page.addInitScript((theme) => localStorage.setItem("credit-os:theme", theme), theme);
        results[name] = await checkScene(page, url, name, reduced, artifacts);
      } finally {
        await page.close();
      }
    }
  }
  return results;
}
