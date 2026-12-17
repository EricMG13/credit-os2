import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { build } from "vite";
import { animationCounts, installProbe, motionState, reducedState } from "./motion-probe.mjs";

const web = path.resolve(import.meta.dirname, "..");
const origin = "http://127.0.0.1:4173";
const matrix = [
  ["light", 1440],
  ["dim", 1440],
  ["dark", 1440],
  ["light", 1024],
];
const corvane = "Corvane Packaging to close two plants as volumes fall";
const tessaly = "Competition authority opens in-depth review of Tessaly Telecom's tower sale";
const brightwell = "Brightwell Foods extends its term loan by three years";
const lenmark = "Lenmark Retail secures a covenant waiver from its banks";
const halvorsen = "Northgate Ratings downgrades Halvorsen Marine to B+";
const cursor = "2026-12-01T12:00:00+00:00|1";
const markSelector = '[data-motion="mark"]';

// Compile the production Signal pages, CSS and Motion provider. Only the snapshot and HTTP
// replies are chosen by the proof. This fixture is never written to the product build.
const entry = `
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { MotionRoot } from "./motion/MotionRoot";
import { SignalLive } from "./pages/signal/live/SignalLive";
import { SignalPage } from "./pages/signal/SignalPage";
import { SourceContext } from "./pages/source";
import sample from "../test-fixtures/signal-scenes.json";
import "./index.css";

const root = createRoot(document.getElementById("root"));
window.s16bShow = (waiting) => {
  const scene = structuredClone(sample.slice.scenes[0]);
  const view = scene.snapshot.feed.views["for-you"];
  view.top = ["corvane", "tessaly"];
  view.latest = ["tessaly", "corvane"];
  view.older = ["lenmark"];
  view.waiting = waiting ? { label: "1 new story", ids: ["brightwell"] } : null;
  const signal = { ...sample.slice, scenes: [scene] };
  flushSync(() => root.render(
    <MotionRoot>
      <SourceContext value={{ schema: "credit-os-data/1", issuers: [], signal }}>
        <SignalPage kind="feed" params={{ scene: "main", view: "for-you" }} />
      </SourceContext>
    </MotionRoot>
  ));
};
if (location.pathname === "/live") root.render(<MotionRoot><SignalLive /></MotionRoot>);
`;

async function fixtureBuild() {
  const input = path.join(web, "src/__motion-proof-s16b.tsx");
  const { output } = await build({
    root: web,
    configFile: path.join(web, "vite.connected.config.ts"),
    logLevel: "error",
    plugins: [
      {
        name: "s16b-fixture",
        resolveId: (id) => (id === input ? input : null),
        load: (id) => (id === input ? entry : null),
      },
    ],
    build: { write: false, rollupOptions: { input } },
  });
  const script = output.find((file) => file.type === "chunk" && file.isEntry);
  const css = output.find((file) => file.fileName.endsWith(".css"));
  assert.ok(script && css, "S16b fixture needs the compiled script and stylesheet");
  const html = (await readFile(path.join(web, "connected.html"), "utf8"))
    .replace("connect-src 'none'", "connect-src 'self'")
    .replace("</head>", `<link rel="stylesheet" href="/${css.fileName}" /></head>`)
    .replace("/src/connected-main.tsx", `/${script.fileName}`);
  return { html, files: new Map(output.map((file) => [`/${file.fileName}`, file])) };
}

