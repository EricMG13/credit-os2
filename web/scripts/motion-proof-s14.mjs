import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { build } from "vite";
import * as tokens from "../src/motion/tokens.ts";
import { readConnectedAsset } from "./connected-static.mjs";
import { motionState, reducedState } from "./motion-probe.mjs";

const web = path.resolve(import.meta.dirname, "..");
const fontsDir = path.join(web, "public", "fonts");
const mountTimeoutMs = 15000;
const scrollViewportHeight = 600;
const tiles = "main section.cs-report-tile";
const forecast = 'section[aria-label="Net leverage path"] svg[role="img"]';
const portfolio = 'section[aria-label="Portfolio limits"] [data-exposure="2.37%"]';
const overview = 'section[aria-labelledby="overview-title"] .cs-bento';
const swapped = "#s14-swap-plot";
const inFlight = "#s14-mid-plot";
const unseen = "#s14-unseen-plot";
const matrix = [
  ["light", 1440],
  ["dim", 1440],
  ["dark", 1440],
  ["light", 1024],
];

// A separate entry exercises real ChartFrame and CrossFade consumers beneath the connected CSP.
// The fixed spacer makes the never-intersected print case independent of report length.
const fixtureEntry = `
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { ChartFrame } from "./components/chart/ChartFrame";
import { CrossFade } from "./motion/CrossFade";
import { MotionRoot } from "./motion/MotionRoot";
import "./index.css";

function Plot({ id, title }) {
  return <ChartFrame title={title}>
    {() => <svg id={id} role="img" aria-label={title} width="300" height="48">
      <text x="12" y="30">1.23×</text>
    </svg>}
  </ChartFrame>;
}

function Scene() {
  const [ready, setReady] = useState(false);
  return <MotionRoot>
    <main>
      <button type="button" onClick={() => setReady(true)}>Show swapped plot</button>
      <CrossFade stateKey={ready ? "ready" : "loading"}>
        {ready ? <CrossFade stateKey="nested">
          <Plot id="s14-swap-plot" title="Swapped plot" />
        </CrossFade> : <p>Loading comparison</p>}
      </CrossFade>
      <Plot id="s14-mid-plot" title="Print during draw-in" />
      <div aria-hidden="true" style={{ height: "200vh" }} />
      <Plot id="s14-unseen-plot" title="Below the fold" />
    </main>
  </MotionRoot>;
}

createRoot(document.getElementById("root")).render(<Scene />);
`;

export async function buildChartFixture() {
  const input = path.join(web, "src", "__motion-proof-s14.tsx");
  const { output } = await build({
    root: web,
    configFile: path.join(web, "vite.connected.config.ts"),
    logLevel: "error",
    plugins: [
      {
        name: "s14-fixture",
        resolveId: (id) => (id === input ? input : null),
        load: (id) => (id === input ? fixtureEntry : null),
      },
    ],
    build: { write: false, rollupOptions: { input } },
  });
  const entry = output.find((item) => item.type === "chunk" && item.isEntry);
  const css = output.find((item) => item.fileName.endsWith(".css"));
  assert.ok(entry && css, "S14 fixture emits an external entry and stylesheet");
  const html = (await readFile(path.join(web, "connected.html"), "utf8"))
    .replace("</head>", `<link rel="stylesheet" href="./${css.fileName}" />\n  </head>`)
    .replace("/src/connected-main.tsx", `./${entry.fileName}`);
  const files = new Map(output.map((item) => [item.fileName, item]));
  files.set("assets/theme-init.js", {
    type: "asset",
    source: await readFile(path.join(web, "public/assets/theme-init.js")),
  });
  return { html, files };
}

