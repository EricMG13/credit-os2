import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { build } from "vite";
import { readConnectedAsset } from "./connected-static.mjs";
import { motionState, reducedState } from "./motion-probe.mjs";

const web = path.resolve(import.meta.dirname, "..");
const fontsRoot = path.join(web, "public", "fonts");
const fixturePath = "/__proof-s15/";
const evaluateTimeoutMs = 15_000;
const mark = 'main [data-motion="mark"]';
const cue = "Scroll horizontally to see every column.";
const tableNames = ["EBITDA by period", "Income statement"];
const scenes = [
  { hash: "evidence/record", navigation: "Evidence sections" },
  { hash: "modules/CP-1", heading: "Financial foundation" },
];

// The normal Northbridge handoff has only two historical periods. This fixture uses the real
// ChartTable and the ModuleTable adapter with enough stated periods to overflow in all four views.
const entry = `
import { createRoot } from "react-dom/client";
import { MotionRoot } from "./motion/MotionRoot";
import { ChartTable } from "./components/chart/ChartTable";
import { typedModuleTable } from "./pages/connected/report/ModuleTable";
import { RunContext, useFindingsTrace } from "./pages/library/parts/RunContext";
import "./index.css";

const periods = Array.from({ length: 30 }, (_, index) => "FY" + (1995 + index));
const values = periods.map((_, index) => String(300 + 8 * index));
const columns = ["Line item", ...periods];
const table = {
  type: "table",
  line: 12,
  headers: [...columns, "Unit"],
  rows: [{ line: 14, cells: ["EBITDA", ...values, "USD millions"] }],
};
const traces = {
  "statement-14": {
    title: "Sources for EBITDA",
    heading: "EBITDA by period",
    subtitle: "Financial foundation",
    statement: "FY1995 EBITDA was USD 300 million.",
    derivation: { label: "FY1995 EBITDA", value: "300", note: "USD millions", children: [] },
    excerpt: null,
    qualification: null,
    evidenceItem: "statement-14",
  },
};
function StatementFixture() {
  const { run } = useFindingsTrace(traces);
  return (
    <RunContext.Provider value={run}>
      {typedModuleTable("CP-1", "Income statement", table, (line) => "statement-" + line)}
    </RunContext.Provider>
  );
}

createRoot(document.getElementById("root")).render(
  <MotionRoot>
    <main className="grid min-w-0 gap-8 p-6">
      <section className="min-w-0">
        <ChartTable caption="EBITDA by period" head={columns}
          rows={[{ label: "EBITDA", cells: values }]} />
      </section>
      <section className="min-w-0">
        <StatementFixture />
      </section>
    </main>
  </MotionRoot>,
);
`;

export async function fixtureBuild() {
  const input = path.join(web, "src", "__motion-proof-s15.tsx");
  const { output } = await build({
    root: web,
    configFile: path.join(web, "vite.connected.config.ts"),
    base: fixturePath,
    logLevel: "error",
    plugins: [
      {
        name: "s15-wide-table-fixture",
        resolveId: (id) => (id === input ? input : null),
        load: (id) => (id === input ? entry : null),
      },
    ],
    build: { write: false, rollupOptions: { input } },
  });
  const script = output.find((file) => file.type === "chunk" && file.isEntry);
  const css = output.find((file) => file.fileName.endsWith(".css"));
  assert.ok(script && css, "The wide-table fixture must use compiled JavaScript and CSS");
  const html = (await readFile(path.join(web, "connected.html"), "utf8"))
    .replace('src="./assets/theme-init.js"', 'src="/assets/theme-init.js"')
    .replace("/src/connected-main.tsx", `${fixturePath}${script.fileName}`)
    .replace("</head>", `<link rel="stylesheet" href="${fixturePath}${css.fileName}" /></head>`);
  return { output, html };
}