async function serve(context, { html, files }) {
  const snapshot = JSON.parse(await readFile(path.join(web, "fixtures/signal-live.json"), "utf8"));
  const stories = snapshot.scenes[0].snapshot.feed.stories;
  const card = (id) => {
    const story = stories.find((story) => story.id === id);
    assert.ok(story, `The retained Signal snapshot needs story ${id}`);
    const { headline: title, kind, source, url: link } = story;
    return { id, title, kind, source: source.name, link };
  };
  const pages = [["1"], ["2", "3", "5", "6"]].map((ids) => ids.map(card));
  const replies = new Map([
    ["/connected/library", { catalogue: { real: [] }, workspace: { runs: {} } }],
    ["/connected/signal-linked", { linked: [] }],
    ["/connected/watchlists", { watchlists: [] }],
    ["/connected/signal/run-changes", { portfolios: [], runChanges: [], covenantQuickFilters: [] }],
  ]);

  await context.route("**/*", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    assert.equal(url.origin, origin, "S16b proof requests stay on the fixture origin");
    assert.equal(request.method(), "GET", "arrivals and pagination only read the service");
    const { pathname } = url;
    if (pathname === "/sample" || pathname === "/live") {
      return route.fulfill({ contentType: "text/html", body: html });
    }
    if (pathname === "/signal/api/snapshot") return route.fulfill({ json: snapshot });
    if (pathname === "/signal/api/feed") {
      assert.equal(url.searchParams.get("view"), "latest");
      assert.equal(url.searchParams.get("window"), "1Y");
      const before = url.searchParams.get("before");
      const more = before === null;
      if (!more) assert.equal(before, cursor, "Load more uses the cursor returned for this window");
      return route.fulfill({
        json: {
          cards: pages[more ? 0 : 1],
          total_matching: 5,
          truncated: more,
          next_before: more ? cursor : null,
          lanes_status: { archive: "searched" },
        },
      });
    }
    if (replies.has(pathname)) return route.fulfill({ json: replies.get(pathname) });
    const file = files.get(pathname);
    if (file) {
      const contentType = {
        ".css": "text/css",
        ".js": "text/javascript",
        ".svg": "image/svg+xml",
        ".woff2": "font/woff2",
      }[path.extname(pathname)];
      return route.fulfill({ contentType, body: file.code ?? Buffer.from(file.source) });
    }
    // A retained snapshot has no logo service; the real card draws its monogram on a 404.
    if (pathname.startsWith("/signal/api/")) return route.fulfill({ status: 404 });
    return route.fulfill({ path: path.join(web, "public", pathname) });
  });
}

const content = (page) => page.locator("#signal-content");
const show = (page) => content(page).getByRole("button", { name: "Show 1 new story", exact: true });
const title = (page, name) => content(page).getByRole("heading", { level: 2, name, exact: true });
const names = (frame) => Object.keys(frame.cards);
const partial = (value) => value > 0 && value < 1;
const firstPartial = (frames, read) => frames.find(({ state }) => partial(read(state)))?.time;

