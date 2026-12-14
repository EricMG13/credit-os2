import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { build } from "vite";
import { ENVELOPE } from "../src/motion/tokens.ts";
import { reducedState } from "./motion-probe.mjs";

const web = path.resolve(import.meta.dirname, "..");
const envelopeMs = ENVELOPE.duration * 1000;
const portfolio = {
  id: "portfolio",
  label: "Published exposures and proposals",
  phrase: "Not supplied: no proposal",
};
const fixtures = [
  {
    id: "forecast",
    label: "Model scope and basis",
    phrase: "Base period is twelve months to 30 June 2026.",
  },
  { id: "monitor", label: "What's missing · 2", phrase: "Fundamental credit · Credit Score" },
  {
    id: "risk",
    label: "What's missing · 4",
    phrase: "Downside stress not supplied (0 of 1 issuers)",
    initiallyOpen: true,
  },
  { id: "ratings", label: "Dated rating values and traces", phrase: "2026-03-31 · Median B-" },
  { id: "ols", label: "OLS fit Trace", phrase: "Slope -1/5 · Intercept 4/5" },
];

// These inputs exercise the actual reading components where Northbridge has no matching data.
const fixtureEntry = `
import { createRoot } from "react-dom/client";
import { MotionRoot } from "./motion/MotionRoot";
import { ForecastScope } from "./pages/connected/visuals/LegacyForecast";
import { CreditRiskLens } from "./pages/connected/workbench/CreditRiskLens";
import { MonitorLens } from "./pages/connected/workbench/MonitorLens";
import { MonitorRatingTabbedCard } from "./pages/connected/workbench/MonitorRatingTabbedCard";
import { ScatterAndCurveView } from "./pages/connected/workbench/ScatterAndCurveView";
import "./index.css";

const scene = new URLSearchParams(location.search).get("scene");
const action = (id) => { document.getElementById("root").dataset.lastAction = id; };
const scope = {
  portfolioSummary: null, signalState: null, rows: [], totalCount: 0,
  excludedCounts: { unverified: 0, preview: 0, missing: 0 }, cohortStats: null,
  cohortTraceId: null, cohortQualifyingCount: 0, cohortExcluded: [],
};
const monitor = {
  rated: 1, cappedCount: 0, medianRank: 16, outlooks: {}, runStates: {}, recommendations: {},
  rvLoaded: true, hasCovenants: false, hasDownside: false, medianDm: null, medianChange: null,
  ratingTransitions: {
    window: "3M", upgrades: 0, downgrades: 1, unchanged: 0, matched: 1, total: 1,
    priorMedianRank: 15, latestMedianRank: 16,
    trendPoints: [
      { date: "2026-01-31", medianRank: 15 },
      { date: "2026-02-28", medianRank: 15 },
      { date: "2026-03-31", medianRank: 16, traceId: "march-median" },
    ],
  },
};
const issuer = { key: "issuer-1", name: "Issuer 1", runState: "Delivered" };
const rows = [1, 2, 3, 4, 5].map((n) => ({
  key: "issuer-" + n, name: "Issuer " + n, runAsOf: "2026-01-01", creditScore: n,
  rv: { Currency: "USD", mid_3y_dm: Number(n === 1) },
}));
const views = {
  forecast: <ForecastScope model={{ cashflow: { limits: ["Base period is twelve months to 30 June 2026."] } }} />,
  monitor: <MonitorLens data={scope} showRec canStart={false} heatmapRows={[]} activeCell={null}
    onSelectCell={({ credit, valuation }) => action(credit + "/" + valuation)}>{null}</MonitorLens>,
  risk: <CreditRiskLens rows={[issuer]} snapshotRevision="rev" onIssuer={action} onTrace={action} />,
  ratings: <MonitorRatingTabbedCard rows={[]} monitor={monitor} rvLoaded periodKey={null}
    expanded={false} onToggleExpand={() => action("expand-ratings")} onTrace={action} />,
  ols: <ScatterAndCurveView rows={rows} periodKey={null} snapshotRevision="rev"
    selectedKeys={new Set()} reloadRevision={() => { throw new Error("Unexpected series refresh"); }}
    onIssuer={action} />,
};
if (!Object.hasOwn(views, scene)) throw new Error("Unknown S5b fixture: " + scene);
Promise.all([400, 500, 600].map((weight) => document.fonts.load(weight + " 14px Geist"))).then(() =>
  createRoot(document.getElementById("root")).render(
    <MotionRoot><main className="mx-auto grid max-w-5xl gap-8 p-8">{views[scene]}</main></MotionRoot>,
  ),
);
`;

