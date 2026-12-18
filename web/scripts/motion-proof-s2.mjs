import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import { reducedState } from "./motion-probe.mjs";

const { PNG } = createRequire(import.meta.resolve("playwright"))("playwright-core/lib/utilsBundle");
const BOX_PROPERTIES = new Set(["width", "height", "rect"]);
const SECTION = "Runs of this issuer";
const MARKER = "[data-motion]";
const MATRIX = [
  ["light", 1440],
  ["dim", 1440],
  ["dark", 1440],
  ["light", 1024],
];
const CASES = [
  { name: "single", order: [1], current: 1, inline: [], overflow: [] },
  { name: "three", order: [1, 2, 3], current: 1, inline: [1, 2, 3], overflow: [], prior: 2 },
  { name: "six", order: [1, 2, 3, 4, 5, 6], current: 6, inline: [1, 2, 3, 6], overflow: [4, 5] },
];
const SAME_DATE = {
  name: "same-date",
  order: [1, 2, 3, 4, 5, 6],
  current: 1,
  prior: 3,
  asOf: "2026-11-26",
  starts: {
    1: { attempt: 2, started: "2026-11-26T13:15:00Z" },
    2: { attempt: 1, started: "2026-11-26T12:06:41.374957Z" },
    3: { attempt: 1, started: "2026-11-26T11:38:46.314826+00:00" },
  },
};
const SAME_DATE_FOLDERS = ["current", "mid", "twin", "older-zulu", "older-alpha", "older-aardvark"];
const SAME_DATE_LABELS = [
  /attempt 2.*2026-11-26 13:15:00 UTC/u,
  /attempt 1.*2026-11-26 12:06:41\.374957 UTC/u,
  /attempt 1.*2026-11-26 11:38:46\.314826 UTC/u,
  /Entry 4 · First model-call time unavailable/u,
  /Entry 5 · First model-call time unavailable/u,
  /Entry 6 · First model-call time unavailable/u,
];
const sameDateFolder = (number) => `s2-proof-same-date-${SAME_DATE_FOLDERS[number - 1]}`;
const folderFor = (scene, number) =>
  scene === SAME_DATE.name ? sameDateFolder(number) : `s2-proof-${scene}-${number}`;
const overview = (folder) => `/report/${encodeURIComponent(folder)}#overview`;

function fixtureSnapshot({ name, order, current, prior, asOf, starts }) {
  const issuer = `S2 synthetic fixture: ${name}`;
  const pathway = "credit_snapshot";
  const date = (number) => asOf ?? `${2027 - number}-03-31`;
  const changes =
    prior === undefined
      ? { first_run: true }
      : {
          pack: {
            schema: "cpos-changes/4",
            prior: { run: folderFor(name, prior), as_of: date(prior), pathway },
            current: { as_of: date(current), pathway },
          },
        };
  const runs = [...order].reverse().map((number) => ({
    folder: folderFor(name, number),
    issuer,
    issuerKey: `s2-proof-${name}`,
    title: "Full credit assessment",
    asOf: date(number),
    period: "FY2020",
    pathway,
    history: {
      modules: [],
      earlierFormat: false,
      earlierMethods: false,
      ...(starts?.[number] && { firstModelCall: starts[number] }),
    },
    modules: {},
    evidence: {
      sources: [],
      unused: [],
      unrecorded: [],
      noSourcesModules: [],
      handoffs: [],
      downloads: [],
      zip: null,
      record: { hashes: [], instructions: [], calls: [], cap: null },
    },
    ...(number === current && { changes }),
  }));
  return {
    catalogue: { real: [] },
    workspace: {
      runs: Object.fromEntries(runs.map((run) => [`key-${run.folder}`, run])),
      outputs: {},
      handoffs: {},
      models: [],
    },
    chips: {},
  };
}

async function installSnapshots(page, endpoint) {
  const snapshots = new Map();
  for (const scene of [...CASES, SAME_DATE]) {
    const snapshot = fixtureSnapshot(scene);
    for (const number of scene.order) {
      const folder = folderFor(scene.name, number);
      snapshots.set(folder, { ...snapshot, reportFolder: folder });
    }
  }
  // Only fixture snapshot data is supplied here. The service still serves the real report HTML,
  // JS, fonts and CSS, and links trigger real navigations into the connected report route.
  await page.route(
    (url) =>
      url.origin === new URL(endpoint).origin &&
      url.pathname === "/connected/snapshot" &&
      snapshots.has(url.searchParams.get("run")),
    (route) => {
      const id = new URL(route.request().url()).searchParams.get("run");
      return route.fulfill({ json: snapshots.get(id) });
    },
  );
}