async function measure(page, { stage, expected, target = null, value = null }) {
  return page.evaluate(
    async ({ stage, expected, target, value, markSelector }) => {
      const mounting = stage === "ready" || stage === "ready with pill";
      const kindChange = stage === "filter" || stage === "clear filter";
      const root = document.querySelector(mounting ? "#root" : "#signal-content");
      const activePanel = () => root.querySelector('section[aria-label="Feed results"]');
      const sampleRoot =
        stage === "search" || stage === "clear search" || stage === "order" ? activePanel() : root;
      if (!sampleRoot) throw new Error(`Missing sample root for ${stage}`);
      const listSelector = "#signal-content .cs-sig-tile.divide-y";
      const liveSelector = '#signal-content [aria-live="polite"]';
      const announcements = new Set(root.querySelectorAll(liveSelector));
      const older = Array.from(root.querySelectorAll("button")).find(
        (button) => button.textContent === "Show older",
      );
      const markOf = (node) => node.querySelector(markSelector);
      const waiting = () =>
        root.querySelector(`${liveSelector} button[aria-label="Show 1 new story"]`);
      const read = () => {
        const list = root.querySelector(listSelector);
        const level = (node) => Number(getComputedStyle(node).opacity);
        const pill = waiting();
        const live = pill?.closest(liveSelector);
        const carrier = pill?.closest("[data-motion]");
        const transform = carrier && getComputedStyle(carrier).transform;
        const markCount = root.querySelectorAll(markSelector).length;
        const scrollTop = root.scrollTop + window.scrollY;
        const cardEntries = Array.from(list?.children ?? [], (article) => {
          const mark = markOf(article);
          const style = getComputedStyle(article);
          const box = article.getBoundingClientRect();
          const edge = mark?.getBoundingClientRect();
          return [
            article.querySelector("h2")?.textContent,
            {
              tag: article.localName,
              moving: article.hasAttribute("data-motion"),
              opacity: Number(style.opacity),
              y: box.top + scrollTop,
              projected:
                style.transform !== "none" && !new DOMMatrixReadOnly(style.transform).isIdentity,
              hairline: Math.max(
                parseFloat(style.borderTopWidth),
                parseFloat(style.borderBottomWidth),
              ),
              mark: mark && {
                opacity: level(mark),
                edge:
                  edge.width === 2 &&
                  edge.left === box.left &&
                  Math.abs(edge.height - box.height) <= 1,
                decoration:
                  mark.getAttribute("aria-hidden") === "true" &&
                  getComputedStyle(mark).pointerEvents === "none" &&
                  mark.textContent === "",
              },
            },
          ];
        });
        return {
          cards: Object.fromEntries(cardEntries),
          markCount,
          pill: pill && {
            opacity: level(carrier ?? pill),
            y: transform && transform !== "none" ? new DOMMatrixReadOnly(transform).m42 : 0,
            liveMounted: announcements.has(live),
            marked: Boolean(carrier && live?.contains(carrier)),
            leaving: carrier?.getAttribute("data-motion") === "leaving",
            inert: carrier?.inert === true && carrier.getAttribute("aria-hidden") === "true",
          },
        };
      };
      const before = read();
      const panel = activePanel();
      const originalList = root.querySelector(listSelector);
      const originalLive = waiting()?.closest(liveSelector);
      let panelAnimations = 0;
      let panelStyleMutations = 0;
      const pendingPanelStyles = [];
      const panelStyleObserver = new MutationObserver((records) => {
        for (const record of records) pendingPanelStyles.push(record);
      });
      const countPanelAnimations = () => {
        const currentPanel = activePanel();
        if (!currentPanel) return;
        let running = 0;
        for (const { effect, playState, pending } of document.getAnimations()) {
          if (!effect?.target || !currentPanel.contains(effect.target)) continue;
          if (!pending && playState !== "running") continue;
          const { duration, activeDuration } = effect.getComputedTiming();
          if (duration > 0 || activeDuration > 0) running += 1;
        }
        panelAnimations = Math.max(panelAnimations, running);
      };
      const countPanelStyleWrites = () => {
        const currentPanel = activePanel();
        const records = [...pendingPanelStyles, ...panelStyleObserver.takeRecords()];
        pendingPanelStyles.length = 0;
        const nextValues = new Map();
        for (let i = records.length - 1; i >= 0; i -= 1) {
          const { target, attributeName: attr, oldValue } = records[i];
          if (attr !== "style" || !target.isConnected || !currentPanel?.contains(target)) continue;
          const current = nextValues.has(target)
            ? nextValues.get(target)
            : target.getAttribute("style");
          if (current !== oldValue) panelStyleMutations += 1;
          nextValues.set(target, oldValue);
        }
      };
      const shifts = [];
      const shiftObserver = new PerformanceObserver((list) => shifts.push(...list.getEntries()));
      shiftObserver.observe({ type: "layout-shift" });
      const nextFrame = () =>
        new Promise((resolve) =>
          requestAnimationFrame((time) => setTimeout(() => resolve(time), 0)),
        );
      let committedAt;
      let committed;
      const commit = new Promise((resolve) => {
        committed = resolve;
      });
      const watcher = new MutationObserver(() => {
        const state = read();
        const cardNames = Object.keys(state.cards);
        if (stage === "pill" ? !state.pill : cardNames.length !== expected.length) return;
        if (stage !== "pill" && !expected.every((name, index) => cardNames[index] === name)) return;
        committedAt = performance.now();
        sampleRoot.dataset.sceneState = stage;
        watcher.disconnect();
        committed(state);
      });
      watcher.observe(root, { childList: true, subtree: true });

      async function markTail(initial) {
        if (stage !== "show" || !initial.markCount) return [];
        // The shared probe covers the initial hold. Sample again across its end and the fade.
        await new Promise((resolve) => setTimeout(resolve, 920));
        const frames = [];
        for (let i = 0; i < 60; i++) {
          const time = (await nextFrame()) - committedAt;
          const state = read();
          frames.push({
            time,
            count: state.markCount,
            opacity: state.cards[expected[0]].mark?.opacity,
          });
          if (!state.markCount || time > 1350) break;
        }
        return frames;
      }

      try {
        const detector = window.__motionProbe.sample(sampleRoot, {
          click() {
            if (mounting || stage === "pill") window.s16bShow(stage !== "ready");
            else if (kindChange) {
              target.value = value;
              target.dispatchEvent(new Event("change", { bubbles: true }));
            } else if (value !== null) {
              const { set } = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
              set.call(target, value);
              target.dispatchEvent(new InputEvent("input", { bubbles: true, data: value }));
            } else target.click();
          },
        });
        const frames = [];
        const capture = async (initial) => {
          for (let i = 0; i < 150; i++) {
            const time = (await nextFrame()) - committedAt;
            frames.push({ time, state: read() });
            if (kindChange) {
              countPanelAnimations();
              if (i === 0) {
                const currentPanel = activePanel();
                if (currentPanel) {
                  panelStyleObserver.observe(currentPanel, {
                    subtree: true,
                    attributes: true,
                    attributeOldValue: true,
                    attributeFilter: ["style"],
                  });
                }
              } else {
                countPanelStyleWrites();
              }
            }
            if (frames.length >= 30 && (stage !== "show" || time >= 545)) break;
          }
          return initial;
        };
        const tail = commit.then(markTail);
        const [sample, initial] = await Promise.all([detector, commit.then(capture)]);
        if (kindChange) {
          countPanelAnimations();
          countPanelStyleWrites();
        }
        const related = [
          originalList,
          originalLive,
          older,
          root.querySelector(listSelector),
          waiting()?.closest(liveSelector),
        ];
        const layoutShifts = [...shifts, ...shiftObserver.takeRecords()].map((entry) => ({
          value: entry.value,
          sources: entry.sources.map(({ node, previousRect, currentRect }) => ({
            element: node?.nodeName ?? null,
            dx: currentRect.x - previousRect.x,
            dy: currentRect.y - previousRect.y,
            related:
              (panel !== null && node === panel) ||
              related.some((element) => element?.contains(node)) ||
              Boolean(node?.closest?.('[aria-label="Key"]')),
            detached: !node?.isConnected || !currentRect.width || !currentRect.height,
            diag: node
              ? {
                  nodeName: node.nodeName,
                  id: node.id ?? null,
                  className: String(node.className?.baseVal ?? node.className ?? ""),
                  data: Object.fromEntries(
                    [...(node.attributes ?? [])]
                      .filter(({ name }) => name.startsWith("data-"))
                      .map(({ name, value }) => [name, value]),
                  ),
                  outerHTML: (node.outerHTML ?? "").slice(0, 300),
                  parents: (() => {
                    const chain = [];
                    for (let up = node.parentElement; up && chain.length < 6; up = up.parentElement)
                      chain.push(`${up.nodeName}.${String(up.className?.baseVal ?? up.className ?? "")}`);
                    return chain;
                  })(),
                  dx: currentRect.x - previousRect.x,
                  dy: currentRect.y - previousRect.y,
                  stage,
                }
              : null,
          })),
        }));
        return {
          before,
          initial,
          frames,
          sample,
          panelAnimations,
          panelStyleMutations,
          markTail: await tail,
          layoutShifts,
          liveRetained: originalLive?.isConnected,
        };
      } finally {
        watcher.disconnect();
        shiftObserver.disconnect();
        panelStyleObserver.disconnect();
      }
    },
    { stage, expected, target, value, markSelector },
  );
}

