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
const filterPath = (window) => `/signal/api/feed?view=foryou&window=${window}`;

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
  const current = JSON.parse(
    await readFile(path.join(web, "src/pages/signal/live/snapshot.sample.json"), "utf8"),
  ).scenes[0].snapshot;
  const { groups, channels, settings } = sample.scenes[0].snapshot;
  // The Shipping desk sample has no threads that would require adding stories to this feed.
  const group = current.groups.find(({ name }) => name === "Shipping desk");
  assert.ok(group && group.threads.length === 0, "the proof uses one group without threads");
  const channel = current.channels.groups.find(({ id }) => id === group.id);
  const setting = current.settings.groups.find(({ id }) => id === group.id);
  assert.ok(channel && setting, "the sample group is listed in Channels and Settings");
  groups.push(group);
  channels.groups.push(channel);
  settings.groups.push(setting);
  const stories = sample.scenes[0].snapshot.feed.stories.filter(({ kind }) => kind === "news");
  const requests = new Map();
  const reads = new Map([
    ["/connected/library", { catalogue: { real: [] }, workspace: { runs: {} } }],
    ["/connected/signal-linked", { linked: [] }],
    ["/connected/watchlists", { watchlists: [] }],
    ["/connected/signal/run-changes", { portfolios: [], runChanges: [], covenantQuickFilters: [] }],
  ]);
  let snapshot;
  let companions;
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    assert.equal(url.origin, origin, "the fixture uses same-origin requests only");
    if (url.pathname === "/signal") return route.fulfill({ contentType: "text/html", body: html });
    if (url.pathname === "/signal/api/snapshot") {
      await snapshot;
      return route.fulfill({ json: sample });
    }
    if (url.pathname === "/signal/api/feed") {
      const key = url.pathname + url.search;
      const request = requests.get(key);
      assert.equal(route.request().method(), "GET");
      assert.ok(request, `expected a held filtered request for ${key}`);
      requests.delete(key);
      await request;
      const cards = stories
        .filter((story) => key === filterPath("1Y") || story.headline !== headline)
        .map((story) => ({
          id: story.id,
          title: story.headline,
          kind: story.kind,
          source: story.source.name,
          link: story.url,
          summary: story.summary,
          saved: story.saved,
        }));
      return route.fulfill({
        json: { cards, total_matching: cards.length, lanes_status: { archive: "searched" } },
      });
    }
    if (url.pathname === "/connected/signal/run-changes") {
      await companions;
      return route.fulfill({ json: reads.get(url.pathname) });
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
  return {
    nextSnapshot() {
      const pending = Promise.withResolvers();
      snapshot = pending.promise;
      return pending.resolve;
    },
    nextCompanions() {
      const pending = Promise.withResolvers();
      companions = pending.promise;
      return pending.resolve;
    },
    nextFiltered(window) {
      const key = filterPath(window);
      assert.ok(!requests.has(key), `only one pending request for ${key}`);
      const pending = Promise.withResolvers();
      requests.set(key, pending.promise);
      return pending.resolve;
    },
  };
}

const loadingStories = (page) =>
  page.getByRole("region", { name: "Stories" }).and(page.locator('[aria-busy="true"]'));

async function waitForSkeleton(page) {
  await loadingStories(page).getByText("Loading stories").waitFor();
}

async function startFeed(page, reload = false) {
  if (reload) await page.reload();
  else await page.goto(`${origin}/signal`);
  await waitForSkeleton(page);
}

const timeWindow = (page) => page.getByRole("combobox", { name: "Time window" });

async function startFiltered(page, nextFiltered, window) {
  const release = nextFiltered(window);
  const requested = page.waitForRequest((request) => request.url() === origin + filterPath(window));
  await timeWindow(page).selectOption(window);
  await requested;
  await waitForSkeleton(page);
  assert.equal(
    await page.locator("#signal-content article").count(),
    0,
    "the held request replaces the old results with the loading skeleton",
  );
  return release;
}

function skeletonGrid(page) {
  // Locate the filtered pair by the actual loading skeleton before releasing the response.
  return loadingStories(page).evaluateHandle((node) => node.closest("[data-motion]").parentElement);
}

async function feedTarget(page, filtered) {
  return {
    grid: filtered ? await skeletonGrid(page) : await page.locator("#root").elementHandle(),
    skeleton: await loadingStories(page).elementHandle(),
    layers: filtered ? ":scope" : ":scope > div",
  };
}