async function prepare(page, theme, width, reduced) {
  await page.setViewportSize({ width, height: 1080 });
  await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
  await page.addInitScript(
    ({ theme, label }) => {
      localStorage.setItem("credit-os:theme", theme);
      const observer = new MutationObserver(() => {
        const nav = document.querySelector(`nav[aria-label="${label}"]`);
        if (!nav) return;
        observer.disconnect();
        const fontStatusAtMount = document.fonts.status;
        // Installed before navigation. Sampling starts on the first painted toggle, even on
        // the target document of a native link navigation.
        window.__s2FirstPaint = (async () => {
          let maxDetachPx = 0;
          let tracking = true;
          let frameId = 0;
          const measureAlignment = () => {
            const link = nav.querySelector('a[aria-current="page"]');
            const mark = link?.querySelector("[data-motion]");
            if (link && mark) {
              const a = link.getBoundingClientRect();
              const m = mark.getBoundingClientRect();
              maxDetachPx = Math.max(
                maxDetachPx,
                Math.abs(m.left - a.left),
                Math.abs(m.top - a.top),
                Math.abs(m.right - a.right),
                Math.abs(m.bottom - a.bottom),
              );
            }
            if (tracking) frameId = requestAnimationFrame(measureAlignment);
          };
          frameId = requestAnimationFrame(measureAlignment);
          try {
            const sample = await window.__motionProbe.sample(nav, undefined, { markedOnly: true });
            return { sample, fontStatusAtMount, maxDetachPx };
          } finally {
            tracking = false;
            cancelAnimationFrame(frameId);
          }
        })();
      });
      observer.observe(document, { subtree: true, childList: true });
    },
    { theme, label: SECTION },
  );
}

export function firstPaintToggleState(
  sample,
  { fontStatusAtMount, maxDetachPx = 0, settled } = {},
) {
  if (
    !Number.isFinite(maxDetachPx) ||
    maxDetachPx > 1 ||
    (settled && reducedState(settled) !== "still")
  ) {
    return "moved";
  }
  const raw = reducedState(sample);
  if (raw === "still") return "still";
  if (fontStatusAtMount !== "loading") return raw;
  const nonBoxChanged = Object.fromEntries(
    Object.entries(sample.afterFirst.changed)
      .map(([name, properties]) => [
        name,
        properties.filter((property) => !BOX_PROPERTIES.has(property)),
      ])
      .filter(([, properties]) => properties.length > 0),
  );
  return reducedState({
    ...sample,
    afterFirst: { ...sample.afterFirst, changed: nonBoxChanged },
  });
}

function checkPolicy({ csp, styleElementsAdded }) {
  assert.deepEqual(csp, [], "run toggle must respect the linked stylesheet CSP");
  assert.equal(styleElementsAdded, 0, "run toggle must not insert a style element");
}

async function checkAtRest(page) {
  const result = await page.evaluate(async () => {
    const probe = window.__motionProbe;
    const { atRest, settled, frames } = await probe.sample(document.body, undefined, {
      markedOnly: true,
    });
    return { ...probe.diagnostics, atRest, settled, frames };
  });
  checkPolicy(result);
  assert.ok(result.settled, "report motion must settle");
  assert.deepEqual(result.atRest, [], "every rendered motion element must return to rest");
  return result;
}

async function openReport(page, endpoint, folder, theme) {
  const response = await page.goto(new URL(overview(folder), endpoint).href);
  assert.equal(response?.status(), 200);
  await page.getByRole("button", { name: /^Switch run:/u }).waitFor();
  await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
  assert.equal(await page.locator("html").getAttribute("data-theme"), theme);
  const styles = await page.evaluate(() => ({
    policy: document.querySelector('meta[http-equiv="Content-Security-Policy"]')?.content,
    compiled: Array.from(document.styleSheets).some(
      (sheet) => sheet.href && new URL(sheet.href).pathname.startsWith("/connected-assets/"),
    ),
  }));
  assert.match(styles.policy ?? "", /(?:^|;)\s*style-src 'self'\s*(?:;|$)/u);
  assert.equal(styles.compiled, true, "connected stylesheet must be loaded");
}