function frameInterval(frames) {
  const intervals = frames.slice(1).map(({ time }, i) => time - frames[i].time);
  intervals.sort((a, b) => a - b);
  const middle = (intervals.length - 1) / 2;
  return (intervals[Math.floor(middle)] + intervals[Math.ceil(middle)]) / 2;
}

function checkFrames(result, expected, still) {
  const { sample, frames } = result;
  assert.ok(
    sample.settled && !sample.overflow && frames.length >= 30,
    "bounded shared probe settled",
  );
  assert.deepEqual(sample.atRest, [], "all rendered motion nodes reach their resting styles");
  assert.deepEqual(names(frames.at(-1).state), expected);
  assert.ok(
    Object.values(frames.at(-1).state.cards).every(({ tag }) => tag === "article"),
    "cards are direct article children",
  );
  if (still) {
    assert.equal(reducedState(sample), "still", "no animation after the committed frame");
    assert.ok(
      Object.values(frames[0].state.cards).every(({ opacity }) => opacity === 1),
      "every card is opaque from the first committed frame",
    );
  }
}

function checkPill({ initial, frames }, reduced) {
  assert.ok(initial.pill?.liveMounted, "the waiting pill arrives in the mounted live wrapper");
  assert.equal(frames.at(-1).state.pill?.opacity, 1);
  if (reduced) {
    assert.equal(initial.pill.opacity, 1);
    assert.equal(initial.pill.y, 0);
    return;
  }
  assert.ok(initial.pill.marked, "the waiting pill is animated inside the live wrapper");
  assert.ok(Math.abs(initial.pill.y + 8) <= 0.5, "the waiting pill starts 8px above its seat");
  assert.ok(
    frames.some(({ state }) => partial(state.pill?.opacity)),
    "the new pill fades in",
  );
  const seated = frames.find(({ state }) => state.pill?.y === 0 && state.pill.opacity === 1);
  assert.ok(seated && seated.time <= 200 + 2 * frameInterval(frames), "pill sits within 200ms");
}