// Injected as source text into every page: no reference to this module's scope.
// Records when each animate() call began, before the browser sets the animation's start time.
export function installFadeClock(proto = Element.prototype, clock = performance) {
  const created = new WeakMap();
  const animate = proto.animate;
  proto.animate = function (...args) {
    const at = clock.now();
    const result = animate.apply(this, args);
    created.set(result, at);
    return result;
  };
  return (animation) => created.get(animation) ?? null;
}

// Raw timing of every animation on the layers; a value the browser does not report is null.
export function readLayerFades(nodes, createdAt) {
  return Object.entries(nodes).flatMap(([layer, node]) =>
    (node?.getAnimations() ?? []).map((animation) => {
      const timing = animation.effect?.getComputedTiming();
      return {
        layer,
        createdAt: createdAt(animation) ?? null,
        start: animation.startTime ?? null,
        duration: timing?.duration ?? null,
        delay: timing?.delay ?? null,
        endDelay: timing?.endDelay ?? null,
        iterations: timing?.iterations ?? null,
        playbackRate: animation.playbackRate ?? null,
      };
    }),
  );
}

async function armFeed(page, target) {
  await page.evaluate(
    async ({ grid, skeleton, layers, leaving }) => {
      // Font swaps are independent of the loading transition being measured.
      await Promise.all(Array.from(document.fonts, (face) => face.load()));
      const shifts = [];
      const observer = new PerformanceObserver((list) => shifts.push(...list.getEntries()));
      observer.observe({ type: "layout-shift" });
      // The filtered feed sits in a results region whose top is set by the controls above it.
      const panel = grid.closest('section[aria-label="Feed results"]');
      const place = (rect) => {
        if (!panel) return { offset: null, panelTop: null, aboveBottom: null };
        const { top: panelTop, x: panelLeft } = panel.getBoundingClientRect();
        const above = panel.previousElementSibling;
        return {
          offset: rect.top - panelTop,
          panelTop,
          panelLeft,
          aboveBottom: above ? above.getBoundingClientRect().bottom : null,
        };
      };
      const before = grid.getBoundingClientRect();
      const layerLeft = grid.firstElementChild.getBoundingClientRect().x;
      const beforePlace = place(before);
      // Start the shared detector at the React commit, before the next animation frame.
      const enterLayer = () => grid.querySelector(`${layers} > [data-motion=""]`);
      let skeletonAtCommit;
      const committed = new MutationObserver(() => {
        if (!enterLayer()?.querySelector("article")) return;
        skeletonAtCommit = skeleton.isConnected;
        committed.disconnect();
        window.s16aProbe = window.__motionProbe.sample(grid, undefined, { markedOnly: true });
      });
      committed.observe(grid, { childList: true, subtree: true });
      window.s16aTrace = (async () => {
        try {
          const frames = [];
          let beforeCommit = performance.now();
          let runningBeforeCommit = 0;
          const describeAnimations = () =>
            document.getAnimations().map((a) => ({
              id: a.id,
              name: a.animationName ?? a.constructor.name,
              target: a.effect?.target?.className?.toString().slice(0, 80),
              playState: a.playState,
              startTime: a.startTime,
            }));
          for (let i = 0; i < 120 && frames.length < 30; i += 1) {
            const time = await new Promise(requestAnimationFrame);
            const incoming = enterLayer();
            const story = incoming?.querySelector("article");
            if (!story) {
              if (!frames.length) {
                beforeCommit = performance.now();
                runningBeforeCommit = document
                  .getAnimations()
                  .filter(({ playState }) => playState === "running").length;
              }
              continue;
            }
            const outgoing = grid.querySelector(`${layers} > ${leaving}`);
            const opacity = (node) => (node ? Number(getComputedStyle(node).opacity) : null);
            const rect = grid.getBoundingClientRect();
            frames.push({
              time,
              incoming: opacity(incoming ?? story),
              marked: incoming !== null,
              outgoing: opacity(outgoing),
              height: rect.height,
              top: rect.top,
              inLeft: incoming?.getBoundingClientRect().x ?? null,
              outLeft: outgoing?.getBoundingClientRect().x ?? null,
              count: grid.querySelectorAll(`${layers} > ${leaving}`).length,
              skeletonMounted: skeleton.isConnected,
              now: performance.now(),
              runningBeforeCommit,
              animations: frames.length < 6 ? describeAnimations() : undefined,
              fades: window.__s16aFade.read({ incoming, outgoing }, window.__s16aFade.createdAt),
              ...place(rect),
            });
          }
          const entries = [...shifts, ...observer.takeRecords()];
          return {
            before: { height: before.height, top: before.top, layerLeft, ...beforePlace },
            frames,
            beforeCommit,
            skeletonAtCommit,
            shifts: entries.map(({ value }) => value),
            // A source detached by then (the removed leaving layer) has a null node.
            sources: entries.flatMap((entry) =>
              entry.sources.map(({ node, previousRect, currentRect }) => ({
                inPanel: node && panel ? panel.contains(node) : null,
                // The panel's reported shift rectangle includes the skeleton's painted overflow.
                isPanel: node === panel,
                // A source pushed out of the viewport reports a zero-size current rectangle.
                gone: currentRect.width === 0 && currentRect.height === 0,
                top: previousRect.y,
                dx: currentRect.x - previousRect.x,
                dy: currentRect.y - previousRect.y,
              })),
            ),
          };
        } finally {
          committed.disconnect();
          observer.disconnect();
        }
      })();
    },
    { ...target, leaving },
  );
}