export async function serveChartFixture(page, endpoint, { html, files }) {
  const url = new URL("/__motion-proof-s14/", endpoint);
  const routeErrors = [];
  await page.route(`${url.href}**`, async (route) => {
    const requestUrl = route.request().url();
    try {
      const parsed = new URL(requestUrl);
      if (parsed.origin !== url.origin || !parsed.pathname.startsWith(url.pathname)) {
        throw new Error(`unexpected S14 fixture route ${requestUrl}`);
      }
      const name = parsed.pathname.slice(url.pathname.length);
      if (name === "") {
        await route.fulfill({ contentType: "text/html", body: html });
        return;
      }
      if (name.startsWith("fonts/")) {
        const asset = readConnectedAsset(fontsDir, name.slice("fonts/".length));
        assert.equal(asset.status, 200, `unknown S14 fixture font ${parsed.pathname}`);
        assert.equal(asset.extension, ".woff2", `disallowed S14 fixture font ${parsed.pathname}`);
        await route.fulfill({ contentType: "font/woff2", body: asset.body });
        return;
      }
      const file = files.get(name);
      assert.ok(file, `unknown S14 fixture asset ${parsed.pathname}`);
      const contentType = {
        ".css": "text/css",
        ".js": "text/javascript",
        ".svg": "image/svg+xml",
        ".woff2": "font/woff2",
      }[path.extname(name)];
      assert.ok(contentType, `unhandled S14 fixture asset type for ${parsed.pathname}`);
      const raw = file.type === "chunk" ? file.code : file.source;
      const body = typeof raw === "string" ? raw : Buffer.from(raw);
      await route.fulfill({ contentType, body });
    } catch (error) {
      routeErrors.push(error instanceof Error ? error : new Error(String(error)));
      try {
        await route.abort("failed");
      } catch (abortError) {
        // Page or context may already be closing while aborting a failed route; log and record.
        console.error(`Failed to abort S14 fixture route ${requestUrl}`, abortError);
        routeErrors.push(abortError instanceof Error ? abortError : new Error(String(abortError)));
      }
    }
  });
  function assertServed() {
    if (routeErrors.length === 0) return;
    if (routeErrors.length === 1) throw routeErrors[0];
    throw new AggregateError(
      routeErrors,
      `S14 fixture route errors: ${routeErrors.map((error) => error.message).join("; ")}`,
    );
  }
  return { url, assertServed };
}

// Installed before navigation. Read the committed DOM before the first paint and sample the
// real browser frames. Retain WAAPI timing even if Playwright attaches after the effect ends.
export function watchMount({ selector, tileSelector, stillTile, kind, scroll, pauseSelector }) {
  const effects = new WeakMap();
  const animate = Element.prototype.animate;
  Element.prototype.animate = function (...args) {
    const animation = animate.apply(this, args);
    const keys = animation.effect.getKeyframes();
    const css = ["clipPath", "opacity"].find((property) => keys.some((key) => property in key));
    if (css) {
      const history = effects.get(this) ?? [];
      history.push({
        css,
        timing: animation.effect.getTiming(),
        keys: keys.map((key) => key[css]),
      });
      effects.set(this, history);
    }
    // Pause and seek the real native effect before it can finish, as in the S16a print proof.
    if (
      css === "clipPath" &&
      pauseSelector &&
      this === document.querySelector(pauseSelector)?.closest("[data-motion]")
    ) {
      queueMicrotask(() => {
        if (animation.playState === "idle") return;
        if (animation.playState === "finished") animation.onfinish = null;
        animation.pause();
        animation.currentTime = animation.effect.getComputedTiming().duration / 2;
        window.s14Paused = { node: this, animation };
      });
    }
    return animation;
  };
  window.s14Effects = (node) => effects.get(node) ?? [];

  const read = (node) => {
    if (!node) return null;
    const { opacity, transform, clipPath } = getComputedStyle(node);
    const matrix = new DOMMatrixReadOnly(transform === "none" ? undefined : transform);
    return {
      opacity,
      transform,
      clipPath,
      y: matrix.m42,
      marked: node.hasAttribute("data-motion"),
    };
  };
  window.s14Read = read;
  window.s14Mount = new Promise((resolve, reject) => {
    const observer = new MutationObserver(() => {
      const anchor = document.querySelector(selector);
      if (!anchor) return;
      observer.disconnect();
      const marked = anchor.closest("[data-motion]");
      const chartBoundary = anchor.closest("figure[aria-labelledby], section.cs-report-tile");
      const ownChart = marked && chartBoundary?.contains(marked) && chartBoundary !== marked;
      const root = kind === "tiles" || !ownChart ? anchor : marked;
      const nodes =
        kind === "tiles" ? [...anchor.querySelectorAll("section.cs-report-tile")] : [root];
      const staticTiles = tileSelector ? [...document.querySelectorAll(tileSelector)] : [];
      const unanimatedTile = stillTile && document.querySelector(stillTile);
      const first = nodes.map(read);
      const trace = [];
      const staticTrace = [];
      if (scroll) root.scrollIntoView({ block: "center", behavior: "instant" });
      let frameId;
      function frame() {
        trace.push(nodes.map(read));
        staticTrace.push(staticTiles.map(read));
        frameId = requestAnimationFrame(frame);
      }
      frame();
      const probe = window.__motionProbe;
      const withTimeout = (promise, ms, label) => {
        let timer;
        const timeout = new Promise((_, reject) => {
          timer = setTimeout(
            () => reject(new Error(`Timed out after ${ms} ms waiting for ${label}`)),
            ms,
          );
        });
        return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
      };
      const tileSample = unanimatedTile
        ? withTimeout(document.fonts.ready, 15000, "document.fonts.ready").then(() =>
            probe.sample(unanimatedTile),
          )
        : null;
      const motion = probe
        .sample(root, undefined, { markedOnly: true })
        .finally(() => cancelAnimationFrame(frameId));
      Promise.all([motion, tileSample]).then(([sample, tileSample]) => {
        resolve({
          first,
          trace,
          staticTrace,
          sample,
          tileSample,
          effects: nodes.map(window.s14Effects),
        });
      }, reject);
    });
    observer.observe(document, { childList: true, subtree: true });
  });
}