function checkReveal({ before, frames, initial, markTail, layoutShifts, liveRetained }, reduced) {
  const tolerance = 2 * frameInterval(frames);
  const settled = frames.at(-1).state;
  assert.equal(initial.markCount, 1, "only the revealed card is marked");
  assert.deepEqual(initial.cards[brightwell].mark, { opacity: 1, edge: true, decoration: true });
  assert.ok(frames.every(({ state }) => state.cards[brightwell].mark?.opacity === 1));
  assert.equal(settled.pill, null);
  assert.ok(liveRetained, "the live wrapper remains mounted after Show");
  assert.equal(settled.cards[corvane].hairline, before.cards[corvane].hairline);
  assert.ok(settled.cards[corvane].hairline > 0, "adjacent cards retain their hairline");
  for (const source of layoutShifts.flatMap(({ sources }) =>
    sources.filter(({ related, detached, dx }) => !detached && (!related || dx !== 0)),
  )) {
    console.log("S16B-DIAG", JSON.stringify(source.diag));
  }
  assert.deepEqual(
    layoutShifts.flatMap(({ sources }) =>
      sources.filter(({ related, detached, dx }) => !detached && (!related || dx !== 0)),
    ),
    [],
    "no unrelated layout shifts during the reveal",
  );
  const removal = markTail.find(({ count }) => count === 0);
  assert.ok(removal && removal.time >= 1000 - tolerance, "the mark survives the full hold");
  if (reduced) {
    assert.ok(removal.time <= 1000 + tolerance, "the reduced mark removes at 1s");
    assert.ok(
      markTail.every(
        ({ time, count, opacity }) =>
          count === 0 || opacity === 1 || (time >= 1000 - tolerance && opacity === 0),
      ),
      "the reduced mark has no intermediate opacity",
    );
    return;
  }
  const fade = markTail.find(({ opacity }) => partial(opacity));
  assert.ok(fade && Math.abs(fade.time - 1000) <= tolerance, "fade starts after the static hold");
  assert.ok(Math.abs(removal.time - 1200) <= tolerance, "the mark finishes its 200ms fade");
  assert.ok(initial.pill?.leaving && initial.pill.inert, "the leaving pill is inert and hidden");
  assert.ok(
    frames.some(({ state }) => partial(state.pill?.opacity)),
    "the outgoing pill fades",
  );
  assert.ok(
    frames.find(({ state }) => !state.pill)?.time <= 500 + tolerance,
    "the outgoing pill leaves within the spring bound",
  );
  const incoming = firstPartial(frames, (state) => state.cards[brightwell].opacity);
  assert.ok(Number.isFinite(incoming), "the revealed card fades in");
  assert.ok(
    frames.find(({ state }) => state.cards[brightwell].opacity === 1)?.time <= 200 + tolerance,
    "the reveal fade fits in the envelope",
  );
  for (const name of [corvane, tessaly]) {
    const from = before.cards[name].y;
    const to = settled.cards[name].y;
    assert.ok(to > from && settled.cards[name].moving, "existing articles move down");
    assert.ok(
      frames.some(({ state }) => {
        const { y, projected } = state.cards[name];
        return projected && y > from && y < to;
      }),
      "the existing card passes through an intermediate position",
    );
    const moving = frames.findLastIndex(({ state }) => Math.abs(state.cards[name].y - to) > 0.1);
    assert.ok(
      frames[moving + 1]?.time <= 500 + tolerance,
      "the card settles within the spring bound",
    );
  }
}

