import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { build } from "vite";
import browserLauncher from "../../docs/design/preview/test-browser.cjs";
import { animationCounts, installProbe, motionState, reducedState } from "./motion-probe.mjs";

const web = path.resolve(import.meta.dirname, "..");
const origin = "http://127.0.0.1:4173";
const leaving = '[data-motion="leaving"]';
const headline = "Corvane Packaging to close two plants as volumes fall";
const matrix = [
  ["light", 1440],
  ["dim", 1440],
  ["dark", 1440],
  ["light", 1024],
];
const between = (opacity) => opacity > 0 && opacity < 1;

// The in-memory fixture mounts real app components. It supplies the service's retained snapshot
// and simple content of known height for the isolated interruption and empty-state comparisons.
const entry = `
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { MotionRoot } from "./motion/MotionRoot";
import { SignalLive } from "./pages/signal/live/SignalLive";
import { SignalPage } from "./pages/signal/SignalPage";
import { SourceContext } from "./pages/source";
import snapshot from "../fixtures/signal-live.json";
import "./index.css";

const modules = import.meta.glob("./motion/CrossFade.tsx", { eager: true });
const container = document.getElementById("root");
const root = createRoot(container);
document.documentElement.dataset.theme = localStorage.getItem("credit-os:theme");
window.s16aShow = (state) => {
  let content;
  if (state === "live") content = <SignalLive />;
  else if (state === "ready") content = (
    <SourceContext value={{ schema: "credit-os-data/1", issuers: [], signal: snapshot }}>
      <SignalPage kind="feed" params={{ scene: "main", view: "for-you" }} />
    </SourceContext>
  );
  else {
    const CrossFade = modules["./motion/CrossFade.tsx"]?.CrossFade;
    if (!CrossFade) throw new Error("S16a CrossFade module is missing");
    content = (
      <CrossFade stateKey={state}>
        {state === "empty" ? null : (
          <div data-choice={state} style={{ height: state === "first" ? 144 : 80 }}>{state}</div>
        )}
      </CrossFade>
    );
  }
  flushSync(() => root.render(<MotionRoot>{content}</MotionRoot>));
  container.dataset.sceneState = state;
};
if (!location.search) window.s16aShow("live");
`;

async function fixtureBuild() {
  const input = path.join(web, "src", "__motion-proof-s16a.tsx");
  const { output } = await build({
    root: web,
    configFile: path.join(web, "vite.connected.config.ts"),
    logLevel: "error",
    plugins: [
      {
        name: "s16a-fixture",
        resolveId: (id) => (id === input ? input : null),
        load: (id) => (id === input ? entry : null),
      },
    ],
    build: { write: false, rollupOptions: { input } },
  });
  const files = new Map(output.map((item) => [`/${item.fileName}`, item]));
  const script = output.find((file) => file.type === "chunk" && file.isEntry);
  const css = output.find((file) => file.fileName.endsWith(".css"));
  assert.ok(script && css, "the fixture emits an external script and stylesheet");
  const html = (await readFile(path.join(web, "connected.html"), "utf8"))
    .replace("connect-src 'none'", "connect-src 'self'")
    .replace(
      '<script src="./assets/theme-init.js"></script>',
      `<link rel="stylesheet" href="/${css.fileName}" />`,
    )
    .replace("/src/connected-main.tsx", `/${script.fileName}`);
  return { files, html };
}