const shown = { opacity: "1", transform: "none", clipPath: "none" };
const fullyDrawn = ({ opacity, transform, clipPath }) => ({ opacity, transform, clipPath });
const uncut = (frame) => assert.deepEqual(fullyDrawn(frame), shown);

export function rightInset(clipPath) {
  if (clipPath === "none") return 0;
  const match = /^inset\(([^)]+)\)$/u.exec(clipPath);
  assert.ok(match, `expected a right-edge inset, got ${clipPath}`);
  const [top, right = top, bottom = top, left = right] = match[1].split(" ");
  assert.deepEqual([top, bottom, left].map(parseFloat), [0, 0, 0], "only the right edge clips");
  // CSS serialises a small number in scientific notation (Edge: "3.33521e-05%").
  assert.match(right, /^(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?%$/iu);
  return parseFloat(right);
}

function oneEffect(effects, css, token) {
  assert.equal(effects.length, 1, `one ${css} effect per mount`);
  const [{ css: property, timing, keys }] = effects;
  assert.equal(property, css);
  assert.equal(keys.length, 2);
  assert.equal(timing.duration, token.duration * 1000);
  assert.equal(timing.delay, 0);
  assert.equal(timing.endDelay, 0);
  assert.equal(timing.iterations, 1);
  assert.equal(timing.easing.replaceAll(/\s/gu, ""), `cubic-bezier(${token.ease.join(",")})`);
  return keys;
}

function atRest(sample) {
  assert.ok(sample.settled && !sample.overflow && sample.frames >= 30, "bounded settled sample");
  assert.deepEqual(sample.atRest, []);
}

