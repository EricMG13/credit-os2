import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import { reducedState } from "./motion-probe.mjs";

const { PNG } = createRequire(import.meta.resolve("playwright"))("playwright-core/lib/utilsBundle");
const navSelector = 'nav[aria-label="Coverage lenses"]';
const marker = '[aria-current="page"] [data-motion]';
const springMs = 500; // D819 and D886, plus two measured frame intervals below.
const envelopeMs = 200;
const period = "Q4 2025 · FY";
const sector = "Sector · Telecoms";
const button = (root, name) => root.getByRole("button", { name, exact: true });
const chip = (name) => `[aria-label="Remove ${name}"]`;
const near = (a, b) => a && b && Math.hypot(a.x - b.x, a.y - b.y) <= 0.75;
const fading = (point) => point && point.opacity > 0 && point.opacity < 1;

// The standard offline proof run has one issuer. Feed the real Coverage UI a three-issuer
// snapshot so the comparison can add a third chip and remove the middle one.
async function coverageInputs(page, endpoint) {
  const rows = ["Alpha", "Beta", "Gamma"].map((name) => ({
    key: name.toLowerCase(),
    name: `${name} Telecom`,
    runState: "Delivered",
    runAsOf: "2025-12-31",
    runSector: "Telecoms",
  }));
  const excluded = { unverified: 0, preview: 0, missing: 0 };
  const query = {
    rows,
    totalCount: rows.length,
    excludedCounts: excluded,
    cohortExcluded: excluded,
    cohortStats: null,
    cohortTraceId: null,
    cohortQualifyingCount: 0,
    portfolioSummary: null,
    signalState: "disconnected",
  };
  const meta = {
    totalCount: rows.length,
    rvLoaded: false,
    taxonomy: { l1: [], l2: [], l3: [], subGroup: [], deskGroup: [] },
    runSectors: ["Telecoms"],
    runStates: ["Delivered"],
    pathways: [],
    currencies: [],
    instrumentCurrencies: [],
    ratingBuckets: [],
    portfolios: [],
    recReferences: [],
    watchlists: [],
    periods: ["FY:2025-Q4"],
    signalState: "disconnected",
  };
  const origin = new URL(endpoint).origin;
  const reply = {
    meta: () => meta,
    query: ({ scope, periodKey, mode }) => {
      assert.ok(!scope || ["all", "sector"].includes(scope.kind));
      if (scope?.kind === "sector") assert.deepEqual(scope.values, ["Telecoms"]);
      assert.ok(!periodKey || periodKey === "FY:2025-Q4");
      return mode === "instruments" ? { ...query, rows: [], totalCount: 0 } : query;
    },
    series: () => ({ periods: [], anchorPeriod: null, series: [] }),
    compare: ({ ids, benchmarkId }) => ({
      columns: ids.map((key) => {
        const row = rows.find((item) => item.key === key);
        assert.ok(row, `Unknown comparison fixture issuer ${key}`);
        return { ...row, isBenchmark: key === benchmarkId, deltaVsBenchmark: {} };
      }),
    }),
  };
  await page.route(
    (url) =>
      url.origin === origin &&
      /\/connected\/coverage\/(meta|query|series|compare)$/u.test(url.pathname),
    async (route) => {
      const request = route.request();
      const operation = new URL(request.url()).pathname.split("/").at(-1);
      const isMeta = operation === "meta";
      assert.equal(request.method(), isMeta ? "GET" : "POST");
      await route.fulfill({
        json: {
          schemaVersion: 2,
          snapshotRevision: "s6-motion",
          generatedAt: "2025-12-31",
          warnings: [],
          data: reply[operation](isMeta ? undefined : request.postDataJSON()),
        },
      });
    },
  );
}