async function checkToggle(header, folder, expected, reduced) {
  const nav = header.getByRole("navigation", { name: SECTION, exact: true });
  if (expected.length === 0) {
    assert.equal(await nav.count(), 0, "a single run does not get a toggle");
    return null;
  }

  await nav.waitFor();
  const current = nav.locator('a[aria-current="page"]');
  const other = nav.locator('a:not([aria-current="page"])').first();
  const links = await nav
    .getByRole("link")
    .evaluateAll((items) =>
      items.map((item) => ({ href: item.getAttribute("href"), tabIndex: item.tabIndex })),
    );
  assert.deepEqual(
    links,
    expected.map((href) => ({ href, tabIndex: 0 })),
  );
  assert.equal(await current.getAttribute("href"), overview(folder));
  assert.equal(await current.locator(MARKER).getAttribute("aria-hidden"), "true");
  assert.equal(await nav.locator(MARKER).count(), 1);

  const first = await nav.evaluate(async (root) => {
    const paint = await window.__s2FirstPaint;
    if (!paint?.sample) throw new Error("First committed run toggle was not sampled");
    await document.fonts.ready;
    const settled = await window.__motionProbe.sample(root, undefined, { markedOnly: true });
    const on = paint.sample.first.find(({ rendered }) => rendered)?.values;
    const seated =
      on?.opacity === "1" &&
      (on.transform === "none" || new DOMMatrixReadOnly(on.transform).isIdentity);
    return {
      sample: paint.sample,
      fontStatusAtMount: paint.fontStatusAtMount,
      maxDetachPx: paint.maxDetachPx,
      settled,
      seated,
    };
  });
  assert.ok(first.seated, "the current marker must start at rest on the first painted frame");
  assert.equal(first.sample.first.filter(({ rendered }) => rendered).length, 1);
  const state = firstPaintToggleState(first.sample, {
    fontStatusAtMount: first.fontStatusAtMount,
    maxDetachPx: first.maxDetachPx,
    settled: first.settled,
  });
  assert.equal(state, "still", `${reduced ? "Reduced" : "Default"} run toggle moved after paint`);
  return { nav, current, other, frames: first.sample.frames, state };
}