async function serve(context, { files, html }) {
  const sample = JSON.parse(await readFile(path.join(web, "fixtures/signal-live.json"), "utf8"));
  const reads = new Map([
    ["/connected/library", { catalogue: { real: [] }, workspace: { runs: {} } }],
    ["/connected/signal-linked", { linked: [] }],
    ["/connected/watchlists", { watchlists: [] }],
    ["/connected/signal/run-changes", { portfolios: [], runChanges: [], covenantQuickFilters: [] }],
  ]);
  let snapshot;
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    assert.equal(url.origin, origin, "the fixture uses same-origin requests only");
    if (url.pathname === "/signal") return route.fulfill({ contentType: "text/html", body: html });
    if (url.pathname === "/signal/api/snapshot") {
      await snapshot;
      return route.fulfill({ json: sample });
    }
    if (reads.has(url.pathname)) return route.fulfill({ json: reads.get(url.pathname) });
    const file = files.get(url.pathname);
    if (file) {
      const contentType = {
        ".css": "text/css",
        ".js": "text/javascript",
        ".svg": "image/svg+xml",
        ".woff2": "font/woff2",
      }[path.extname(file.fileName)];
      return route.fulfill({ contentType, body: file.code ?? Buffer.from(file.source) });
    }
    return route.fulfill({ path: path.join(web, "public", url.pathname) });
  });
  return () => {
    const pending = Promise.withResolvers();
    snapshot = pending.promise;
    return pending.resolve;
  };
}

async function startFeed(page, reload = false) {
  if (reload) await page.reload();
  else await page.goto(`${origin}/signal`);
  await page
    .getByRole("region", { name: "Stories", busy: true })
    .getByText("Loading stories")
    .waitFor();
}

async function armFeed(page) {
  await page.evaluate(async (leaving) => {
    // Font swaps are independent of the loading transition being measured.
    await Promise.all(Array.from(document.fonts, (face) => face.load()));
    const shifts = [];
    const observer = new PerformanceObserver((list) => shifts.push(...list.getEntries()));
    observer.observe({ type: "layout-shift" });
    // Start the shared detector at the React commit, before the next animation frame.
    const root = document.getElementById("root");
    const committed = new MutationObserver(() => {
      if (!root.querySelector("#signal-content article")) return;
      committed.disconnect();
      window.s16aProbe = window.__motionProbe.sample(root, undefined, { markedOnly: true });
    });
    committed.observe(root, { childList: true, subtree: true });
    window.s16aTrace = (async () => {
      try {
        const frames = [];
        for (let i = 0; i < 120 && frames.length < 30; i += 1) {
          const time = await new Promise(requestAnimationFrame);
          const story = document.querySelector("#signal-content article");
          if (!story) continue;
          const incoming = story.closest("[data-motion]");
          const outgoing = document.querySelector(leaving);
          const opacity = (node) => (node ? Number(getComputedStyle(node).opacity) : null);
          const rect = (incoming ?? story).parentElement.getBoundingClientRect();
          frames.push({
            time,
            incoming: opacity(incoming ?? story),
            marked: incoming !== null,
            outgoing: opacity(outgoing),
            height: rect.height,
            top: rect.top,
            count: document.querySelectorAll(leaving).length,
          });
        }
        return { frames, shifts: [...shifts, ...observer.takeRecords()].map(({ value }) => value) };
      } finally {
        committed.disconnect();
        observer.disconnect();
      }
    })();
  }, leaving);
}