// Arm the shared sampler before a real Playwright action, and timestamp the same commit and
// endpoint for the target and its neighbour. The probe samples script and CSS, including FLIP.
async function measure(
  root,
  action,
  { target, neighbour, commit, also = null, exit = false, shifts = false },
) {
  await root.evaluate(
    (element, { target, neighbour, commit, also, exit, shifts }) => {
      const find = (selector) => element.querySelector(selector);
      const active = (node) => node && !node.closest('[inert], [aria-hidden="true"], :disabled');
      const match = () => {
        const node = find(commit.selector);
        return commit.attribute
          ? node?.getAttribute(commit.attribute) === commit.value
          : Boolean(active(node)) === !exit;
      };
      if (match()) throw new Error(`S6 action already committed: ${commit.selector}`);
      const original = find(target);
      const sibling = neighbour ? find(neighbour) : null;
      const extras = also ? Array.from(element.querySelectorAll(also)) : [];
      const subject = () => find(target) ?? (exit ? original : null);
      const motionHost = (node) =>
        node?.closest("[data-motion]") ?? node?.querySelector("[data-motion]") ?? node;
      function read(node) {
        if (!node?.isConnected) return null;
        const host = motionHost(node);
        const style = getComputedStyle(host);
        const rect = host.getBoundingClientRect();
        const origin = element.getBoundingClientRect();
        return {
          x: rect.x + rect.width / 2 - origin.x,
          y: rect.y + rect.height / 2 - origin.y,
          opacity: Number(style.opacity),
          height: rect.height,
          transform:
            style.transform !== "none" && !new DOMMatrixReadOnly(style.transform).isIdentity,
          marked: host.hasAttribute("data-motion"),
          leaving: host.getAttribute("data-motion") === "leaving",
          inert: Boolean(node.closest("[inert]")),
          ariaHidden: Boolean(node.closest('[aria-hidden="true"]')),
          cssMotion: [style, getComputedStyle(node)].some((css) => {
            const durations = css.transitionDuration.split(",").map(Number.parseFloat);
            return css.transitionProperty
              .split(",")
              .some(
                (prop, i) =>
                  /^(all|transform|translate|scale|rotate|opacity)$/u.test(prop.trim()) &&
                  durations[i % durations.length] > 0,
              );
          }),
        };
      }
      const frame = (time) => ({ time, target: read(subject()), neighbour: read(sibling) });
      const before = frame(performance.now());
      const trace = [];
      const layoutShifts = [];
      function recordShifts(entries) {
        for (const entry of entries) {
          for (const { node, previousRect, currentRect } of entry.sources) {
            layoutShifts.push({
              node: node?.nodeName ?? null,
              recent: entry.hadRecentInput,
              local: Boolean(node && element.contains(node)),
              chip: Boolean(
                node &&
                [original, subject(), sibling, ...extras].some((point) =>
                  motionHost(point)?.contains(node),
                ),
              ),
              stays:
                previousRect.width * previousRect.height > 0 &&
                currentRect.width * currentRect.height > 0,
            });
          }
        }
      }
      const perf = shifts
        ? new PerformanceObserver((list) => recordShifts(list.getEntries()))
        : null;
      perf?.observe({ type: "layout-shift" });
      const previous = element.getAttribute("data-scene-state");
      const observer = new MutationObserver(() => {
        if (element.dataset.sceneState !== "s6-committed" && match()) {
          element.dataset.sceneState = "s6-committed";
        }
      });
      observer.observe(element, { subtree: true, childList: true, attributes: true });
      let running = true;
      let sampledFrames = 0;
      function sampleFrame(time) {
        const committed = element.dataset.sceneState === "s6-committed";
        setTimeout(() => {
          if (!running) return;
          sampledFrames += 1;
          if (committed) trace.push(frame(time));
          if (sampledFrames < 90) requestAnimationFrame(sampleFrame);
        }, 0);
      }
      requestAnimationFrame(sampleFrame);
      // A rejecting sampler is reported after Playwright returns from the action.
      window.__s6Sample = window.__motionProbe
        .sample(element, { click() {} })
        .then(
          (sample) => ({ before, trace, layoutShifts, sample }),
          (error) => ({ error: String(error) }),
        )
        .finally(() => {
          running = false;
          observer.disconnect();
          if (perf) {
            recordShifts(perf.takeRecords());
            perf.disconnect();
          }
          if (previous === null) delete element.dataset.sceneState;
          else element.setAttribute("data-scene-state", previous);
        });
    },
    { target, neighbour, commit, also, exit, shifts },
  );
  await action();
  const result = await root.page().evaluate(() => window.__s6Sample);
  assert.equal(result.error, undefined, target);
  assert.ok(
    result.sample.settled && !result.sample.overflow,
    `${target}: settled within probe cap`,
  );
  assert.deepEqual(result.sample.atRest, [], target);
  assert.ok(result.trace.length >= 3, `${target}: missing committed-frame trace`);
  return result;
}