function chartFrames({ first, effects, trace, sample }, reveal, still = false) {
  assert.equal(first.length, 1);
  assert.ok(first[0].marked, "the chart has its own data-motion clip container");
  atRest(sample);
  const frames = [first[0], ...trace.map(([frame]) => frame)];
  assert.ok(frames.every(({ opacity, transform }) => opacity === "1" && transform === "none"));
  uncut(frames.at(-1));
  if (still) {
    frames.forEach(uncut);
    assert.deepEqual(effects, [[]], "no timed effect on the chart itself");
    assert.equal(sample.animationCount, 0);
    assert.equal(sample.afterFirst.styleMutations, 0);
  } else {
    const keys = oneEffect(effects[0], "clipPath", reveal);
    assert.deepEqual([keys[0], keys.at(-1)].map(rightInset), [100, 0]);
    assert.equal(rightInset(first[0].clipPath), 100);
    const edges = frames.map(({ clipPath }) => rightInset(clipPath));
    assert.ok(
      edges.some((right) => right > 0 && right < 100),
      "observed a partial draw",
    );
    assert.ok(edges.every((right, index) => index === 0 || right <= edges[index - 1]));
    assert.equal(sample.state, "moved");
  }
}

function tileFrames({ first, trace, effects, sample }, reduced) {
  atRest(sample);
  assert.ok(first.length > 1, "the actual Overview Bento contains multiple tiles");
  first.forEach((tile, index) => {
    const frames = trace.map((frame) => frame[index]);
    assert.ok(tile.marked, "each Overview tile opts into Motion");
    uncut(frames.at(-1));
    if (reduced) {
      [tile, ...frames].forEach(uncut);
      assert.deepEqual(effects[index], []);
    } else {
      assert.equal(tile.opacity, "0");
      assert.equal(tile.y, 8);
      assert.deepEqual(oneEffect(effects[index], "opacity", tokens.ENVELOPE).map(Number), [0, 1]);
      assert.ok(
        frames.some(({ y }) => y > 0 && y < 8),
        "observed the tile rise",
      );
      assert.ok(frames.some(({ opacity }) => Number(opacity) > 0 && Number(opacity) < 1));
    }
  });
  if (reduced) {
    assert.equal(sample.animationCount, 0);
    assert.equal(sample.afterFirst.styleMutations, 0);
  }
}

// The mounted node has to leave the viewport and come back. A compact page can end too soon after a
// chart for that at the capture height, so the scroll runs in a shorter window of the same width.
async function scrollCycle(locator, { isChart }) {
  const page = locator.page();
  const viewport = page.viewportSize();
  // Counted before the window changes, so an effect started by the resize counts as a replay.
  const before = await locator.evaluate((anchor, isChart) => {
    const node = isChart ? anchor.closest("[data-motion]") : anchor;
    return window.s14Effects(node).length;
  }, isChart);
  await page.setViewportSize({ width: viewport.width, height: scrollViewportHeight });
  const result = await locator.evaluate(async (anchor, isChart) => {
    const node = isChart ? anchor.closest("[data-motion]") : anchor;
    const frames = () =>
      new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const inViewport = () => {
      const rect = node.getBoundingClientRect();
      return rect.top < innerHeight && rect.bottom > 0;
    };
    let scroll = node.parentElement;
    while (
      scroll &&
      (scroll.scrollHeight <= scroll.clientHeight ||
        !/^(auto|scroll)$/u.test(getComputedStyle(scroll).overflowY))
    )
      scroll = scroll.parentElement;
    scroll ??= document.scrollingElement;
    scroll.scrollTop = scroll.scrollHeight;
    await frames();
    if (inViewport()) {
      scroll.scrollTop = 0;
      await frames();
    }
    const left = !inViewport();
    node.scrollIntoView({ block: "center", behavior: "instant" });
    await frames();
    const sample = await window.__motionProbe.sample(node, undefined, { markedOnly: true });
    return { left, returned: inViewport(), sample, after: window.s14Effects(node).length };
  }, isChart);
  // The print capture that follows uses the original window.
  await page.setViewportSize(viewport);
  assert.ok(
    result.left && result.returned,
    "scrolled the same mounted node out and back into view",
  );
  atRest(result.sample);
  assert.equal(motionState(result.sample), "still", "scrolling back does not replay the effect");
  assert.equal(result.after, before, "no replay began during the scroll itself");
  return result.sample.frames;
}