async function buildFixture() {
  const input = path.join(web, "src", "__motion-proof-s5b.tsx");
  const { output } = await build({
    root: web,
    configFile: path.join(web, "vite.connected.config.ts"),
    logLevel: "error",
    plugins: [
      {
        name: "s5b-disclosure-fixture",
        resolveId: (id) => (id === input ? input : null),
        load: (id) => (id === input ? fixtureEntry : null),
      },
    ],
    build: { write: false, rollupOptions: { input } },
  });
  const script = output.find((item) => item.type === "chunk" && item.isEntry);
  const css = output.find((item) => item.fileName.endsWith(".css"));
  assert.ok(script && css, "The S5b fixture must use an external bundle and compiled app CSS");
  const html = (await readFile(path.join(web, "connected.html"), "utf8"))
    .replace("./assets/theme-init.js", "/assets/theme-init.js")
    .replace("</head>", '<link rel="stylesheet" href="./' + css.fileName + '" /></head>')
    .replace("/src/connected-main.tsx", "./" + script.fileName);
  return { html, output };
}

async function serveFixture(page, base, { html, output }) {
  await page.route(base.href + "**", async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === base.pathname) return route.fulfill({ contentType: "text/html", body: html });
    const relative = pathname.slice(base.pathname.length);
    if (/^fonts\/[A-Za-z-]+\.woff2$/u.test(relative))
      return route.fulfill({ path: path.join(web, "public", relative) });
    const asset = output.find((item) => base.pathname + item.fileName === pathname);
    assert.ok(asset, "Unexpected S5b fixture request: " + pathname);
    if (asset.type === "chunk")
      return route.fulfill({ contentType: "text/javascript", body: asset.code });
    assert.ok(asset.fileName.endsWith(".css"), "Unexpected S5b fixture asset: " + pathname);
    return route.fulfill({ contentType: "text/css", body: asset.source });
  });
}

async function watchReducedMount(page, label) {
  await page.addInitScript((label) => {
    const observer = new MutationObserver(() => {
      const trigger = Array.from(document.querySelectorAll("main button[aria-controls]")).find(
        (node) => node.textContent.trim().endsWith(label),
      );
      const panel = trigger && document.getElementById(trigger.getAttribute("aria-controls"));
      if (!panel) return;
      observer.disconnect();
      window.__s5bMount = window.__motionProbe.sample(panel);
    });
    observer.observe(document, { subtree: true, childList: true });
  }, label);
}

async function loadScene(page, scene, { endpoint, run, fixture }) {
  if (scene === portfolio) {
    await page.goto(new URL("/report/" + encodeURIComponent(run) + "#modules", endpoint).href);
    await page
      .getByRole("navigation", { name: "Modules in this run", exact: true })
      .getByRole("link", { name: /^Committee decision, Delivered/u })
      .click();
    return;
  }
  const base = new URL("/__motion-s5b/", endpoint);
  await serveFixture(page, base, fixture);
  const url = new URL(base);
  url.searchParams.set("scene", scene.id);
  await page.goto(url.href);
  if (scene.id === "ratings") await page.getByRole("tab", { name: "Transitions" }).click();
  if (scene.id === "ols") {
    await page
      .getByRole("combobox", { name: "X axis", exact: true })
      .selectOption("rec.credit_score");
    await page.getByRole("checkbox", { name: "Show OLS fit (computed)", exact: true }).check();
  }
}

function assertSettled(result) {
  assert.ok(result.settled && !result.overflow, "The bounded motion probe must settle");
  assert.deepEqual(
    result.atRest,
    [],
    "Rendered motion elements must settle at opacity 1 and identity transform",
  );
}