function bounded(trace, atRest, limit, label) {
  const settled = trace.findLastIndex((frame) => !atRest(frame)) + 1;
  assert.ok(settled < trace.length, `${label}: never settled`);
  const intervals = trace
    .slice(1)
    .map(({ time }, i) => time - trace[i].time)
    .sort((a, b) => a - b);
  const mid = (intervals.length - 1) / 2;
  const twoFrames = intervals[Math.floor(mid)] + intervals[Math.ceil(mid)];
  const elapsed = trace[settled].time - trace[0].time;
  assert.ok(
    Math.round(elapsed * 10) <= Math.round(limit * 10) + Math.round(twoFrames * 10),
    `${label}: ${elapsed.toFixed(1)} ms exceeds ${limit} ms plus two measured frames`,
  );
  return elapsed;
}

function reducedProof({ sample, trace }, label) {
  assert.equal(reducedState(sample), "still", `${label}: still from the first committed frame`);
  assert.ok(
    trace.every(({ target, neighbour }) => !target?.transform && !neighbour?.transform),
    label,
  );
}

function travel({ before, trace }, key, label) {
  const start = before[key];
  const end = trace.at(-1)[key];
  assert.ok(start && end && !near(start, end), `${label}: endpoints differ`);
  assert.ok(
    trace.some(
      ({ [key]: point }) =>
        point?.marked && point.transform && !near(point, start) && !near(point, end),
    ),
    `${label}: sampled an intermediate projected position`,
  );
  return bounded(
    trace,
    ({ [key]: point }) => point?.marked && !point.transform && near(point, end),
    springMs,
    label,
  );
}

async function lenses(nav, reduced) {
  const monitor = button(nav, "Monitor");
  const screener = button(nav, "Screener");
  assert.equal(await monitor.locator("[data-motion]").count(), 1, "Monitor starts with a marker");
  const result = await measure(nav, () => screener.click(), {
    target: marker,
    commit: { selector: "button:nth-of-type(2)", attribute: "aria-current", value: "page" },
  });
  assert.equal(await nav.locator("[data-motion]").count(), 1);
  assert.equal(await screener.locator("[data-motion]").getAttribute("aria-hidden"), "true");
  if (reduced) reducedProof(result, "Coverage lens");
  return {
    frames: result.sample.frames,
    settleMs: reduced ? null : travel(result, "target", "Coverage lens"),
  };
}

