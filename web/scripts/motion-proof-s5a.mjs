import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { ENVELOPE } from "../src/motion/tokens.ts";
import { reducedState } from "./motion-probe.mjs";

const envelopeMs = ENVELOPE.duration * 1000;
const appearances = [
  ["light", 1440],
  ["dim", 1440],
  ["dark", 1440],
  ["light", 1024],
];
const settingsLabels = [
  "Credit temperature bands",
  "Read history",
  "Issuers with no RV book row · 1",
  "Borrower names matching no issuer · 1",
  "Sector notes · 1",
  "Rows skipped · 1",
];
const readAt = "2026-10-31T10:00:00Z";
// The no-cost connected service has no Admin account. Use the same product entry, CSS and CSP
// with a representative status response that makes each optional disclosure reachable.
const market = {
  options: {
    path: "",
    interval_minutes: 60,
    enabled: false,
    bands: {
      leverage: [5.5, 7],
      cover: [2.5, 2],
      fcf_debt: [5, 0],
      liquidity: [1.5, 1],
      covenant_headroom: [15, 5],
    },
  },
  last_read: readAt,
  last_error: null,
  row_count: 1,
  stale: false,
  reader: "idle",
  history: [{ read_at: readAt, row_count: 1, error: null }],
  tabs: [],
  header_changes: [],
  notices: [],
  mapping: [],
  bics: {},
  aliases: [],
  unmatched: [{ issuer: "northbridge", name: "Northbridge", reason: "No matching borrower" }],
  unmatched_borrowers: ["Cedar Industries"],
  sector_notes: [{ tab: "Loans", line: 2, l1: "Industrials", l2: "", reason: "Group missing" }],
  bindings: [],
  openfigi: {
    enabled: true,
    state: "idle",
    last_run: null,
    checked_read_at: null,
    failures: [],
    flags: [],
    skipped: [{ tab: "Loans", line: 2, reason: "No FIGI" }],
  },
};

function withMeta(html, name, content) {
  const tag = `<meta name="${name}" content="${content}" />`;
  const existing = new RegExp(`<meta\\b[^>]*name="${name}"[^>]*>`, "u");
  return existing.test(html)
    ? html.replace(existing, tag)
    : html.replace("</head>", tag + "</head>");
}

export async function adminFixture(page, endpoint) {
  const settings = new URL("/settings?s5a=admin", endpoint).href;
  await page.route(settings, async (route) => {
    const response = await route.fetch({ maxRedirects: 0 });
    assert.ok(response.ok());
    const html = await response.text();
    assert.match(html, /style-src 'self';/u);
    const headers = response.headers();
    delete headers["content-length"];
    delete headers["content-encoding"];
    await route.fulfill({
      response,
      headers,
      body: withMeta(withMeta(html, "credit-os-mode", "live"), "credit-os-sign-in", "on"),
    });
  });
  await page.route(new URL("/auth/me", endpoint).href, (route) =>
    route.fulfill({ json: { account: { id: 4, display_name: "Casey", profile_type: "admin" } } }),
  );
  await page.route(new URL("/connected/admin/market", endpoint).href, (route) => {
    assert.equal(route.request().method(), "GET", "The motion proof must not save admin settings");
    return route.fulfill({ json: market });
  });
  return settings;
}

async function disclosure(page, name) {
  const trigger = page.getByRole("button", { name, exact: typeof name === "string" });
  await trigger.waitFor();
  const id = await trigger.getAttribute("aria-controls");
  assert.ok(id, "Missing disclosure panel id for " + String(name));
  assert.equal(await trigger.evaluate((node) => node.matches('button[type="button"]')), true);
  const panel = page.locator("[id=" + JSON.stringify(id) + "]");
  await panel.waitFor({ state: "attached" });
  return { trigger, panel };
}

async function checkState({ trigger, panel }, open) {
  await trigger
    .page()
    .waitForFunction(
      ({ id, open }) =>
        document.getElementById(id)?.getAttribute("hidden") === (open ? null : "until-found"),
      { id: await panel.getAttribute("id"), open },
    );
  assert.equal(await trigger.getAttribute("aria-expanded"), String(open));
}

async function checkClosedTabOrder({ trigger, panel }) {
  await trigger.focus();
  await trigger.page().keyboard.press("Tab");
  assert.equal(await panel.evaluate((node) => node.contains(document.activeElement)), false);
}