export async function serveFixture(page, endpoint, { output, html }) {
  const url = new URL(fixturePath, endpoint).href;
  const { origin } = new URL(url);
  const files = new Map(output.map((file) => [new URL(file.fileName, url).href, file]));
  const routeErrors = [];
  const fontPrefix = `${fixturePath}fonts/`;
  await page.route(`${url}**`, async (route) => {
    try {
      const address = route.request().url();
      if (address === url) return await route.fulfill({ contentType: "text/html", body: html });
      const file = files.get(address);
      if (file) {
        if (file.type === "chunk") {
          return await route.fulfill({ contentType: "text/javascript", body: file.code });
        }
        const contentType = file.fileName.endsWith(".css") ? "text/css" : "font/woff2";
        return await route.fulfill({
          contentType,
          body: typeof file.source === "string" ? file.source : Buffer.from(file.source),
        });
      }
      const requested = new URL(address);
      if (requested.origin === origin && requested.pathname.startsWith(fontPrefix)) {
        const asset = readConnectedAsset(fontsRoot, requested.pathname.slice(fontPrefix.length));
        if (asset.status === 200 && asset.extension === ".woff2") {
          return await route.fulfill({ contentType: "font/woff2", body: asset.body });
        }
      }
      throw new Error(`Wide-table fixture did not emit ${address}`);
    } catch (error) {
      routeErrors.push(error instanceof Error ? error : new Error(String(error)));
      try {
        await route.abort("failed");
      } catch (abortError) {
        // The page or route may already be closed when aborting a failed fixture request.
        console.error("Failed to abort unserved S15 fixture route", abortError);
      }
    }
  });
  return {
    url,
    assertServed() {
      if (routeErrors.length === 0) return;
      if (routeErrors.length === 1) throw routeErrors[0];
      throw new AggregateError(routeErrors, routeErrors.map((error) => error.message).join("; "));
    },
  };
}

async function awaitFontsReady(page) {
  await page.evaluate((ms) => {
    let timer;
    return Promise.race([
      document.fonts.ready.then(() => true),
      new Promise((_, reject) => {
        timer = setTimeout(
          () => reject(new Error(`document.fonts.ready timed out after ${ms}ms`)),
          ms,
        );
      }),
    ]).finally(() => clearTimeout(timer));
  }, evaluateTimeoutMs);
}

function assertStill(sample, label, reduced) {
  assert.ok(sample.settled && !sample.overflow && sample.frames >= 30, `${label}: bounded sample`);
  const { changed, membership, styleMutations, svgMutations } = reduced
    ? sample.afterFirst
    : sample;
  const evidence = { changed, membership, styleMutations, svgMutations };
  assert.equal(
    reduced ? reducedState(sample) : motionState(sample),
    "still",
    `${label}: ${JSON.stringify({ ...evidence, animationCount: sample.animationCount })}`,
  );
  assert.deepEqual(sample.atRest, [], `${label}: marked elements at rest`);
  return sample.frames;
}

async function diagnostics(page) {
  const { csp, styleElementsAdded } = await page.evaluate(() => window.__motionProbe.diagnostics);
  assert.deepEqual(csp, [], "No CSP violation");
  assert.equal(styleElementsAdded, 0, "No runtime style elements");
  return { csp, styleElementsAdded };
}