async function chipEffect(root, target, neighbour, action, exit, reduced, also = null) {
  const result = await measure(root, action, {
    target,
    neighbour,
    commit: { selector: target },
    also,
    exit,
    shifts: true,
  });
  const { layoutShifts, sample, trace } = result;
  // The query/status area can change after the input. Inside the measured surface, every
  // reported shift with two visible endpoints must belong to one of its moving chips.
  assert.deepEqual(
    layoutShifts.filter(({ chip, local, stays, recent }) => stays && !chip && (local || !recent)),
    [],
    `${target}: unrelated layout shifts`,
  );
  assert.ok(
    trace.every(({ target, neighbour }) =>
      [target, neighbour].every((node) => !node?.marked || !node.cssMotion),
    ),
    `${target}: CSS must not compete with the Motion transition`,
  );
  assert.equal(await root.locator('[data-motion="leaving"]').count(), 0);
  if (reduced) {
    reducedProof(result, target);
    return { frames: sample.frames, layoutShifts };
  }
  assert.ok(
    trace.some(({ target }) => target?.marked && fading(target)),
    `${target}: partial-opacity frame`,
  );
  if (exit) {
    const first = trace[0].target;
    assert.ok(
      first?.leaving && first.inert && first.ariaHidden,
      `${target}: immediately inert exit`,
    );
  }
  return {
    frames: sample.frames,
    fadeMs: bounded(
      trace,
      ({ target }) => (exit ? target === null : target?.opacity === 1),
      exit ? springMs : envelopeMs,
      target,
    ),
    reflowMs: neighbour ? travel(result, "neighbour", target) : null,
    layoutShifts,
  };
}

async function option(page, field, name) {
  await page.getByRole("button", { name: new RegExp(`${field}\\*?$`, "u") }).click();
  const choice = page.getByRole("option", { name, exact: true });
  await choice.waitFor();
  return choice;
}

async function scopeChips(page, reduced) {
  const card = page
    .locator(navSelector)
    .locator("xpath=ancestor::div[contains(@class, 'cs-cov-card')][1]");
  await (await option(page, "Period", period)).click();
  const group = card.locator('[role="group"][aria-label="Active filters"]');
  const existing = chip(`filter ${period}`);
  const added = chip(`filter ${sector}`);
  const initial = await group.evaluate((node) => window.__motionProbe.sample(node));
  assert.ok(initial.settled);
  assert.deepEqual(initial.atRest, []);
  const select = await option(page, "Scope", sector);
  const clearAll = ":scope > [data-motion]:last-child";
  const add = await chipEffect(
    group,
    added,
    existing,
    () => select.click(),
    false,
    reduced,
    clearAll,
  );
  const scoped = group.locator(added);
  await scoped.focus();
  const remove = await chipEffect(
    group,
    added,
    existing,
    () => scoped.press("Enter"),
    true,
    reduced,
    clearAll,
  );
  assert.equal(
    await group.locator(existing).evaluate((node) => node === document.activeElement),
    true,
  );
  assert.equal((await group.getByRole("button").last().innerText()).trim(), "Clear all");
  const last = group.locator(existing);
  await last.focus();
  const final = await chipEffect(card, existing, null, () => last.press("Enter"), true, reduced);
  assert.equal(
    await button(card, "Filters").evaluate((node) => node === document.activeElement),
    true,
  );
  assert.equal(await group.count(), 0);
  return { add, remove, final };
}

async function compareChips(page, nav, reduced) {
  await button(nav, "Charts & Compare").click();
  await page.getByRole("tab", { name: "Side-by-Side Compare", exact: true }).click();
  const panel = page.getByRole("tabpanel", { name: "Side-by-Side Compare", exact: true });
  const add = panel.getByRole("combobox", { name: "Add entity", exact: true });
  const [alpha, beta, gamma] = ["Alpha Telecom", "Beta Telecom", "Gamma Telecom"].map(chip);
  await add.selectOption({ label: "Alpha Telecom" });
  await add.selectOption({ label: "Beta Telecom" });
  await panel.getByRole("table", { name: "Side-by-side comparison" }).waitFor();
  // Observe the chip rail, whose geometry is independent of the comparison result below.
  await panel.locator(alpha).evaluate((node, beta) => {
    let rail = node.parentElement;
    while (rail && !rail.querySelector(beta)) rail = rail.parentElement;
    if (!rail) throw new Error("Missing shared entity chip rail");
    rail.setAttribute("data-s6-chip-rail", "");
  }, beta);
  const rail = panel.locator("[data-s6-chip-rail]");
  const added = await chipEffect(
    rail,
    gamma,
    null,
    () => add.selectOption({ label: "Gamma Telecom" }),
    false,
    reduced,
  );
  const middle = rail.locator(beta);
  await middle.focus();
  const removed = await chipEffect(rail, beta, gamma, () => middle.press("Enter"), true, reduced);
  assert.equal(await rail.locator(gamma).evaluate((node) => node === document.activeElement), true);
  const next = rail.locator(gamma);
  const previous = await chipEffect(rail, gamma, null, () => next.press("Enter"), true, reduced);
  const last = rail.locator(alpha);
  assert.equal(await last.evaluate((node) => node === document.activeElement), true);
  await last.focus();
  const final = await chipEffect(rail, alpha, null, () => last.press("Enter"), true, reduced);
  assert.equal(await add.evaluate((node) => node === document.activeElement), true);
  assert.equal(await panel.getByText("0 of 6 selected", { exact: true }).count(), 1);
  return { added, removed, previous, final };
}