async function sampleHeight({ trigger, panel }) {
  return trigger.evaluate(
    async (button, id) => {
      const node = document.getElementById(id);
      const frames = [];
      let frame;
      const state = () => button.getAttribute("aria-expanded");
      const previous = state();
      node.dataset.sceneState = previous;
      const watch = new MutationObserver(() => {
        node.dataset.sceneState = state();
      });
      watch.observe(button, { attributeFilter: ["aria-expanded"] });
      const start = () => {
        const started = performance.now();
        const read = () => {
          frames.push({
            time: performance.now() - started,
            height: node.getBoundingClientRect().height,
            styleHeight: node.style.height,
          });
          if (frames.length < 45) frame = requestAnimationFrame(read);
        };
        frame = requestAnimationFrame(read);
      };
      button.addEventListener("click", start, { once: true });
      const before = node.getBoundingClientRect().height;
      const initialStyleHeight = node.style.height;
      try {
        const sample = await window.__motionProbe.sample(node, button);
        return {
          sample,
          before,
          after: node.getBoundingClientRect().height,
          initialStyleHeight,
          frames,
        };
      } finally {
        watch.disconnect();
        button.removeEventListener("click", start);
        cancelAnimationFrame(frame);
        delete node.dataset.sceneState;
      }
    },
    await panel.getAttribute("id"),
  );
}

export function assertHeightEnvelope(frames, before, after, initialStyleHeight, label = "Panel") {
  const low = Math.min(before, after);
  const high = Math.max(before, after);
  const moving = frames.filter(({ height }) => height > low + 0.5 && height < high - 0.5);
  assert.ok(moving.length >= 2, label + " must ease through intermediate heights");
  const intervals = frames
    .slice(1)
    .map(({ time }, index) => time - frames[index].time)
    .sort((a, b) => a - b);
  const tick = intervals[Math.floor(intervals.length / 2)];
  const parsedInitial = Number.parseFloat(initialStyleHeight);
  const startIdx = frames.findIndex(({ height, styleHeight }) => {
    if (Math.abs(height - before) > 0.02) return true;
    const parsedStyle = Number.parseFloat(styleHeight);
    return (
      Number.isFinite(parsedStyle) &&
      Math.abs(parsedStyle - before) > 0.001 &&
      (!Number.isFinite(parsedInitial) || Math.abs(parsedStyle - parsedInitial) > 0.001)
    );
  });
  const start = startIdx >= 0 ? frames[startIdx] : undefined;
  const lastMoving = frames.findLastIndex(({ height }) => Math.abs(height - after) > 0.02);
  const end = lastMoving >= 0 ? frames[lastMoving + 1] : undefined;
  const duration = start && end ? end.time - start.time : undefined;
  assert.ok(
    start &&
      end &&
      Math.abs(end.height - after) <= 0.02 &&
      lastMoving >= startIdx &&
      tick > 0 &&
      Math.round(Math.abs(duration - envelopeMs) * 10) <= Math.round(tick * 20),
    label +
      " must ease over the 200 ms envelope (got " +
      (duration === undefined ? "missing" : duration.toFixed(1)) +
      " ms with " +
      tick +
      " ms frames)",
  );
}

async function checkToggle(scene, open, reduced) {
  const { sample, before, after, initialStyleHeight, frames } = await sampleHeight(scene);
  const label = (await scene.trigger.textContent()).trim();
  await checkState(scene, open);
  assert.ok(sample.settled && !sample.overflow && sample.frames >= 30, label + " probe bounds");
  assert.deepEqual(sample.atRest, [], label);
  assert.ok(open ? after > before : before > after, label + " changes panel height");
  if (reduced) {
    assert.equal(reducedState(sample), "still", label + " reduced motion from committed frame 1");
    assert.ok(
      frames.every(({ height }) => height === after),
      label + " changes height at once",
    );
  } else {
    assertHeightEnvelope(frames, before, after, initialStyleHeight, label);
  }
  return sample.frames;
}