// Start the report probe as soon as its own content mounts, before a locator round-trip.
function observeReportMount(mark) {
  if (!/^#(?:evidence|modules)\b/u.test(location.hash)) return;
  window.__s15ReportMount = new Promise((resolve, reject) => {
    const observer = new MutationObserver(() => {
      const frame = document.querySelector("main .cs-mod-frame");
      if (!frame) return;
      observer.disconnect();
      const bar = document.querySelector(mark);
      window.__motionProbe
        .sample(bar ?? frame, undefined, { markedOnly: true })
        .then((sample) => resolve({ barMounted: bar !== null, sample }), reject);
    });
    observer.observe(document, { childList: true, subtree: true });
  });
}

function observeTableMount(fixturePath) {
  if (location.pathname !== fixturePath) return;
  const started = [];
  const record = (event) => {
    if (event.target.matches('[aria-hidden="true"].pointer-events-none')) {
      started.push(event.type);
    }
  };
  document.addEventListener("animationstart", record, true);
  document.addEventListener("transitionrun", record, true);
  window.__s15TableMount = () => {
    document.removeEventListener("animationstart", record, true);
    document.removeEventListener("transitionrun", record, true);
    return started;
  };
}

async function scrollReadings(page, reduced) {
  return page.evaluate(
    async ({ mark, reduced }) => {
      const root = document.scrollingElement;
      const topbar = document.querySelector(".cs-topbar");
      if (!root || !topbar) throw new Error("Expected the window scroll surface and its top bar");
      const range = root.scrollHeight - root.clientHeight;
      if (range < 100) throw new Error(`Report must scroll vertically, got ${range}px`);
      const results = [];
      for (const fraction of [0, 0.25, 0.5, 0.75, 1]) {
        window.scrollTo({ top: Math.round(range * fraction), behavior: "instant" });
        let reading;
        for (let frame = 0; frame < 45; frame += 1) {
          await new Promise(requestAnimationFrame);
          const bar = document.querySelector(mark);
          if (!bar || reduced) {
            reading = {
              progress: window.scrollY / range,
              bars: document.querySelectorAll(mark).length,
            };
            break;
          }
          const rect = bar.getBoundingClientRect();
          const trackWidth = bar.offsetParent?.clientWidth ?? root.clientWidth;
          const style = getComputedStyle(bar);
          reading = {
            progress: window.scrollY / range,
            fill: rect.width / trackWidth,
            width: rect.width,
            height: rect.height,
            gap: rect.top - topbar.getBoundingClientRect().bottom,
            pointerEvents: style.pointerEvents,
            opacity: style.opacity,
            identity:
              style.transform === "none" || new DOMMatrixReadOnly(style.transform).isIdentity,
          };
          if (fraction === 0 ? rect.width === 0 : Math.abs(reading.fill - fraction) <= 0.02) {
            break;
          }
        }
        results.push(reading);
      }
      return results;
    },
    { mark, reduced },
  );
}

function assertReadings(readings, reduced) {
  assert.equal(readings[0].progress, 0, "Page starts at its scroll origin");
  assert.equal(readings.at(-1).progress, 1, "Page reaches its bottom");
  if (reduced) {
    assert.ok(
      readings.every(({ bars }) => bars === 0),
      "Reduced motion draws no reading bar",
    );
    return;
  }
  assert.equal(readings[0].width, 0, "The top of the page has zero progress");
  for (const [index, reading] of readings.entries()) {
    const { width, fill, progress, gap, height, opacity, identity, pointerEvents } = reading;
    assert.ok(
      Math.abs(fill - progress) <= 0.02,
      `Bar progress matches scroll: ${JSON.stringify(reading)}`,
    );
    assert.equal(height, 2, "Reading bar is 2px tall");
    assert.equal(opacity, "1", "Reading bar stays opaque");
    assert.equal(identity, true, "Reading bar changes width with no transform");
    assert.equal(pointerEvents, "none", "Reading bar is pointer-transparent");
    if (index === 0) continue;
    assert.ok(width > readings[index - 1].width, "Bar grows at each scroll checkpoint");
    assert.ok(Math.abs(gap) <= 1, `Bar pins immediately below the top bar (gap ${gap}px)`);
  }
}

async function checkReport(page, url, scene, reduced, view) {
  // Give each scene a document load so its mount observer and CSP diagnostics start afresh.
  url.searchParams.set("s15", scene.hash);
  url.hash = scene.hash;
  await page.goto(url.href);
  const main = page.getByRole("main");
  await (
    scene.heading
      ? main.getByRole("heading", { name: scene.heading, exact: true }).first()
      : main.getByRole("navigation", { name: scene.navigation })
  ).waitFor();
  const { barMounted, sample } = await page.evaluate((ms) => {
    let timer;
    return Promise.race([
      window.__s15ReportMount,
      new Promise((_, reject) => {
        timer = setTimeout(
          () => reject(new Error(`window.__s15ReportMount timed out after ${ms}ms`)),
          ms,
        );
      }),
    ]).finally(() => clearTimeout(timer));
  }, evaluateTimeoutMs);
  assert.equal(barMounted, !reduced, `${scene.hash}: bar at page mount`);
  const frames = assertStill(sample, `${scene.hash}: first load (${view})`, reduced);
  await awaitFontsReady(page);
  const bar = page.locator(mark);
  assert.equal(await bar.count(), reduced ? 0 : 1);
  if (!reduced) assert.equal(await bar.getAttribute("aria-hidden"), "true");
  const readings = await scrollReadings(page, reduced);
  assertReadings(readings, reduced);
  await page.emulateMedia({ media: "print" });
  try {
    const printed = await bar.evaluateAll((elements) =>
      elements.some((el) => getComputedStyle(el).display !== "none"),
    );
    assert.equal(printed, false, `${scene.hash}: reading bar is hidden in print`);
  } finally {
    await page.emulateMedia({ media: "screen" });
  }
  return { hash: scene.hash, frames, readings, ...(await diagnostics(page)) };
}

async function checkEdge(table, reduced, hasCue) {
  return table.evaluate(
    async (table, { reduced, cue }) => {
      const { parentElement: scroller } = table;
      const surface = scroller.parentElement;
      const limit = scroller.scrollWidth - scroller.clientWidth;
      if (limit <= 1) throw new Error("The fixture table must genuinely overflow");
      const { sample } = window.__motionProbe;
      const readEdge = () => {
        const right = scroller.getBoundingClientRect().right;
        return Array.from(surface.children).find((node) => {
          if (!node.matches('[aria-hidden="true"].pointer-events-none')) return false;
          const rect = node.getBoundingClientRect();
          const style = getComputedStyle(node);
          return (
            Math.abs(rect.right - right) <= 2 &&
            rect.width > 0 &&
            rect.width < scroller.clientWidth / 2 &&
            rect.height > 0 &&
            style.backgroundImage.includes("gradient(") &&
            style.pointerEvents === "none" &&
            style.display !== "none" &&
            style.visibility === "visible" &&
            Number(style.opacity) > 0
          );
        });
      };
      const observations = [];
      for (const target of [0, limit, 0]) {
        scroller.scrollLeft = target;
        // Observe the painted frame after the scroll event. Under reduce this is already the endpoint.
        await new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));
        const first = Boolean(readEdge());
        const result = await sample(surface);
        const fade = readEdge();
        const cueNode = Array.from(table.closest("section").querySelectorAll("p")).find(
          (line) => line.textContent === cue,
        );
        observations.push({
          target,
          offset: scroller.scrollLeft,
          first,
          visible: Boolean(fade),
          cueVisible: Boolean(cueNode?.checkVisibility({ visibilityProperty: true })),
          frames: result.frames,
          settled: result.settled,
          overflow: result.overflow,
          state: result.state,
          animationCount: result.animationCount,
        });
        if (reduced && first !== Boolean(fade))
          throw new Error("Reduced-motion edge fade did not reach its endpoint on the first frame");
      }
      return observations;
    },
    { reduced, cue: hasCue ? cue : null },
  );
}