async function chooser(page, nav, reduced) {
  const screener = button(nav, "Screener");
  if ((await screener.getAttribute("aria-current")) !== "page") await screener.click();
  const host = page.locator(".cs-cov-chooser");
  const trigger = host.getByRole("button", { name: /^Columns \(\d+\)$/u });
  const id = await trigger.getAttribute("aria-controls");
  assert.ok(id, "Columns controls an inline panel");
  const selector = `[id="${id}"]`;
  const panel = host.locator(selector);
  const change = (open, action) =>
    measure(host, action, {
      target: selector,
      commit: { selector: "button", attribute: "aria-expanded", value: String(open) },
      exit: !open,
    });
  const opened = await change(true, () => trigger.click());
  assert.ok(
    await panel.evaluate((node) => {
      const list = node.matches("ul") ? node : node.querySelector("ul");
      if (!list) return false;
      const style = getComputedStyle(list);
      return style.position === "absolute" && style.right === "0px" && Number(style.zIndex) >= 20;
    }),
    "column list is inline, right-aligned and floating",
  );
  const boxes = panel.getByRole("checkbox");
  assert.ok((await boxes.count()) > 1);
  for (const box of [boxes.first(), boxes.last()]) {
    await box.scrollIntoViewIfNeeded();
    assert.ok(
      await box.evaluate((node) => {
        const rect = node.getBoundingClientRect();
        return (
          rect.width > 0 &&
          rect.height > 0 &&
          document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2) === node
        );
      }),
      "all the way through the last checkbox, the list can scroll without clipping the control",
    );
  }
  const checkbox = boxes.last();
  const checked = await checkbox.isChecked();
  await checkbox.click();
  assert.equal(await checkbox.isChecked(), !checked);
  const closed = await change(false, () => checkbox.press("Escape"));
  assert.equal(await trigger.evaluate((node) => node === document.activeElement), true);
  assert.equal(await boxes.count(), 0, "closed checkboxes leave the accessibility tree");
  await trigger.click();
  await boxes.first().waitFor();
  await page.getByRole("heading", { name: "Coverage", exact: true }).click();
  assert.equal(
    await trigger.getAttribute("aria-expanded"),
    "false",
    "outside press closes Columns",
  );
  const frames = { open: opened.sample.frames, close: closed.sample.frames };
  if (reduced) {
    reducedProof(opened, "open Columns");
    reducedProof(closed, "close Columns");
    return frames;
  }
  for (const scene of [opened, closed]) {
    assert.ok(
      scene.trace.some(({ target }) => target?.marked && fading(target)),
      "Columns fades in and out",
    );
  }
  return {
    frames,
    openMs: bounded(
      opened.trace,
      ({ target }) => target?.opacity === 1,
      envelopeMs,
      "open Columns",
    ),
    closeMs: bounded(
      closed.trace,
      ({ target }) => !target || !target.height || target.opacity === 0,
      envelopeMs,
      "close Columns",
    ),
  };
}