// Times the fade from when its animate() call began. A frame's timestamp is when the browser
// scheduled it, so a slow commit can leave the first one hundreds of milliseconds older than the
// fade it contains. `beforeCommit` is when the last frame without the stories ran: one 60 Hz frame
// earlier if unknown.
export function checkFadeTiming(frames, layers, beforeCommit = frames[0].time - 1000 / 60) {
  // Defaults apply to an undefined field only, for callers that pass just `{ start, duration }`.
  const whole = ({
    layer,
    start,
    createdAt = start,
    duration,
    delay = 0,
    endDelay = 0,
    iterations = 1,
    playbackRate = 1,
  }) => ({ layer, createdAt, start, duration, delay, endDelay, iterations, playbackRate });
  frames = frames.map((frame) => ({ ...frame, fades: frame.fades.map(whole) }));
  const first = frames[0];
  console.log("S16A-DIAG runningBeforeCommit", first.runningBeforeCommit);
  frames.slice(0, 6).forEach(({ time, animations }, index) => {
    console.log("S16A-DIAG frame", index, time, JSON.stringify(animations));
  });
  const completeAt = frames.findIndex(
    ({ incoming, outgoing }) => incoming === 1 && outgoing === null,
  );
  assert.ok(completeAt > 0, "the incoming layer reaches full opacity on its own");
  const complete = frames[completeAt];
  const sinceStart = first.fades.map(({ start }) => complete.time - start);
  const sinceCreated = first.fades.map(({ createdAt }) => complete.time - createdAt);
  const measured = `: ${JSON.stringify({
    beforeCommit,
    first: first.time,
    complete: complete.time,
    difference: complete.time - first.time,
    sinceStart,
    frames: frames.slice(0, completeAt + 1).map(({ time, now, fades }) => ({ time, now, fades })),
    sinceCreated,
  })}`;
  assert.ok(
    first.fades.length === layers &&
      new Set(first.fades.map(({ layer }) => layer)).size === layers &&
      first.fades.every(
        ({ createdAt, start }) =>
          Number.isFinite(createdAt) &&
          Number.isFinite(start) &&
          beforeCommit <= start &&
          beforeCommit <= createdAt &&
          createdAt <= first.now &&
          start <= first.now &&
          Math.abs(createdAt - start) <= 40,
      ),
    `each layer's only fade starts with the commit${measured}`,
  );
  assert.ok(
    frames.every(({ fades }) =>
      fades.every(
        (fade) =>
          fade.duration === 200 &&
          fade.delay === 0 &&
          fade.endDelay === 0 &&
          fade.iterations === 1 &&
          fade.playbackRate === 1,
      ),
    ),
    `every fade is 200 ms long${measured}`,
  );
  // The frozen 200 ms oracle allows for two display frames around commit and removal.
  assert.ok(
    [...sinceStart, ...sinceCreated].every((elapsed) => Math.abs(elapsed - 200) <= 40),
    `one 200 ms effect within frame resolution${measured}`,
  );
}