async function checkTables(page, url, reduced, assertServed) {
  await page.goto(url);
  assertServed();
  await page.getByText(cue, { exact: true }).waitFor();
  await awaitFontsReady(page);
  assertServed();
  assert.deepEqual(await page.evaluate(() => window.__s15TableMount()), []);
  const readings = [];
  for (const [index, name] of tableNames.entries()) {
    const table = page.getByRole("table", { name, exact: true });
    const edges = await checkEdge(table, reduced, index === 0);
    assert.deepEqual(
      edges.map(({ visible }) => visible),
      [true, false, true],
      name,
    );
    for (const edge of edges) {
      assert.ok(edge.settled && !edge.overflow && edge.frames >= 30, `${name}: bounded sample`);
      assert.ok(
        Math.abs(edge.target - edge.offset) <= 1,
        `${name}: reached the requested scroll edge`,
      );
      if (edge === edges[0] || reduced) {
        assert.equal(edge.state, "still", `${name}: no animation at first load or under reduce`);
        assert.equal(edge.animationCount, 0);
      }
    }
    if (index === 0)
      assert.ok(
        edges.every(({ cueVisible }) => cueVisible),
        "Scroll cue stays visible at both edges",
      );
    const fades = table
      .locator("xpath=../..")
      .locator(':scope > [aria-hidden="true"].pointer-events-none');
    assert.ok(await fades.count(), `${name}: fade must be mounted before entering print`);
    await page.emulateMedia({ media: "print" });
    try {
      assert.ok(
        await fades.evaluateAll((elements) =>
          elements.every((el) => getComputedStyle(el).display === "none"),
        ),
        `${name}: fades are hidden in print`,
      );
    } finally {
      await page.emulateMedia({ media: "screen" });
    }
    readings.push({ name, edges });
  }
  return { readings, ...(await diagnostics(page)) };
}

// The connected proof supplies the published run, an offline guard and the shared probe init script.
export async function checkMotionS15(context, { endpoint, run }) {
  const fixture = await fixtureBuild();
  const results = [];
  for (const [theme, width] of [
    ["light", 1440],
    ["dim", 1440],
    ["dark", 1440],
    ["light", 1024],
  ]) {
    for (const reduced of [false, true]) {
      const page = await context.newPage();
      const errors = [];
      page.on("pageerror", (error) => errors.push(error.message));
      try {
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
        await page.addInitScript((theme) => localStorage.setItem("credit-os:theme", theme), theme);
        await page.addInitScript(observeReportMount, mark);
        await page.addInitScript(observeTableMount, fixturePath);
        const { url: fixtureUrl, assertServed } = await serveFixture(page, endpoint, fixture);
        try {
          const reportUrl = new URL(`/report/${run}`, endpoint);
          const reports = [];
          const view = `${theme}, ${width}px, reduced motion ${reduced}`;
          for (const scene of scenes) {
            reports.push(await checkReport(page, reportUrl, scene, reduced, view));
            assert.equal(await page.locator("html").getAttribute("data-theme"), theme);
          }
          const tables = await checkTables(page, fixtureUrl, reduced, assertServed);
          assertServed();
          assert.equal(await page.locator("html").getAttribute("data-theme"), theme);
          assert.deepEqual(errors, []);
          results.push({ theme, width, reduced, reports, tables });
        } catch (error) {
          assertServed();
          throw error;
        }
      } finally {
        await page.close();
      }
    }
  }
  return results;
}