async function disclosure(page, scene) {
  const main = page.locator("main");
  // The Portfolio Limits table caption repeats the trigger label in the mounted panel.
  await main.getByText(scene.label, { exact: true }).first().waitFor();
  const name = scene.id === "ols" ? /OLS fit Trace$/u : scene.label;
  const trigger = main.getByRole("button", { name, exact: true });
  assert.equal(await trigger.count(), 1, scene.id + " must expose a disclosure button");
  assert.equal(
    await trigger.evaluate((node) => node.tagName),
    "BUTTON",
    scene.id + " must replace the native summary",
  );
  const id = await trigger.getAttribute("aria-controls");
  assert.ok(id, scene.id + " must name its controlled panel");
  const panel = page.locator("[id=" + JSON.stringify(id) + "]");
  assert.equal(await panel.count(), 1, "The controlled panel must stay mounted while closed");
  return { trigger, panel };
}

async function assertTarget(trigger, panel, content, open) {
  assert.equal(await trigger.getAttribute("aria-expanded"), String(open));
  assert.equal(await panel.getAttribute("hidden"), open ? null : "until-found");
  if (open) {
    assert.ok(await content.isVisible(), "The expanded panel must show its recorded content");
  } else {
    assert.equal(await panel.getByRole("link").count(), 0);
    assert.equal(await panel.getByRole("button").count(), 0);
  }
}

async function sampleToggle(trigger, open) {
  return trigger.evaluate(async (button, open) => {
    const panel = document.getElementById(button.getAttribute("aria-controls"));
    const height = () => panel.getBoundingClientRect().height;
    const before = height();
    const frames = [];
    panel.dataset.sceneState = button.getAttribute("aria-expanded");
    const observer = new MutationObserver(() => {
      panel.dataset.sceneState = button.getAttribute("aria-expanded");
    });
    observer.observe(button, { attributes: true, attributeFilter: ["aria-expanded"] });
    let frame;
    const read = (time) => {
      if (button.getAttribute("aria-expanded") === String(open))
        frames.push({ time, height: height() });
      if (frames.length < 32) frame = requestAnimationFrame(read);
    };
    frame = requestAnimationFrame(read);
    try {
      const result = await window.__motionProbe.sample(panel, button);
      return { result, before, after: height(), frames };
    } finally {
      observer.disconnect();
      cancelAnimationFrame(frame);
      delete panel.dataset.sceneState;
    }
  }, open);
}

export function settledWithinEnvelope(heightMs, targetMs, medianGap) {
  return Math.round(Math.abs(heightMs - targetMs) * 10) <= Math.round(medianGap * 30);
}

async function checkToggle(trigger, panel, content, open, reduced) {
  const { result, frames, before, after } = await sampleToggle(trigger, open);
  await assertTarget(trigger, panel, content, open);
  assertSettled(result);
  assert.ok(
    (await panel.getAttribute("data-motion")) !== null,
    "The animated panel must be marked",
  );
  assert.ok(open ? after > before : after < before, "The panel must change height");
  assert.ok(frames.length >= 3, "Height must be sampled from the first committed frame");
  if (reduced) {
    assert.equal(reducedState(result), "still");
    assert.ok(
      frames.every(({ height }) => height === after),
      "Reduced height must be final in frame 1",
    );
    return { frames: result.frames, heightMs: 0 };
  }
  const lo = Math.min(before, after);
  const hi = Math.max(before, after);
  const intermediate = frames.filter(({ height }) => height > lo + 0.5 && height < hi - 0.5);
  assert.ok(intermediate.length >= 2, "Height must ease through intermediate values");
  assert.ok(
    frames.every(({ height }) => height >= lo - 1 && height <= hi + 1),
    "Height overshot",
  );
  const gaps = frames
    .slice(1)
    .map(({ time }, i) => time - frames[i].time)
    .sort((a, b) => a - b);
  const medianGap = gaps[Math.floor(gaps.length / 2)];
  const finish = frames[frames.indexOf(intermediate.at(-1)) + 1];
  assert.ok(finish && Math.abs(finish.height - after) <= 0.5, "Height must finish at its target");
  const heightMs = finish.time - frames[0].time;
  assert.ok(
    settledWithinEnvelope(heightMs, envelopeMs, medianGap),
    "Height settled in " + heightMs + " ms",
  );
  return { frames: result.frames, heightMs };
}