async function feedProof(page, reduce, { checkReservedSpace = false } = {}) {
  const { before, frames, beforeCommit, skeletonAtCommit, shifts, sources } = await page.evaluate(
    () => window.s16aTrace,
  );
  assert.equal(frames.length, 30, "sampled the feed commit and subsequent frames");
  assert.ok(
    frames.every(({ count }) => count <= 1),
    "there is at most one leaving skeleton",
  );
  const first = frames[0];
  if (checkReservedSpace) {
    const finalHeight = frames.at(-1).height;
    const reservedHeight = Math.max(before.height, finalHeight);
    assert.ok(
      frames.every(
        ({ height, outgoing }) =>
          height === (outgoing !== null && !reduce ? reservedHeight : finalHeight),
      ),
      "the filtered feed reserves the taller layer for the overlap and then fits the results",
    );
    assert.notEqual(before.offset, null, "the filtered feed is measured inside its results region");
    assert.ok(
      frames.every(({ offset }) => offset === before.offset),
      "the filtered feed keeps its position in the results region across the commit",
    );
    assert.ok(
      frames.every(({ panelTop }) => panelTop === before.panelTop),
      "the matching line keeps the filtered panel at its loading position in every frame",
    );
  } else {
    assert.equal(skeletonAtCommit, false, "the first frame mounts without the page skeleton");
    assert.ok(
      frames.every(
        ({ marked, count, skeletonMounted }) => marked && count === 0 && !skeletonMounted,
      ),
      "the entering Signal frame is the only layer throughout the first snapshot",
    );
  }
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
      frames.some(
        ({ incoming, outgoing }) =>
          between(incoming) && (checkReservedSpace ? between(outgoing) : outgoing === null),
      ),
      checkReservedSpace
        ? "skeleton and list have intermediate opacities in the same frame"
        : "the Signal frame fades in alone",
    );
    assert.ok(
      frames.every(
        ({ outgoing, height, top }) =>
          outgoing === null || (height === first.height && top === first.top),
      ),
      "the cell keeps its height during overlap",
    );
    checkFadeTiming(frames, checkReservedSpace ? 2 : 1, beforeCommit);
  }
  if (checkReservedSpace) {
    // The controls above may move the whole panel. The panel's layout-shift rect includes
    // painted overflow from the light theme's tile shadow, which reaches 16 px past the cell.
    // Check the panel's box and both layers' x positions frame by frame instead. Content below
    // the cell moves with its height and reports an empty current rect if pushed below the viewport.
    const panelShift = first.panelTop - before.panelTop;
    const cellBottom = before.top + before.height;
    assert.ok(
      frames.every(
        ({ panelLeft, inLeft, outLeft }) =>
          panelLeft === before.panelLeft &&
          (inLeft === null || inLeft === before.layerLeft) &&
          (outLeft === null || outLeft === before.layerLeft),
      ),
      "the results region and the cell's layers do not move sideways",
    );
    assert.ok(
      sources.every(
        ({ inPanel, isPanel, gone, top, dx, dy }) =>
          inPanel === false ||
          ((dx === 0 || isPanel || (gone && top >= cellBottom)) &&
            (dy === panelShift || top >= cellBottom)),
      ),
      "the filtered loading swap shifts nothing in its results region apart from the cell's growth",
    );
  } else {
    assert.deepEqual(shifts, [], "the loading swap has no layout-shift entries");
  }
  assert.equal(await page.getByRole("region", { name: "Stories" }).count(), 0);
  const probe = await page.evaluate(async () => ({
    ...(await window.s16aProbe),
    diagnostics: window.__motionProbe.diagnostics,
  }));
  assert.deepEqual(probe.diagnostics, { csp: [], styleElementsAdded: 0 });
  assert.ok(probe.settled);
  assert.deepEqual(probe.atRest, []);
  if (reduce) assert.equal(reducedState(probe), "still");
  return {
    before,
    frames,
    skeletonAtCommit,
    shifts,
    sources,
    probeFrames: probe.frames,
    csp: probe.diagnostics.csp,
  };
}

async function measureFeed(page, release, reduce, options = {}) {
  await armFeed(page, await feedTarget(page, options.checkReservedSpace));
  release();
  return feedProof(page, reduce, options);
}