async function checkFocusRing(control) {
  await control.page().keyboard.press("Tab");
  await control.evaluate((node) => {
    node.scrollIntoView({ block: "center" });
    node.focus({ preventScroll: true });
  });
  const issue = await control.evaluate((node) => {
    const style = getComputedStyle(node);
    if (
      !node.matches(":focus-visible") ||
      style.outlineStyle === "none" ||
      !parseFloat(style.outlineWidth)
    )
      return "missing keyboard outline";
    const padding = Math.max(0, parseFloat(style.outlineWidth) + parseFloat(style.outlineOffset));
    const box = node.getBoundingClientRect();
    for (let parent = node.parentElement; parent; parent = parent.parentElement) {
      const { overflowX, overflowY } = getComputedStyle(parent);
      const bounds = parent.getBoundingClientRect();
      if (
        (overflowX !== "visible" &&
          (box.left - padding < bounds.left || box.right + padding > bounds.right)) ||
        (overflowY !== "visible" &&
          (box.top - padding < bounds.top || box.bottom + padding > bounds.bottom))
      )
        return "outline clipped by " + parent.localName + "." + parent.className;
    }
    return null;
  });
  assert.equal(issue, null);
}

async function checkPrint(scene, open, fullHeight) {
  const { trigger, panel } = scene;
  const page = trigger.page();
  const id = await panel.getAttribute("id");
  await trigger.evaluate((button) => {
    button.addEventListener(
      "click",
      () => {
        button.dataset.s5aPressedAt = String(performance.now());
      },
      { once: true },
    );
    button.click();
  });
  const midFlight = await page.waitForFunction(
    ({ id, fullHeight }) => {
      const height = document.getElementById(id).getBoundingClientRect().height;
      return height > 0.5 && height < fullHeight - 0.5;
    },
    { id, fullHeight },
  );
  await midFlight.dispose();
  await page.emulateMedia({ media: "print" });
  try {
    const elapsed = await trigger.evaluate(
      (button) => performance.now() - Number(button.dataset.s5aPressedAt),
    );
    assert.ok(elapsed <= envelopeMs, "Print must be sampled inside the height transition");
    const printed = await panel.evaluate((node) => ({
      height: node.getBoundingClientRect().height,
      clipped: node.clientHeight + 1 < node.scrollHeight,
    }));
    if (open) {
      assert.ok(
        printed.height >= fullHeight - 1 && !printed.clipped,
        "Print shows the full opening panel",
      );
    } else {
      assert.equal(printed.height, 0, "Print hides the closing panel");
    }
    return { open, elapsed, ...printed };
  } finally {
    await page.emulateMedia({ media: "screen" });
    await checkState(scene, open);
    const rested = await page.evaluate(() =>
      window.__motionProbe.sample(document.body, undefined, { markedOnly: true }),
    );
    assert.deepEqual(rested.atRest, []);
  }
}

async function findText(page, target, phrase) {
  await target.evaluate((panel) => {
    const record = (event) => {
      if (!event.isTrusted || event.target !== panel) return;
      panel.dataset.s5aFound = "yes";
      document.removeEventListener("beforematch", record, true);
    };
    document.addEventListener("beforematch", record, true);
  });
  await page.evaluate((phrase) => {
    const link = document.createElement("a");
    link.href = (location.hash.split(":~:")[0] || "#") + ":~:text=" + encodeURIComponent(phrase);
    link.textContent = "Find disclosure text";
    document.body.prepend(link);
  }, phrase);
  const link = page.getByRole("link", { name: "Find disclosure text", exact: true });
  await link.click();
  await page.waitForFunction(
    (id) => document.getElementById(id)?.dataset.s5aFound === "yes",
    await target.getAttribute("id"),
    { timeout: 5000 },
  );
  await link.evaluate((node) => node.remove());
}

async function checkDiagnostics(page) {
  return page
    .evaluate(async () => {
      const probe = window.__motionProbe;
      const { frames, atRest, settled, overflow } = await probe.sample(document.body, undefined, {
        markedOnly: true,
      });
      return { frames, atRest, settled, overflow, ...probe.diagnostics };
    })
    .then((result) => {
      assert.ok(result.settled && !result.overflow);
      assert.deepEqual(result.atRest, []);
      assert.deepEqual(result.csp, []);
      assert.equal(result.styleElementsAdded, 0);
      return result;
    });
}

async function checkSettings(page, url, theme, reduced) {
  await page.goto(url);
  await page.locator("html[data-theme=" + theme + "]").waitFor();
  await page.getByText("Casey · Admin", { exact: true }).waitFor();
  await page.evaluate(() => document.fonts.ready);
  const frames = [];
  const print = [];
  for (const label of settingsLabels) {
    const scene = await disclosure(page, label);
    await checkState(scene, false);
    await checkClosedTabOrder(scene);
    frames.push(await checkToggle(scene, true, reduced));
    await checkFocusRing(scene.trigger);
    if (label === settingsLabels[0]) {
      await checkFocusRing(
        scene.panel.getByRole("spinbutton", { name: "Gross or net leverage (x) hot" }),
      );
    }
    const height = (await scene.panel.boundingBox()).height;
    frames.push(await checkToggle(scene, false, reduced));
    if (!reduced && label === settingsLabels[0]) {
      print.push(await checkPrint(scene, true, height), await checkPrint(scene, false, height));
    }
  }
  return { toggles: frames, print, ...(await checkDiagnostics(page)) };
}