async function feedProof(page, reduce) {
  const { frames, shifts } = await page.evaluate(() => window.s16aTrace);
  assert.equal(frames.length, 30, "sampled the feed commit and subsequent frames");
  assert.ok(
    frames.every(({ count }) => count <= 1),
    "there is at most one leaving skeleton",
  );
  const first = frames[0];
  if (reduce) {
    assert.ok(
      frames.every(
        ({ incoming, outgoing, height, top }) =>
          incoming === 1 &&
          (outgoing === null || outgoing === 0) &&
          height === first.height &&
          top === first.top,
      ),
      "the reduced feed is still from its first frame",
    );
  } else {
    assert.ok(first.marked, "the story list enters through CrossFade");
    assert.ok(
      frames.some(({ incoming, outgoing }) => between(incoming) && between(outgoing)),
      "skeleton and list have intermediate opacities in the same frame",
    );
    assert.ok(
      frames.every(
        ({ outgoing, height, top }) =>
          outgoing === null || (height === first.height && top === first.top),
      ),
      "the cell keeps its height during overlap",
    );
    const complete = frames.find(({ incoming, outgoing }) => incoming === 1 && outgoing === null);
    assert.ok(complete, "the skeleton leaves and the list reaches full opacity");
    // The frozen 200 ms oracle allows for two display frames around commit and removal.
    assert.ok(
      Math.abs(complete.time - first.time - 200) <= 40,
      "one 200 ms effect within frame resolution",
    );
  }
  assert.deepEqual(shifts, [], "the loading swap has no layout-shift entries");
  assert.equal(await page.getByRole("region", { name: "Stories" }).count(), 0);
  const probe = await page.evaluate(async () => ({
    ...(await window.s16aProbe),
    diagnostics: window.__motionProbe.diagnostics,
  }));
  assert.deepEqual(probe.diagnostics, { csp: [], styleElementsAdded: 0 });
  assert.ok(probe.settled);
  assert.deepEqual(probe.atRest, []);
  if (reduce) assert.equal(reducedState(probe), "still");
  return { frames, shifts, probeFrames: probe.frames, csp: probe.diagnostics.csp };
}

async function printProof(page, release, capture) {
  await startFeed(page, true);
  release();
  await page.waitForFunction((leaving) => {
    const outgoing = document.querySelector(leaving);
    const incoming = document.querySelector("#signal-content article")?.closest("[data-motion]");
    const between = (node) => {
      const opacity = node && Number(getComputedStyle(node).opacity);
      return opacity > 0 && opacity < 1;
    };
    if (!between(outgoing) || !between(incoming)) return false;
    window.s16aPrintNodes = { outgoing, incoming };
    // Hold an observed WAAPI frame while Playwright switches media. The connected-node check
    // below also prevents a script-driven exit from disappearing early and passing vacuously.
    for (const node of [incoming, outgoing]) {
      for (const animation of node.getAnimations()) animation.pause();
    }
    return true;
  }, leaving);
  await page.emulateMedia({ media: "print" });
  const print = await page.evaluate(() => {
    const { incoming, outgoing } = window.s16aPrintNodes;
    const style = getComputedStyle(incoming);
    return {
      bothMounted: incoming.isConnected && outgoing.isConnected,
      outgoing: getComputedStyle(outgoing).display,
      incomingVisible: incoming.getClientRects().length > 0 && style.visibility === "visible",
      ...window.__motionProbe.printIssues(document.body),
      csp: window.__motionProbe.diagnostics.csp,
    };
  });
  assert.ok(print.bothMounted, "print is sampled before either fading state unmounts");
  assert.equal(print.outgoing, "none");
  assert.ok(print.incomingVisible);
  assert.ok(print.printChecked >= 2);
  assert.deepEqual(print.issues, []);
  assert.deepEqual(print.csp, []);
  await page.screenshot({ path: capture });
  return print;
}

async function readyProof(page) {
  await page.goto(`${origin}/signal?fixture`);
  const ready = await page.evaluate(async () => {
    await Promise.all(Array.from(document.fonts, (face) => face.load()));
    const root = document.getElementById("root");
    const trigger = { click: () => window.s16aShow("ready") };
    const probe = window.__motionProbe;
    return { ...(await probe.sample(root, trigger)), diagnostics: probe.diagnostics };
  });
  assert.ok(ready.settled && !ready.overflow, "bounded sampling of the ready feed");
  assert.equal(
    motionState({ ...ready.afterFirst, animationCount: ready.animationCount }),
    "still",
    "a ready feed mounts without an animation",
  );
  assert.equal(ready.animationCount, 0);
  assert.deepEqual(ready.atRest, []);
  assert.deepEqual(ready.diagnostics, { csp: [], styleElementsAdded: 0 });
  await page.getByRole("heading", { name: headline }).waitFor();
  return ready.frames;
}