function luminance(image, x, y) {
  assert.ok(x >= 0 && y >= 0 && x < image.width && y < image.height, "stroke is in the PNG");
  const offset = (y * image.width + x) * 4;
  const rgb = [...image.data.subarray(offset, offset + 3)].map((byte) => {
    const channel = byte / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
}

function strokeContrast(image, selected, inactive) {
  // Sample the middle half of the painted bottom stroke, clear of rounded corners and labels.
  const samples = Math.floor(Math.min(selected.width, inactive.width) / 2);
  assert.ok(samples > 0 && samples <= 500);
  const row = (box) => Math.ceil(box.y + box.height - 0.001) - 1;
  const x = (box, fraction) => Math.floor(box.x + box.width * fraction);
  let minimum = Infinity;
  for (let index = 0; index < samples; index += 1) {
    const fraction = 0.25 + (index + 0.5) / (samples * 2);
    const on = luminance(image, x(selected, fraction), row(selected));
    const off = luminance(image, x(inactive, fraction), row(inactive));
    minimum = Math.min(minimum, (Math.max(on, off) + 0.05) / (Math.min(on, off) + 0.05));
  }
  return minimum;
}

async function captureMedia(page, toggle, artifacts, name) {
  const contrasts = {};
  for (const media of ["print", "forced-colours"]) {
    await page.emulateMedia(media === "print" ? { media: "print" } : { forcedColors: "active" });
    try {
      const mark = toggle.current.locator(MARKER);
      await mark.waitFor({ state: "visible" });
      await toggle.nav.scrollIntoViewIfNeeded();
      await page.evaluate(() => document.fonts.ready);
      const state = await toggle.nav.evaluate(async (nav) => {
        const probe = window.__motionProbe;
        const { atRest, settled } = await probe.sample(nav);
        return { atRest, settled, ...probe.printIssues(nav) };
      });
      assert.ok(state.settled);
      assert.deepEqual(state.atRest, []);
      if (media === "print") {
        assert.equal(state.printChecked, 1);
        assert.deepEqual(state.issues, []);
        assert.equal(
          await mark.evaluate((node) => getComputedStyle(node).printColorAdjust),
          "exact",
        );
      }
      const [selected, inactive] = await Promise.all([
        mark.boundingBox(),
        toggle.other.boundingBox(),
      ]);
      assert.ok(selected && inactive, "the painted marker and the inactive link must be on screen");
      const file = path.join(artifacts, `${name}-${media}.png`);
      const image = PNG.sync.read(await page.screenshot({ path: file, scale: "css" }));
      const contrast = strokeContrast(image, selected, inactive);
      assert.ok(
        contrast >= 3,
        `${name} ${media}: selection contrast ${contrast.toFixed(2)}:1 < 3:1`,
      );
      contrasts[media] = { file, contrast };
    } finally {
      await page.emulateMedia({ media: "screen", forcedColors: "none" });
    }
  }
  return contrasts;
}

async function checkMenuAndHistory(page, header, folder, order, overflow, prior) {
  const trigger = header.getByRole("button", { name: /^Switch run:/u });
  await trigger.press("ArrowDown");
  const menu = page.getByRole("menu", { name: /^Switch run(?::|$)/u });
  await menu.waitFor();
  // React Aria makes the header inert while the menu owns focus.
  const openTrigger = header.getByRole("button", { name: /^Switch run:/u, includeHidden: true });
  assert.equal(await openTrigger.getAttribute("aria-expanded"), "true");
  const published = menu.getByRole("group", { name: "Published runs", exact: true });
  assert.equal(await published.count(), Number(overflow.length > 0));
  const directLinks = await menu
    .getByRole("menuitem")
    .evaluateAll((items) => items.map((item) => item.getAttribute("href")));
  const actions = menu.getByRole("group", { name: "Run actions", exact: true });
  const history = actions.getByRole("menuitem", { name: "All runs of this issuer", exact: true });
  assert.equal(await history.getAttribute("href"), "#history");
  const compare = actions.getByRole("menuitem", { name: "Compare with…", exact: true });
  assert.equal(await compare.count(), Number(Boolean(prior)));
  // A submenu trigger may omit href entirely, or provide a placeholder. Count it separately.
  assert.deepEqual(
    directLinks.filter((href) => href?.startsWith("/report/")),
    overflow,
  );
  assert.equal(directLinks.length, overflow.length + 1 + Number(Boolean(prior)));
  if (overflow.length) {
    assert.deepEqual(
      await published
        .getByRole("menuitem")
        .evaluateAll((items) => items.map((item) => item.getAttribute("href"))),
      overflow,
    );
  }
  if (prior) {
    await compare.press("ArrowRight");
    const submenu = page.getByRole("menu", { name: /Compare with/u });
    await submenu.waitFor();
    const comparison = submenu.getByRole("menuitem", { name: prior === true ? undefined : prior });
    assert.equal(await comparison.count(), 1);
    assert.equal(await comparison.getAttribute("href"), "#changes");
    await comparison.press("ArrowLeft");
    await history.waitFor();
  }
  await history.click();
  await page.waitForURL((url) => url.hash === "#history");
  const timeline = page.getByRole("list", { name: "Runs, newest first", exact: true });
  await timeline.waitFor();
  assert.deepEqual(
    await timeline
      .getByRole("link", { name: /^Open overview(?:,|$)/u })
      .evaluateAll((items) => items.map((item) => item.getAttribute("href"))),
    order,
    "History retains the full issuer timeline in order",
  );
  const thisRun = timeline.getByRole("listitem").filter({ hasText: "This run" });
  assert.equal(
    await thisRun.getByRole("link", { name: "Open overview" }).getAttribute("href"),
    overview(folder),
  );
}

async function checkScene(page, config, scene) {
  const { endpoint, theme, reduced, artifacts, name } = config;
  const { folder, order, inline, overflow, prior, landing } = scene;
  await openReport(page, endpoint, folder, theme);
  const header = page.locator(".cs-report-header");
  const toggle = await checkToggle(header, folder, inline, reduced);
  const contrast = toggle && (await captureMedia(page, toggle, artifacts, name));
  const initial = await checkAtRest(page);

  if (toggle) {
    const links = toggle.nav.getByRole("link");
    await links.first().focus();
    for (let index = 1; index < inline.length; index += 1) {
      await page.keyboard.press("Tab");
      assert.ok(await links.nth(index).evaluate((node) => node === document.activeElement));
    }
    await page.evaluate(() => document.activeElement?.blur());
  }
  await checkMenuAndHistory(page, header, folder, order, overflow, prior);
  const history = await checkAtRest(page);
  let switched = null;
  if (landing) {
    // Start on Overview so the link is exercised from the report header's normal entry point.
    await header
      .getByRole("navigation", { name: "Report sections", exact: true })
      .getByRole("link", { name: "Overview", exact: true })
      .click();
    await page.waitForURL(new URL(overview(folder), endpoint).href);
    await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
    const target = overview(landing.folder);
    const link = header
      .getByRole("navigation", { name: SECTION, exact: true })
      .locator(`a[href="${target}"]`);
    await Promise.all([page.waitForURL(new URL(target, endpoint).href), link.click()]);
    const landed = await checkToggle(header, landing.folder, landing.inline, reduced);
    assert.ok(landed, "the target report must carry its own current-run marker");
    switched = {
      target,
      frames: landed.frames,
      state: landed.state,
      rest: await checkAtRest(page),
    };
  }
  return {
    cases: order.length,
    firstPaint: toggle && { frames: toggle.frames, state: toggle.state },
    contrast,
    initial,
    history,
    switched,
  };
}

async function liveScene(context, endpoint, folder) {
  const url = new URL("/connected/snapshot", endpoint);
  url.searchParams.set("run", folder);
  const response = await context.request.get(url.href, { maxRedirects: 0 });
  assert.equal(response.status(), 200);
  const { workspace } = await response.json();
  const records = Object.values(workspace.runs);
  const current = records.find((record) => record.folder === folder);
  assert.ok(current, "the live Northbridge report must exist");
  const issuerRuns = records.filter(
    (record) => record === current || (current.issuerKey && record.issuerKey === current.issuerKey),
  );
  // The live proof creates one synthetic Northbridge publication. If more are available,
  // read their order from the unchanged History timeline and cross-check against the API.
  let order = [overview(folder)];
  if (issuerRuns.length > 1) {
    const page = await context.newPage();
    try {
      const response = await page.goto(
        new URL(`/report/${encodeURIComponent(folder)}#history`, endpoint).href,
      );
      assert.equal(response?.status(), 200);
      const timeline = page.getByRole("list", { name: "Runs, newest first", exact: true });
      await timeline.waitFor();
      order = await timeline
        .getByRole("link", { name: /^Open overview(?:,|$)/u })
        .evaluateAll((items) => items.map((item) => item.getAttribute("href")));
      assert.deepEqual([...order].sort(), issuerRuns.map((item) => overview(item.folder)).sort());
    } finally {
      await page.close();
    }
  }
  const inlineFor = (currentFolder) =>
    order.indexOf(overview(currentFolder)) < 4
      ? order.slice(0, 4)
      : [...order.slice(0, 3), overview(currentFolder)];
  const inline = order.length > 1 ? inlineFor(folder) : [];
  const next = issuerRuns.find(
    (item) => item.folder !== folder && inline.includes(overview(item.folder)),
  );
  return {
    folder,
    order,
    inline,
    overflow: order.length > 1 ? order.filter((href) => !inline.includes(href)) : [],
    prior: current.changes?.problem ? undefined : Boolean(current.changes?.pack?.prior?.run),
    landing: next && { folder: next.folder, inline: inlineFor(next.folder) },
  };
}

function fixtureScene({ name, order, current, inline, overflow, prior }) {
  const href = (number) => overview(folderFor(name, number));
  const next = inline.find((number) => number !== current);
  return {
    folder: folderFor(name, current),
    order: order.map(href),
    inline: inline.map(href),
    overflow: overflow.map(href),
    prior: prior && `Full credit assessment, 31 Mar ${2027 - prior}, Finished`,
    landing: next && { folder: folderFor(name, next), inline: order.slice(0, 4).map(href) },
  };
}

async function sameDateLabels(items, expected, { history = false, compare = false } = {}) {
  const labels = await items.evaluateAll(
    (nodes, history) =>
      nodes.map((node) => ({
        href: node.getAttribute("href"),
        name: node.getAttribute("aria-label") ?? "",
        text: (history ? node.closest("li") : node)?.innerText.replace(/\s+/gu, " ") ?? "",
        clipped: node.scrollWidth > node.clientWidth + 1,
      })),
    history,
  );
  assert.deepEqual(
    labels.map(({ href }) => href),
    expected.map((number) => (compare ? "#changes" : overview(sameDateFolder(number)))),
  );
  for (const [index, number] of expected.entries()) {
    const { name, text, clipped } = labels[index];
    assert.equal(clipped, false);
    assert.match(name, /Full credit assessment, 26 Nov 2026/u);
    assert.match(name, SAME_DATE_LABELS[number - 1]);
    assert.match(text, SAME_DATE_LABELS[number - 1]);
    for (const value of [name, text]) {
      assert.doesNotMatch(value, /s2-proof|older-(?:zulu|alpha|aardvark)/u);
      if (number > 3) assert.doesNotMatch(value, /\b\d{1,2}:\d{2}\b/u);
    }
  }
  assert.equal(new Set(labels.map(({ name }) => name)).size, expected.length);
  return labels;
}

async function checkSameDateScene(page, { endpoint, theme, artifacts, name }) {
  const take = async (state) => {
    assert.equal(
      await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth),
      false,
      `same-date ${state} must fit the viewport`,
    );
    const file = path.join(artifacts, `${name}-same-date-${state}.png`);
    await page.screenshot({ path: file });
    return file;
  };

  await openReport(page, endpoint, sameDateFolder(1), theme);
  await page.evaluate(() => document.fonts.ready);
  const nav = page.getByRole("navigation", { name: SECTION, exact: true });
  await nav.waitFor();
  const inline = await sameDateLabels(nav.getByRole("link"), [1, 2, 3, 4]);
  assert.equal(
    await nav.locator('[aria-current="page"]').getAttribute("href"),
    overview(sameDateFolder(1)),
  );
  const overviewImage = await take("overview");

  await page.getByRole("button", { name: /^Switch run:/u }).press("ArrowDown");
  const menu = page.getByRole("menu", { name: /^Switch run(?::|$)/u });
  await menu.waitFor();
  const overflow = await sameDateLabels(
    menu.getByRole("group", { name: "Published runs" }).getByRole("menuitem"),
    [5, 6],
  );
  assert.ok(overflow.every(({ name }) => name.includes("Finished")));
  const menuImage = await take("menu");

  await menu.getByRole("menuitem", { name: "Compare with…" }).press("ArrowRight");
  const comparison = page.getByRole("menu", { name: /Compare with/u }).getByRole("menuitem");
  await comparison.waitFor();
  const prior = await sameDateLabels(comparison, [3], { compare: true });
  const compareImage = await take("comparison");
  await comparison.press("ArrowLeft");
  await menu.getByRole("menuitem", { name: "All runs of this issuer" }).press("Enter");
  await page.waitForURL((url) => url.hash === "#history");
  const timeline = page.getByRole("list", { name: "Runs, newest first" });
  await timeline.waitFor();
  const links = timeline.getByRole("link", { name: /^Open overview,/u });
  const history = await sameDateLabels(links, [1, 2, 3, 4, 5, 6], { history: true });
  const historyImage = await take("history");

  const alpha = links.nth(4);
  await Promise.all([
    page.waitForURL(new URL(overview(sameDateFolder(5)), endpoint).href),
    alpha.press("Enter"),
  ]);
  await nav.waitFor();
  const switched = await sameDateLabels(nav.getByRole("link"), [1, 2, 3, 5]);
  assert.equal(
    await nav.locator('[aria-current="page"]').getAttribute("href"),
    overview(sameDateFolder(5)),
  );
  const switchedImage = await take("switched");
  return {
    inline,
    overflow,
    prior,
    history,
    switched,
    screenshots: [overviewImage, menuImage, compareImage, historyImage, switchedImage],
  };
}

/** The connected proof supplies the published Northbridge run and installs the shared probe. */
export async function checkMotionS2(context, { endpoint, run, artifacts, channel }) {
  const live = await liveScene(context, endpoint, run);
  const results = {};
  for (const [theme, width] of MATRIX) {
    for (const reduced of [false, true]) {
      const name = `${channel}-s2-${theme}-${width}-${reduced ? "reduce" : "default"}`;
      const page = await context.newPage();
      try {
        await prepare(page, theme, width, reduced);
        const config = { endpoint, theme, reduced, artifacts, name: `${name}-northbridge` };
        results[name] = { northbridge: await checkScene(page, config, live), fixtures: {} };
        await installSnapshots(page, endpoint);
        for (const scene of CASES) {
          results[name].fixtures[scene.name] = await checkScene(
            page,
            { ...config, name: `${name}-${scene.name}` },
            fixtureScene(scene),
          );
        }
        if (!reduced) results[name].fixtures.sameDate = await checkSameDateScene(page, config);
      } finally {
        await page.close();
      }
    }
  }
  return results;
}