async function checkFocusRing(page, target) {
  await page.keyboard.press("Tab");
  const ring = await target.evaluate((node) => {
    node.scrollIntoView({ block: "center", inline: "nearest" });
    node.focus({ preventScroll: true });
    const style = getComputedStyle(node);
    const padding = Math.max(0, parseFloat(style.outlineWidth) + parseFloat(style.outlineOffset));
    if (
      !node.matches(":focus-visible") ||
      style.outlineStyle === "none" ||
      parseFloat(style.outlineWidth) <= 0 ||
      style.outlineColor === "rgba(0, 0, 0, 0)"
    )
      return false;
    const rect = node.getBoundingClientRect();
    if (
      rect.left < padding ||
      rect.right + padding > innerWidth ||
      rect.top < padding ||
      rect.bottom + padding > innerHeight
    )
      return false;
    for (let parent = node.parentElement; parent; parent = parent.parentElement) {
      const { overflowX, overflowY } = getComputedStyle(parent);
      const bounds = parent.getBoundingClientRect();
      const x = bounds.left + parent.clientLeft;
      const y = bounds.top + parent.clientTop;
      if (
        (overflowX !== "visible" &&
          (rect.left - padding < x || rect.right + padding > x + parent.clientWidth)) ||
        (overflowY !== "visible" &&
          (rect.top - padding < y || rect.bottom + padding > y + parent.clientHeight))
      )
        return false;
    }
    return true;
  });
  assert.ok(ring, "Keyboard focus must have an unclipped visible outline");
}

export function textFragmentHref(hash, phrase) {
  return (
    (hash.split(":~:")[0] || "#") + ":~:text=" + encodeURIComponent(phrase).replaceAll("-", "%2D")
  );
}

async function checkFind(page, trigger, panel, phrase) {
  await panel.evaluate((node) => {
    node.addEventListener("beforematch", (event) => {
      if (event.isTrusted) node.dataset.s5bFound = "true";
    });
  });
  const label = "Find the recorded disclosure text";
  const href = textFragmentHref(await page.evaluate(() => location.hash), phrase);
  await page.evaluate(
    ({ href, label }) => {
      const link = document.createElement("a");
      link.href = href;
      link.textContent = label;
      document.body.prepend(link);
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    },
    { href, label },
  );
  const link = page.getByRole("link", { name: label, exact: true });
  try {
    await link.click();
    await panel.locator("xpath=self::*[@data-s5b-found='true']").waitFor({ state: "attached" });
    assert.equal(await trigger.getAttribute("aria-expanded"), "true");
  } finally {
    await link.evaluate((node) => node.remove());
  }
}

async function checkPrint(page, trigger, panel, capture) {
  const height = () => panel.evaluate((node) => node.getBoundingClientRect().height);
  const screenHeight = await height();
  await page.emulateMedia({ media: "print" });
  const printHeight = await height();
  await page.emulateMedia({ media: "screen" });
  assert.ok(printHeight > 0, "An open panel prints at full height");
  const samples = [];
  for (const open of [false, true]) {
    await trigger.scrollIntoViewIfNeeded();
    const flight = await trigger.evaluate(async (button, screenHeight) => {
      const panel = document.getElementById(button.getAttribute("aria-controls"));
      const started = performance.now();
      button.click();
      for (let i = 0; i < 30; i += 1) {
        await new Promise((resolve) => requestAnimationFrame(resolve));
        const height = panel.getBoundingClientRect().height;
        if (height > 0.5 && height < screenHeight - 0.5) return { started, height };
      }
      throw new Error("Print capture did not reach an intermediate panel height");
    }, screenHeight);
    await page.emulateMedia({ media: "print" });
    try {
      const printed = await panel.evaluate((node, started) => {
        const { opacity, transform, clipPath } = getComputedStyle(node);
        return {
          height: node.getBoundingClientRect().height,
          pixels: node.clientHeight,
          contentHeight: node.scrollHeight,
          opacity,
          transform,
          clipPath,
          elapsedMs: performance.now() - started,
        };
      }, flight.started);
      assert.ok(printed.elapsedMs < envelopeMs, "Print must be measured during the transition");
      if (open) {
        assert.ok(Math.abs(printed.height - printHeight) <= 1, "Print clipped the opening panel");
        assert.ok(printed.contentHeight <= printed.pixels + 1, "Print concealed panel content");
        assert.deepEqual(
          [printed.opacity, printed.transform, printed.clipPath],
          ["1", "none", "none"],
        );
      } else {
        assert.equal(printed.height, 0, "Print drew the closing panel");
      }
      const screenshot = capture(open);
      await page.screenshot({ path: screenshot });
      samples.push({ open, screenHeightInFlight: flight.height, ...printed, screenshot });
    } finally {
      await page.emulateMedia({ media: "screen" });
    }
    assertSettled(await panel.evaluate((node) => window.__motionProbe.sample(node)));
  }
  return samples;
}