function checkStagger({ frames }, appended) {
  const interval = frameInterval(frames);
  const starts = appended.map((name) => firstPartial(frames, (state) => state.cards[name].opacity));
  assert.ok(starts[0] < starts[1] && starts[1] < starts[2] && starts[2] === starts[3]);
  for (const [index, gap] of [0, 40, 80, 80].entries()) {
    assert.ok(Math.abs(starts[index] - starts[0] - gap) <= 2 * interval, "stagger offsets");
  }
  const finished = frames.find(({ state }) =>
    appended.every((name) => state.cards[name].opacity === 1),
  );
  assert.ok(
    finished && finished.time <= 200 + 2 * interval,
    "all stagger steps finish within 200ms",
  );
}

async function printMark(page, capture) {
  await page.goto(`${origin}/sample`);
  await page.evaluate(async () => {
    await Promise.all(Array.from(document.fonts, (face) => face.load()));
  });
  const ready = await measure(page, { stage: "ready with pill", expected: [corvane, tessaly] });
  checkFrames(ready, [corvane, tessaly], true);
  assert.equal(ready.frames[0].state.pill?.opacity, 1);
  assert.equal(ready.frames[0].state.pill?.y, 0);
  await show(page).click();
  await page.locator(markSelector).waitFor({ state: "visible" });
  await page.emulateMedia({ forcedColors: "active" });
  try {
    const forced = await page.locator(markSelector).evaluate((mark) => {
      const article = mark.closest("article");
      const markStyle = getComputedStyle(mark);
      return {
        forcedColorAdjust: markStyle.forcedColorAdjust,
        borderLeftWidth: markStyle.borderLeftWidth,
        borderLeftColor: markStyle.borderLeftColor,
        articleBackground: article ? getComputedStyle(article).backgroundColor : null,
      };
    });
    assert.equal(forced.forcedColorAdjust, "none");
    assert.equal(forced.borderLeftWidth, "2px");
    assert.ok(forced.articleBackground, "mark sits inside an article");
    assert.notEqual(forced.borderLeftColor, forced.articleBackground);
  } finally {
    await page.emulateMedia({ forcedColors: "none" });
  }
  await page.emulateMedia({ media: "print" });
  try {
    const result = await content(page).evaluate((root) => window.__motionProbe.printIssues(root));
    assert.deepEqual(result.issues, [], "print hides marks and resets motion styles");
    assert.equal(await page.locator(markSelector).count(), 1, "print was sampled mid-mark");
    assert.equal(
      await page.locator(markSelector).evaluate((mark) => getComputedStyle(mark).display),
      "none",
    );
    await page.screenshot({ path: capture });
    return { ...result, readyFrames: ready.sample.frames };
  } finally {
    await page.emulateMedia({ media: "screen" });
  }
}