async function printProof(page, selector, kind, capture) {
  await page.emulateMedia({ media: "print" });
  try {
    const print = await page.evaluate(
      ({ selector, kind }) => {
        const probe = window.__motionProbe;
        const nodes = [...document.querySelectorAll(selector)].map((anchor) =>
          kind === "chart" ? anchor.closest("[data-motion]") : anchor,
        );
        return {
          targets: nodes.map((node) => ({
            ...window.s14Read(node),
            rendered: Boolean(node?.getClientRects().length),
          })),
          ...probe.printIssues(document.body),
          ...probe.diagnostics,
        };
      },
      { selector, kind },
    );
    assert.ok(print.targets.length > 0 && print.printChecked > 0);
    assert.deepEqual(print.issues, []);
    assert.deepEqual(print.csp, []);
    assert.equal(print.styleElementsAdded, 0);
    print.targets.forEach((target) => {
      assert.ok(target.rendered, "the chart or tile is drawn in print");
      uncut(target);
    });
    await page.screenshot({ path: capture });
    return print;
  } finally {
    await page.emulateMedia({ media: "screen" });
  }
}

async function openPage(context, { theme, width, reduced }) {
  const page = await context.newPage();
  const pageErrors = [];
  page.on("pageerror", (error) => {
    pageErrors.push(error instanceof Error ? error.message : String(error));
  });
  await page.setViewportSize({ width, height: 1080 });
  await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
  await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
  return { page, pageErrors };
}

function awaitMount(page) {
  return page.evaluate((ms) => {
    if (!window.s14Mount) throw new Error("window.s14Mount is not initialized");
    let timer;
    const timeout = new Promise((_, reject) => {
      timer = setTimeout(
        () => reject(new Error(`Timed out after ${ms} ms waiting for window.s14Mount`)),
        ms,
      );
    });
    return Promise.race([window.s14Mount, timeout]).finally(() => clearTimeout(timer));
  }, mountTimeoutMs);
}

async function readPage(page, url, watch) {
  await page.addInitScript(watchMount, watch);
  const response = await page.goto(url.href);
  assert.equal(response?.status(), 200, `loaded ${url.pathname}`);
  assert.equal(await page.locator("html").getAttribute("data-theme"), watch.theme);
}

async function liveScene(
  context,
  options,
  { url, selector, kind, nonOverview = false, capture, reveal },
) {
  const { page, pageErrors } = await openPage(context, options);
  try {
    await readPage(page, url, {
      selector,
      kind,
      theme: options.theme,
      scroll: kind === "chart",
      tileSelector: nonOverview ? tiles : undefined,
      stillTile: nonOverview ? 'section[aria-label="Scope and limits"]' : undefined,
    });
    const plot = page.locator(selector);
    await plot.waitFor({ state: "attached" });
    const mount = await awaitMount(page);
    if (kind === "tiles") tileFrames(mount, options.reduced);
    else chartFrames(mount, reveal, options.reduced);
    const replay = await scrollCycle(
      kind === "tiles" ? plot.locator("section.cs-report-tile").first() : plot,
      {
        isChart: kind === "chart",
      },
    );
    if (nonOverview) {
      assert.ok(mount.staticTrace[0].length > 0, "Forecast has real report tiles");
      for (const tile of mount.staticTrace.flat()) {
        assert.equal(tile.marked, false, "Forecast tiles use plain sections");
        uncut(tile);
      }
      assert.ok(mount.tileSample, "sampled the Forecast Scope and limits tile");
      atRest(mount.tileSample);
      assert.equal(motionState(mount.tileSample), "still");
    }
    const print = await printProof(
      page,
      kind === "tiles" ? tiles : selector,
      kind === "tiles" ? "tile" : kind,
      capture,
    );
    assert.deepEqual(pageErrors, [], "expected zero uncaught pageerror events");
    return {
      frames: mount.sample.frames,
      replay,
      atRest: mount.sample.atRest,
      print,
      pageErrors,
    };
  } finally {
    await page.close();
  }
}