async function printProof(page, release, capture, filtered = false) {
  const target = await feedTarget(page, filtered);
  release();
  await page.waitForFunction(
    ({ grid, skeleton, layers, leaving, filtered }) => {
      const outgoing = grid.querySelector(`${layers} > ${leaving}`);
      const incoming = grid.querySelector(`${layers} > [data-motion=""]`);
      const between = (node) => {
        const opacity = node && Number(getComputedStyle(node).opacity);
        return opacity > 0 && opacity < 1;
      };
      if (!incoming?.querySelector("article") || !between(incoming)) return false;
      if (filtered && !between(outgoing)) return false;
      window.s16aPrintNodes = { outgoing, incoming, skeleton };
      // Hold an observed WAAPI frame while Playwright switches media. The connected-node check
      // below also prevents a script-driven exit from disappearing early and passing vacuously.
      for (const node of [incoming, outgoing]) {
        for (const animation of node?.getAnimations() ?? []) animation.pause();
      }
      return true;
    },
    { ...target, leaving, filtered },
  );
  await page.emulateMedia({ media: "print" });
  const print = await page.evaluate(() => {
    const { incoming, outgoing, skeleton } = window.s16aPrintNodes;
    const style = getComputedStyle(incoming);
    return {
      bothMounted: incoming.isConnected && outgoing?.isConnected === true,
      skeletonMounted: skeleton.isConnected,
      outgoing: outgoing ? getComputedStyle(outgoing).display : null,
      incomingVisible: incoming.getClientRects().length > 0 && style.visibility === "visible",
      ...window.__motionProbe.printIssues(document.body),
      csp: window.__motionProbe.diagnostics.csp,
    };
  });
  if (filtered) {
    assert.ok(print.bothMounted, "print is sampled before either fading state unmounts");
    assert.equal(print.outgoing, "none");
  } else {
    assert.equal(print.skeletonMounted, false, "the first snapshot has no skeleton in print");
    assert.equal(print.outgoing, null, "the first snapshot prints the entering frame alone");
  }
  assert.ok(print.incomingVisible);
  assert.ok(print.printChecked >= (filtered ? 2 : 1));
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

async function rapidFilteredProof(page, nextFiltered) {
  const releaseFirst = await startFiltered(page, nextFiltered, "6M");
  const firstGrid = await skeletonGrid(page);
  const select = await timeWindow(page).elementHandle();
  const releaseSecond = nextFiltered("1Y");
  const requested = page.waitForRequest((request) => request.url() === origin + filterPath("1Y"));
  await page.evaluate(
    ({ firstGrid, select, leaving, headline }) => {
      const content = firstGrid.parentElement;
      const layers = '[data-motion=""], [data-motion="leaving"]';
      const between = (node) => {
        const opacity = node && Number(getComputedStyle(node).opacity);
        return opacity > 0 && opacity < 1;
      };
      window.s16aRapid = (async () => {
        const frames = [];
        let interrupted = false;
        for (let i = 0; i < 120; i += 1) {
          await new Promise(requestAnimationFrame);
          const story = content.querySelector("article");
          const skeleton = content.querySelector(
            '[aria-label="Stories"][aria-busy="true"]:not([inert] *)',
          );
          const grid = (skeleton ?? story)?.closest(layers)?.parentElement;
          const outgoing = content.querySelectorAll(leaving);
          const hasFinalStory = Array.from(content.querySelectorAll("article h2")).some(
            (heading) => heading.textContent === headline,
          );
          const entered = grid?.querySelector(':scope > [data-motion=""]');
          frames.push({
            layers: content.querySelectorAll(":scope > div > [data-motion]").length,
            leaving: outgoing.length,
            firstGridMounted: firstGrid.isConnected,
            loading: Boolean(skeleton),
            hasFinalStory,
          });
          if (
            !interrupted &&
            grid === firstGrid &&
            story &&
            between(entered) &&
            between(outgoing[0])
          ) {
            interrupted = true;
            // Start the next real request in the frame where both first-swap layers are fading.
            select.value = "1Y";
            select.dispatchEvent(new Event("change", { bubbles: true }));
          }
          if (interrupted && hasFinalStory && outgoing.length === 0) break;
        }
        return { interrupted, frames };
      })();
    },
    { firstGrid, select, leaving, headline },
  );
  releaseFirst();
  await requested;
  await waitForSkeleton(page);
  // Let the frame trace observe the second skeleton before releasing the second response.
  await page.evaluate(() => new Promise(requestAnimationFrame));
  releaseSecond();
  const trace = await page.evaluate(() => window.s16aRapid);
  assert.ok(trace.interrupted, "the second request interrupts a measured in-flight fade");
  assert.ok(
    trace.frames.every(({ layers, leaving }) => layers <= 2 && leaving <= 1),
    "neither filtered swap renders a third layer",
  );
  assert.ok(
    trace.frames.some(({ loading, firstGridMounted }) => loading && !firstGridMounted),
    "the second request drops the first pair and draws its skeleton",
  );
  const last = trace.frames.at(-1);
  assert.ok(
    last?.hasFinalStory && !last.firstGridMounted && last.layers === 1 && last.leaving === 0,
  );
  await page.getByRole("heading", { name: headline, exact: true }).waitFor();
  return trace;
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

export async function checkSignalS16a(launch, artifacts, label = "chromium") {
  const fixture = await fixtureBuild();
  const browser = await launch();
  try {
    return await runScene(browser, artifacts, label, fixture);
  } finally {
    await browser.close();
  }
}

async function runScene(browser, artifacts, label, fixture) {
  await mkdir(artifacts, { recursive: true });
  // D741 captures opt in. The ordinary proof works with a system browser and no bundled FFmpeg.
  const record = process.env.CREDIT_OS_RECORD_S16A === "1";
  const results = [];
  for (const [theme, width] of matrix) {
    for (const reduce of [false, true]) {
      const tag = `${label}-s16a-${theme}-${width}-${reduce ? "reduce" : "default"}`;
      const context = await browser.newContext({
        viewport: { width, height: 900 },
        reducedMotion: reduce ? "reduce" : "no-preference",
        serviceWorkers: "block",
        recordVideo: record ? { dir: artifacts } : undefined,
      });
      try {
        const { nextSnapshot, nextFiltered, nextCompanions } = await serve(context, fixture);
        await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
        await context.addInitScript(
          `window.__s16aFade = { createdAt: (${installFadeClock})(), read: ${readLayerFades} };`,
        );
        await context.addInitScript(
          (theme) => localStorage.setItem("credit-os:theme", theme),
          theme,
        );
        const page = await context.newPage();
        const release = nextSnapshot();
        // The frame reads the run-changes rail only after it mounts. Hold that read until the
        // first-load swap is measured, so the trace sees the swap alone, then require the rail.
        const releaseCompanions = nextCompanions();
        await startFeed(page);
        const signal = await measureFeed(page, release, reduce);
        const rail = page.getByRole("complementary", { name: "Recent run changes" });
        assert.equal(await rail.count(), 0, "the held rail read lands after the measured swap");
        releaseCompanions();
        await rail.waitFor();
        await page.getByText("Quick research note", { exact: true }).waitFor();
        const filtered = await measureFeed(
          page,
          await startFiltered(page, nextFiltered, "1Y"),
          reduce,
          { checkReservedSpace: true },
        );
        await page.getByRole("heading", { name: headline, exact: true }).waitFor();
        const rapidFiltered = reduce ? null : await rapidFilteredProof(page, nextFiltered);
        const filteredPrintCapture = reduce
          ? null
          : path.join(artifacts, `${tag}-filtered-print.png`);
        const filteredPrint = filteredPrintCapture
          ? await printProof(
              page,
              await startFiltered(page, nextFiltered, "6M"),
              filteredPrintCapture,
              true,
            )
          : null;
        if (filteredPrintCapture) await page.emulateMedia({ media: "screen" });
        const printCapture = reduce ? null : path.join(artifacts, `${tag}-print.png`);
        let print = null;
        if (printCapture) {
          const release = nextSnapshot();
          await startFeed(page, true);
          print = await printProof(page, release, printCapture);
        }
        if (printCapture) await page.emulateMedia({ media: "screen" });
        const readyFrames = await readyProof(page);
        const component = reduce ? null : await componentProof(page);
        const video = record ? page.video() : null;
        await page.close();
        let recording = null;
        if (record) {
          assert.ok(video, "D741 recording was requested");
          recording = path.join(artifacts, `${tag}.webm`);
          await video.saveAs(recording);
          await video.delete();
        }
        results.push({
          theme,
          width,
          reduce,
          signal,
          filtered,
          rapidFiltered,
          filteredPrint,
          filteredPrintCapture,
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