async function checkScene(page, scene, options) {
  const { theme, width, reduced, artifacts, channel } = options;
  await page.setViewportSize({ width, height: 900 });
  await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
  await page.addInitScript((theme) => localStorage.setItem("credit-os:theme", theme), theme);
  if (reduced) await watchReducedMount(page, scene.label);
  await loadScene(page, scene, options);
  await page.locator("html[data-theme=" + theme + "]").waitFor();
  const { trigger, panel } = await disclosure(page, scene);
  const content = panel.getByText(scene.phrase, { exact: false }).first();
  const initiallyOpen = Boolean(scene.initiallyOpen);
  await assertTarget(trigger, panel, content, initiallyOpen);
  let mountFrames;
  if (reduced) {
    const initial = await page.evaluate(() => window.__s5bMount);
    assert.ok(initial, "Reduced motion must be sampled at the disclosure's first commit");
    assertSettled(initial);
    assert.equal(reducedState(initial), "still");
    assert.equal(initial.state, "still");
    mountFrames = initial.frames;
  }
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
  const toggles = [];
  for (const open of initiallyOpen ? [false, true, false] : [true, false]) {
    toggles.push(await checkToggle(trigger, panel, content, open, reduced));
    if (open) {
      for (const control of await panel.getByRole("link").or(panel.getByRole("button")).all())
        await checkFocusRing(page, control);
    }
  }
  await checkFocusRing(page, trigger);
  await page.keyboard.press("Tab");
  const reachedClosedPanel = await panel.evaluate((node) => {
    if (node.contains(document.activeElement)) return true;
    for (const control of node.querySelectorAll("a[href], button, [tabindex]")) {
      if (!(control instanceof HTMLElement) || control.tabIndex < 0) continue;
      control.focus({ preventScroll: true });
      if (node.contains(document.activeElement)) return true;
    }
    return false;
  });
  assert.equal(
    reachedClosedPanel,
    false,
    "Closed disclosure controls must be out of the focus order",
  );
  let print;
  if (!reduced && theme === "light" && width === 1440) {
    await checkFind(page, trigger, panel, scene.phrase);
    assertSettled(await panel.evaluate((node) => window.__motionProbe.sample(node)));
    await assertTarget(trigger, panel, content, true);
    await trigger.evaluate((node) => node.scrollIntoView({ block: "center" }));
    print = await checkPrint(page, trigger, panel, (open) =>
      path.join(
        artifacts,
        [channel, "s5b", scene.id, "print", open ? "open" : "closed"].join("-") + ".png",
      ),
    );
  }
  assertSettled(
    await page.evaluate(() =>
      window.__motionProbe.sample(document.body, undefined, { markedOnly: true }),
    ),
  );
  const { csp, styleElementsAdded } = await page.evaluate(() => window.__motionProbe.diagnostics);
  assert.deepEqual(csp, []);
  assert.equal(styleElementsAdded, 0);
  return {
    scene: scene.id,
    theme,
    width,
    reduced,
    mountFrames,
    toggles,
    print,
    csp,
    styleElementsAdded,
  };
}

// The caller installs the motion probe and offline guard and publishes the Northbridge run.
export async function checkMotionS5b({ context, endpoint, run, artifacts, channel }) {
  const fixture = await buildFixture();
  const results = [];
  assert.equal(envelopeMs, 200);
  for (const [theme, width] of [
    ["light", 1440],
    ["dim", 1440],
    ["dark", 1440],
    ["light", 1024],
  ]) {
    for (const reduced of [false, true]) {
      for (const scene of [portfolio, ...fixtures]) {
        const page = await context.newPage();
        try {
          page.setDefaultTimeout(5000);
          results.push(
            await checkScene(page, scene, {
              endpoint,
              run,
              artifacts,
              channel,
              theme,
              width,
              reduced,
              fixture,
            }),
          );
        } finally {
          await page.close();
        }
      }
    }
  }
  return results;
}