async function offlineProof(page, reduced) {
  await page.goto(`${origin}/sample`);
  await page.evaluate(async () => {
    await Promise.all(Array.from(document.fonts, (face) => face.load()));
  });
  const original = [corvane, tessaly];
  const shown = [brightwell, ...original];
  const ready = await measure(page, { stage: "ready", expected: original });
  checkFrames(ready, original, true);
  assert.ok(ready.frames.every(({ state }) => state.markCount === 0));
  const pill = await measure(page, { stage: "pill", expected: original });
  checkFrames(pill, original, reduced);
  checkPill(pill, reduced);

  const reveal = await measure(page, {
    stage: "show",
    expected: shown,
    target: await show(page).elementHandle(),
  });
  checkFrames(reveal, shown, reduced);
  checkReveal(reveal, reduced);
  assert.equal(
    await title(page, brightwell).evaluate((node) => document.activeElement === node),
    true,
  );
  const older = await measure(page, {
    stage: "older",
    expected: [...shown, lenmark],
    target: await content(page).getByRole("button", { name: "Show older" }).elementHandle(),
  });
  checkFrames(older, [...shown, lenmark], reduced);
  assert.ok(older.frames.every(({ state }) => state.markCount === 0));
  if (!reduced)
    assert.ok(Number.isFinite(firstPartial(older.frames, (state) => state.cards[lenmark].opacity)));
  assert.equal(
    await title(page, lenmark).evaluate((node) => document.activeElement === node),
    true,
  );

  const kindChoice = content(page).getByRole("combobox", { name: "Kind of story" });
  const search = content(page).getByRole("textbox", { name: "Search stories" });
  const controls = [
    ["filter", [tessaly], kindChoice, "regulator"],
    ["clear filter", [...shown, lenmark], kindChoice, "all"],
    ["search", [corvane], search, "Corvane"],
    ["clear search", [...shown, lenmark], search, ""],
    [
      "order",
      [brightwell, tessaly, corvane, lenmark],
      content(page).getByRole("radio", { name: "Latest" }),
    ],
  ];
  const relists = [];
  for (const [stage, expected, locator, value] of controls) {
    const kindChange = stage === "filter" || stage === "clear filter";
    const result = await measure(page, {
      stage,
      expected,
      target: await locator.elementHandle(),
      value,
    });
    checkFrames(result, expected, !kindChange || reduced);
    assert.ok(
      result.frames.every(({ state }) => state.markCount === 0),
      `${stage} adds no mark`,
    );
    if (kindChange) {
      assert.equal(result.panelAnimations, 0, `${stage} has no active-panel animations`);
      assert.equal(
        result.panelStyleMutations,
        0,
        `${stage} has no post-frame-0 active-panel style mutations`,
      );
      assert.equal(
        result.sample.afterFirst.membership.length,
        0,
        `${stage} has no post-frame-0 membership changes`,
      );
      assert.equal(
        result.sample.afterFirst.unmarked.length,
        0,
        `${stage} has no post-frame-0 unmarked mutations`,
      );
      for (const frame of result.frames) {
        for (const [name, card] of Object.entries(frame.state.cards)) {
          assert.equal(card.opacity, 1, `${stage} keeps ${name} opaque`);
          assert.equal(card.projected, false, `${stage} does not project ${name}`);
          assert.equal(
            card.y,
            result.frames[0].state.cards[name].y,
            `${stage} keeps ${name} at a constant y`,
          );
        }
      }
    }
    relists.push({ stage, frames: result.sample.frames, state: reducedState(result.sample) });
  }
  return {
    ready: ready.sample.frames,
    probeFrames: {
      pill: pill.sample.frames,
      reveal: reveal.sample.frames,
      older: older.sample.frames,
    },
    pill: pill.frames,
    reveal: reveal.frames,
    marks: reveal.markTail,
    older: older.frames,
    relists,
    layoutShifts: {
      pill: pill.layoutShifts,
      reveal: reveal.layoutShifts,
      older: older.layoutShifts,
    },
    diagnostics: await page.evaluate(() => window.__motionProbe.diagnostics),
  };
}