function luminance({ data, width, height }, x, y) {
  assert.ok(x >= 0 && x < width && y >= 0 && y < height, "contrast sample within screenshot");
  const offset = (Math.floor(y) * width + Math.floor(x)) * 4;
  return [0.2126, 0.7152, 0.0722].reduce((sum, weight, i) => {
    const channel = data[offset + i] / 255;
    return (
      sum + weight * (channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4)
    );
  }, 0);
}

function edgeContrast(image, mark, selected, other) {
  return Math.max(
    ...[mark.y + 0.5, mark.y + mark.height - 0.5].map((y) => {
      const samples = [0.3, 0.4, 0.5, 0.6, 0.7].map((fraction) => {
        const a = luminance(image, mark.x + mark.width * fraction, y);
        const b = luminance(image, other.x + other.width * fraction, other.y + y - selected.y);
        return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      });
      return samples.sort((a, b) => a - b)[2];
    }),
  );
}

async function mediaProof(page, nav, name, artifacts, reduced) {
  const current = nav.locator('[aria-current="page"]');
  const monitor = button(nav, "Monitor");
  const results = {};
  for (const medium of ["forced-colours", "print"]) {
    const printing = medium === "print";
    let flight = null;
    try {
      if (printing && !reduced) {
        await monitor.click();
        flight = await page.waitForFunction(
          (selector) => {
            const node = document.querySelector(selector);
            const value = node && getComputedStyle(node).transform;
            return value && value !== "none" && !new DOMMatrixReadOnly(value).isIdentity;
          },
          `${navSelector} ${marker}`,
          { timeout: 1500 },
        );
      }
      await page.emulateMedia(printing ? { media: "print" } : { forcedColors: "active" });
      const selected = current.locator("[data-motion]");
      const neighbour = printing && !reduced ? button(nav, "Screener") : monitor;
      if (printing) {
        assert.deepEqual(
          await nav.evaluate((node) => window.__motionProbe.printIssues(node).issues),
          [],
        );
        assert.equal(
          await selected.evaluate((node) => getComputedStyle(node).printColorAdjust),
          "exact",
        );
        if (!reduced) {
          assert.ok(
            await selected.evaluate(
              (node) =>
                node.style.transform && !new DOMMatrixReadOnly(node.style.transform).isIdentity,
            ),
            "print emulation caught the spring in flight",
          );
        }
      }
      await nav.scrollIntoViewIfNeeded();
      const [mark, box, unselected] = await Promise.all([
        selected.boundingBox(),
        current.boundingBox(),
        neighbour.boundingBox(),
      ]);
      assert.ok(mark && box && unselected, `${medium}: both lens choices are visible`);
      const capture = path.join(artifacts, `${name}-${medium}.png`);
      const image = PNG.sync.read(await page.screenshot({ path: capture, scale: "css" }));
      const ratio = edgeContrast(image, mark, box, unselected);
      assert.ok(
        ratio >= 3,
        `${name} ${medium}: selected lens contrast ${ratio.toFixed(2)}:1 < 3:1`,
      );
      results[medium] = { ratio, capture, midAnimation: printing && !reduced };
    } finally {
      await page.emulateMedia({ media: "screen", forcedColors: "none" });
      if (flight) await flight.dispose();
    }
  }
  return results;
}