async function startContext(page, filing) {
  await page.getByLabel("Issuer name", { exact: true }).fill("Northbridge Synthetic Group");
  await page.getByLabel("As-of date", { exact: true }).fill("2025-03-31");
  await page.getByLabel("Your name", { exact: true }).fill("Ana L");
  await page.getByLabel("Documents", { exact: true }).setInputFiles({
    name: "northbridge-filing.txt",
    mimeType: "text/plain",
    buffer: filing,
  });
  await page.getByRole("button", { name: "Continue to purpose", exact: true }).click();
  await page.getByRole("button", { name: "Continue to context", exact: true }).click();
  await page.getByRole("heading", { name: "More context", exact: true }).waitFor();
}

async function checkContext(page, filing, reduced) {
  await startContext(page, filing);
  const research = await disclosure(page, /^For the research\b/u);
  const deal = await disclosure(page, /^Ratings, quotes and facilities\b/u);
  const frames = [
    await checkToggle(research, true, reduced),
    await checkToggle(deal, true, reduced),
  ];
  await checkState(research, false);
  await page.getByRole("button", { name: "Add facility", exact: true }).click();
  const row = await disclosure(page, /^Facility 1\b/u);
  await checkState(row, true);
  const maturity = row.panel.getByLabel("Maturity", { exact: true });
  await checkFocusRing(maturity);
  frames.push(await checkToggle(row, false, reduced));
  await checkState(deal, true);
  frames.push(await checkToggle(deal, false, reduced));
  await findText(page, row.panel, "Facility ID");
  await checkState(deal, true);
  await checkState(row, true);
  await checkState(research, false);

  await row.trigger.click();
  await checkState(row, false);
  await deal.trigger.click();
  await checkState(deal, false);
  // Put the real control into an invalid state. Review uses the browser's normal submit validation.
  await maturity.evaluate((input) => input.setCustomValidity("Enter a valid maturity date."));
  await page.getByRole("button", { name: "Review run", exact: true }).click();
  await checkState(deal, true);
  await checkState(row, true);
  await page.waitForFunction(
    (id) => document.activeElement?.id === id,
    await maturity.getAttribute("id"),
  );
  return frames;
}

async function checkStart(page, endpoint, theme, reduced, filing) {
  await page.goto(new URL("/start", endpoint).href);
  await page.locator("html[data-theme=" + theme + "]").waitFor();
  const portfolios = await disclosure(page, /^Optional portfolios\b/u);
  await page.evaluate(() => document.fonts.ready);
  await checkState(portfolios, false);
  await checkClosedTabOrder(portfolios);
  const frames = [await checkToggle(portfolios, true, reduced)];
  await checkFocusRing(portfolios.trigger);
  await checkFocusRing(portfolios.panel.getByRole("textbox", { name: "Portfolio name" }));
  const height = (await portfolios.panel.boundingBox()).height;
  frames.push(await checkToggle(portfolios, false, reduced));
  const print = reduced
    ? []
    : [await checkPrint(portfolios, true, height), await checkPrint(portfolios, false, height)];
  await findText(page, portfolios.panel, "Choose portfolio files");
  await checkState(portfolios, true);
  frames.push(...(await checkContext(page, filing, reduced)));
  return { toggles: frames, print, ...(await checkDiagnostics(page)) };
}

export async function checkMotionS5a({ context, endpoint }) {
  assert.equal(envelopeMs, 200);
  const filing = await readFile(
    path.resolve(import.meta.dirname, "../../proof/northbridge-filing.txt"),
  );
  const readings = [];
  for (const [theme, width] of appearances) {
    for (const reduced of [false, true]) {
      const page = await context.newPage();
      try {
        page.setDefaultTimeout(10000);
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
        await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
        const start = await checkStart(page, endpoint, theme, reduced, filing);
        const settings = await checkSettings(
          page,
          await adminFixture(page, endpoint),
          theme,
          reduced,
        );
        readings.push({ theme, width, reduced, start, settings });
      } finally {
        await page.close();
      }
    }
  }
  return readings;
}