async function loadMoreProof(page, reduced) {
  await page.goto(`${origin}/live#/signal/main/feed/latest`);
  await title(page, corvane).waitFor();
  await content(page).getByRole("combobox", { name: "Time window" }).selectOption("1Y");
  const button = content(page).getByRole("button", { name: "Load more", exact: true });
  await button.waitFor();
  await content(page).locator('[data-motion="leaving"]').waitFor({ state: "detached" });
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
  const appended = [
    "Tessaly Telecom agrees the sale of its towers",
    brightwell,
    halvorsen,
    "Lenmark Shipping refinances its fleet loan",
  ];
  const expected = [corvane, ...appended];
  const result = await measure(page, {
    stage: "more",
    expected,
    target: await button.elementHandle(),
  });
  checkFrames(result, expected, reduced);
  assert.ok(result.frames.every(({ state }) => state.markCount === 0));
  if (!reduced) checkStagger(result, appended);
  return {
    frames: result.frames,
    probeFrames: result.sample.frames,
    layoutShifts: result.layoutShifts,
    diagnostics: await page.evaluate(() => window.__motionProbe.diagnostics),
  };
}

export async function checkMotionS16b(launch, artifacts, label = "chromium") {
  const fixture = await fixtureBuild();
  const browser = await launch();
  try {
    await mkdir(artifacts, { recursive: true });
    for (const [theme, width] of matrix) {
      for (const reduced of [false, true]) {
        const tag = `${label}-s16b-${theme}-${width}-${reduced ? "reduce" : "default"}`;
        const context = await browser.newContext({
          viewport: { width, height: 900 },
          reducedMotion: reduced ? "reduce" : "no-preference",
          serviceWorkers: "block",
        });
        try {
          await serve(context, fixture);
          await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
          await context.addInitScript(
            (theme) => localStorage.setItem("credit-os:theme", theme),
            theme,
          );
          const page = await context.newPage();
          page.setDefaultTimeout(10_000);
          const pageErrors = [];
          page.on("pageerror", (error) => pageErrors.push(error.message));
          const offline = await offlineProof(page, reduced);
          const live = await loadMoreProof(page, reduced);
          const print = reduced
            ? null
            : await printMark(page, path.join(artifacts, `${tag}-print.png`));
          const diagnostics = await page.evaluate(() => window.__motionProbe.diagnostics);
          for (const result of [offline.diagnostics, live.diagnostics, diagnostics]) {
            assert.deepEqual(result, { csp: [], styleElementsAdded: 0 });
          }
          assert.deepEqual(pageErrors, []);
          const report = { theme, width, reduced, offline, live, print, diagnostics };
          await writeFile(
            path.join(artifacts, `${tag}.json`),
            JSON.stringify(report, null, 2) + "\n",
          );
        } finally {
          await context.close();
        }
      }
    }
  } finally {
    await browser.close();
  }
}