async function componentProof(page) {
  const trace = await page.evaluate(async (leaving) => {
    const root = document.getElementById("root");
    function read() {
      return {
        height: root.getBoundingClientRect().height,
        outgoing: root.querySelector(leaving)?.textContent ?? null,
        keys: Array.from(root.querySelectorAll("[data-choice]"), (node) => node.dataset.choice),
        leaving: root.querySelectorAll(leaving).length,
      };
    }
    async function frames() {
      const rows = [read()];
      for (let i = 1; i < 30; i += 1) {
        await new Promise(requestAnimationFrame);
        rows.push(read());
      }
      return rows;
    }
    window.s16aShow("first");
    window.s16aShow("second");
    const beforeInterrupt = read();
    await new Promise(requestAnimationFrame);
    window.s16aShow("third");
    const rapid = await frames();
    window.s16aShow("empty");
    const empty = await frames();
    return { beforeInterrupt, rapid, empty, noLeftover: root.childElementCount === 0 };
  }, leaving);
  assert.equal(trace.beforeInterrupt.outgoing, "first");
  assert.equal(trace.beforeInterrupt.height, 144);
  assert.equal(trace.rapid[0].outgoing, "second");
  assert.ok(
    trace.rapid.every(
      ({ keys, leaving }) =>
        keys.includes("third") && keys.length <= 2 && !keys.includes("first") && leaving <= 1,
    ),
  );
  assert.deepEqual(trace.rapid.at(-1).keys, ["third"]);
  assert.equal(trace.empty[0].outgoing, "third");
  assert.ok(
    trace.empty.every(({ outgoing, height }) => height === (outgoing ? 80 : 0)),
    "the cell holds its full height until the leaving state is gone",
  );
  assert.equal(trace.empty.at(-1).height, 0);
  assert.ok(trace.noLeftover);
  return trace;
}

export async function checkSignalS16a(browser, artifacts, label = "chromium") {
  const fixture = await fixtureBuild();
  return runScene(browser, artifacts, label, fixture);
}

async function runScene(browser, artifacts, label, fixture) {
  await mkdir(artifacts, { recursive: true });
  const results = [];
  for (const [theme, width] of matrix) {
    for (const reduce of [false, true]) {
      const tag = `${label}-s16a-${theme}-${width}-${reduce ? "reduce" : "default"}`;
      const context = await browser.newContext({
        viewport: { width, height: 900 },
        reducedMotion: reduce ? "reduce" : "no-preference",
        serviceWorkers: "block",
        recordVideo: { dir: artifacts },
      });
      try {
        const nextSnapshot = await serve(context, fixture);
        await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
        await context.addInitScript(
          (theme) => localStorage.setItem("credit-os:theme", theme),
          theme,
        );
        const page = await context.newPage();
        const release = nextSnapshot();
        await startFeed(page);
        await armFeed(page);
        release();
        const signal = await feedProof(page, reduce);
        const printCapture = reduce ? null : path.join(artifacts, `${tag}-print.png`);
        const print = printCapture ? await printProof(page, nextSnapshot(), printCapture) : null;
        if (printCapture) await page.emulateMedia({ media: "screen" });
        const readyFrames = await readyProof(page);
        const component = reduce ? null : await componentProof(page);
        const video = page.video();
        await page.close();
        const recording = path.join(artifacts, `${tag}.webm`);
        await video.saveAs(recording);
        await video.delete();
        results.push({
          theme,
          width,
          reduce,
          signal,
          print,
          printCapture,
          readyFrames,
          component,
          recording,
        });
      } finally {
        await context.close();
      }
    }
  }
  await writeFile(
    path.join(artifacts, `${label}-s16a.json`),
    JSON.stringify(results, null, 2) + "\n",
  );
  return results;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const fixture = await fixtureBuild();
  const browser = await browserLauncher.launchBrowser();
  try {
    await runScene(browser, path.resolve(web, "../proof-artifacts/s16a"), "chromium", fixture);
  } finally {
    await browser.close();
  }
}