async function start(page, endpoint, theme) {
  await page.addInitScript((selector) => {
    window.__s6FirstPaint = new Promise((resolve) => {
      const observer = new MutationObserver(() => {
        const nav = document.querySelector(selector);
        if (!nav) return;
        observer.disconnect();
        const timed = document.getAnimations().filter((animation) => {
          const target = animation.effect?.target;
          return (
            target &&
            (nav.contains(target) || target.hasAttribute("data-motion")) &&
            animation.effect.getComputedTiming().activeDuration > 0 &&
            (animation.pending || animation.playState === "running")
          );
        }).length;
        resolve(
          window.__motionProbe.sample(nav, undefined, { markedOnly: true }).then((sample) => ({
            timed,
            sample,
            displaced: sample.first.some(
              ({ values }) =>
                values.transform !== "none" && !new DOMMatrixReadOnly(values.transform).isIdentity,
            ),
          })),
        );
      });
      observer.observe(document, { subtree: true, childList: true });
    });
  }, navSelector);
  await page.goto(new URL("/coverage", endpoint).href);
  const nav = page.getByRole("navigation", { name: "Coverage lenses", exact: true });
  await nav.waitFor();
  const { timed, sample: initial, displaced } = await page.evaluate(() => window.__s6FirstPaint);
  // Fonts may resize the marker before fonts.ready. A transform, opacity, clip, timed effect
  // or inline style write during that window still fails the first-frame key.
  const fontGeometry = new Set(["rect", "width", "height"]);
  assert.equal(
    timed + initial.animationCount + initial.styleMutations,
    0,
    "Coverage starts no motion",
  );
  assert.deepEqual(
    Object.values(initial.changed)
      .flat()
      .filter((key) => !fontGeometry.has(key)),
    [],
  );
  assert.deepEqual(initial.membership, []);
  assert.equal(initial.first.length, 1, "first painted selection already has its marker");
  assert.equal(initial.first[0].values.opacity, "1");
  assert.equal(displaced, false);
  assert.equal(await page.locator("html").getAttribute("data-theme"), theme);
  await page.getByRole("table", { name: "Monitor Summary Table", exact: true }).waitFor();
  await page.evaluate(() => document.fonts.ready);
  const [toolbar, motion] = await Promise.all([
    nav.evaluate((node) => window.__motionProbe.sample(node)),
    page.evaluate(() =>
      window.__motionProbe.sample(document.body, undefined, { markedOnly: true }),
    ),
  ]);
  for (const sample of [toolbar, motion]) {
    assert.equal(sample.state, "still", "Coverage starts no script or CSS animation");
    assert.equal(sample.overflow, false);
    assert.deepEqual(sample.atRest, []);
  }
  return { nav, firstFrames: { mount: initial.frames, fontsReady: toolbar.frames } };
}

// Receive the authenticated, offline-guarded context with the shared motion probe installed.
export async function checkMotionS6(context, { endpoint, artifacts, channel }) {
  const results = {};
  for (const [theme, width] of [
    ["light", 1440],
    ["dim", 1440],
    ["dark", 1440],
    ["light", 1024],
  ]) {
    for (const reduced of [false, true]) {
      const name = `${channel}-s6-${theme}-${width}-${reduced ? "reduce" : "default"}`;
      const page = await context.newPage();
      try {
        await page.setViewportSize({ width, height: 1080 });
        await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
        await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
        await coverageInputs(page, endpoint);
        const { nav, firstFrames } = await start(page, endpoint, theme);
        const lens = await lenses(nav, reduced);
        const media = await mediaProof(page, nav, name, artifacts, reduced);
        const filters = await scopeChips(page, reduced);
        const columns = await chooser(page, nav, reduced);
        const entities = await compareChips(page, nav, reduced);
        const rest = await page.evaluate(() =>
          window.__motionProbe.sample(document.body, undefined, { markedOnly: true }),
        );
        assert.ok(rest.settled);
        assert.deepEqual(rest.atRest, []);
        const diagnostics = await page.evaluate(() => window.__motionProbe.diagnostics);
        assert.deepEqual(diagnostics, { csp: [], styleElementsAdded: 0 });
        results[name] = { firstFrames, lens, filters, columns, entities, media, diagnostics };
      } finally {
        await page.close();
      }
    }
  }
  return { input: "Three-issuer synthetic Coverage snapshot", results };
}