async function fixtureScene(context, options, { endpoint, fixture, capture, reveal }) {
  const { page, pageErrors } = await openPage(context, options);
  let assertServed;
  let sceneError;
  let result;
  try {
    const served = await serveChartFixture(page, endpoint, fixture);
    assertServed = served.assertServed;
    await readPage(page, served.url, {
      selector: swapped,
      kind: "chart",
      theme: options.theme,
      pauseSelector: options.reduced ? undefined : inFlight,
    });
    await page.getByRole("button", { name: "Show swapped plot", exact: true }).click();
    await page.locator(swapped).waitFor();
    const mount = await awaitMount(page);
    chartFrames(mount, reveal, true);
    assert.equal(reducedState(mount.sample), "still", "the swapped chart stays fully drawn");
    const before = await page.locator(unseen).evaluate((plot) => {
      const node = plot.closest("[data-motion]");
      return {
        offscreen: node?.getBoundingClientRect().top >= innerHeight,
        style: window.s14Read(node),
        started: node && window.s14Effects(node).length,
      };
    });
    assert.ok(before.offscreen, "the lower chart never entered the screen viewport");
    assert.equal(before.started, 0);
    if (options.reduced) uncut(before.style);
    else
      assert.equal(
        rightInset(before.style.clipPath),
        100,
        "the unseen chart is still clipped on screen",
      );

    let midway;
    if (!options.reduced) {
      await page.waitForFunction(
        () =>
          window.s14Paused?.animation.playState === "paused" && !window.s14Paused.animation.pending,
      );
      midway = await page.evaluate(() => window.s14Read(window.s14Paused.node));
      const right = rightInset(midway.clipPath);
      assert.ok(right > 0 && right < 100, "print begins during a genuine partial clip");
    }
    const print = await printProof(page, [swapped, inFlight, unseen].join(", "), "chart", capture);
    assert.equal(print.targets.length, 3);
    if (!options.reduced) {
      const paused = await page.evaluate(() => ({
        connected: window.s14Paused.node.isConnected,
        state: window.s14Paused.animation.playState,
        time: window.s14Paused.animation.currentTime,
      }));
      assert.deepEqual(paused, {
        connected: true,
        state: "paused",
        time: (reveal.duration * 1000) / 2,
      });
    }
    assert.deepEqual(pageErrors, [], "expected zero uncaught pageerror events");
    result = {
      frames: mount.sample.frames,
      midway,
      unseen: before.style,
      atRest: mount.sample.atRest,
      print,
      pageErrors,
    };
  } catch (error) {
    sceneError = error;
  } finally {
    await page.close();
  }
  try {
    assertServed?.();
  } catch (routeError) {
    if (sceneError) {
      throw new AggregateError([sceneError, routeError], "S14 fixture scene and route failed");
    }
    throw routeError;
  }
  if (sceneError) throw sceneError;
  return result;
}

// Called once per browser by connected-proof.mjs after the retained Northbridge run is published.
export async function checkMotionS14(context, { endpoint, run, artifacts, channel }) {
  const reveal = Reflect.get(tokens, "REVEAL");
  assert.ok(reveal && Number.isFinite(reveal.duration), "S14 REVEAL timing token is missing");
  const fixture = await buildChartFixture();
  const report = new URL(`/report/${run}`, endpoint);
  const results = {};
  for (const [theme, width] of matrix) {
    for (const reduced of [false, true]) {
      const options = { theme, width, reduced };
      const name = `${channel}-s14-${theme}-${width}-${reduced ? "reduce" : "default"}`;
      const capture = (scene) => path.join(artifacts, `${name}-${scene}-print.png`);
      const measurements = {};
      for (const [scene, hash, selector] of [
        ["forecast", "#forecast", forecast],
        ["chart-frame", "#modules/CP-6", portfolio],
        ["overview", "#overview", overview],
      ]) {
        measurements[scene] = await liveScene(context, options, {
          url: new URL(hash, report),
          selector,
          reveal,
          capture: capture(scene),
          kind: scene === "overview" ? "tiles" : "chart",
          nonOverview: scene === "forecast",
        });
      }
      measurements.swapPrint = await fixtureScene(context, options, {
        endpoint,
        fixture,
        capture: capture("swap"),
        reveal,
      });
      results[name] = measurements;
    }
  }
  return results;
}
