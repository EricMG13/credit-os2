import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";
import { ENVELOPE } from "../src/motion/tokens.ts";
import { reducedState } from "./motion-probe.mjs";

const envelopeMs = ENVELOPE.duration * 1000;
const fixturePath = "/__s4-expanding-fixture";
const question = "What would defer the first refinancing payment?";
const answer = "The reserve release would defer the payment.";
const uncertainty = "Lender consent to the reserve release remains outstanding.";
const ledgerText =
  "Cash reserves support the refinancing plan. " +
  "The next cash flow test will determine how much remains available for repayment. ".repeat(8) +
  "The maturity remains due in September.";
const axisTarget = "October refinancing";

const scenes = [
  {
    site: "research",
    region: "Research questions and answers",
    label: question,
    lead: answer,
    text: uncertainty,
    detail: /^Uncertainty Lender consent to the reserve release remains outstanding\.$/u,
  },
  { site: "committee", label: "Show 1 more point", text: "Point 9" },
  { site: "committee-text", label: "Show more", text: ledgerText, nested: true },
  {
    site: "security",
    section: "modules/CP-3",
    region: "Instrument matrix",
    label: "Why Synthetic unsecured notes",
    text: "Recovery basis unavailable",
  },
  { site: "ratings", label: "Other rating records", text: "Superseded" },
  { site: "withheld", label: "The table as written", text: "Indicative notes" },
  { site: "blocked", label: "The table as written", text: "Indicative notes" },
  { site: "dates", label: "Show the other 2 dated rows", text: axisTarget },
  { site: "judgement", label: "Read the module's text", text: "Senior leverage" },
];

function fixtureSource() {
  // Build authored handoffs and render the real report surfaces. Northbridge Full has no
  // historical rating register, blocked yield chart, overflow ledger or folded dated lane.
  return [
    'import { createRoot } from "react-dom/client";',
    'import { MotionRoot } from "@/motion/MotionRoot";',
    'import { Modules } from "@/pages/connected/report/Modules";',
    'import { LaneTile } from "@/pages/connected/report/leads/parts";',
    'import { RatingRegister } from "@/pages/connected/report/leads/ratingRegister";',
    'import { JudgementRow } from "@/pages/connected/report/overview/JudgementRow";',
    "const run = { folder: 's4-fixture', asOf: '2025-03-31', issuer: 'S4 fixture' };",
    "const snapshot = { chips: {} };",
    "const href = (line) => '#evidence/s4-fixture/' + line;",
    "const section = (heading, blocks = [], level = 3) => ({ heading, blocks, level, line: blocks[0]?.line - 1 || 1 });",
    "const table = (line, headers, rows) => ({ type: 'table', line, headers, rows: rows.map((cells, i) => ({ line: line + i + 2, cells })) });",
    "const entry = (module, ...sections) => ({ output: { module, id: 's4/' + module, href: module + '.md', label: module }, selected: true, sections: [section('Findings', [], 2), ...sections] });",
    "const view = (handoff) => ({ entries: [handoff], lead: handoff, models: [], modules: [{ id: handoff.output.module, name: handoff.output.label, state: 'Delivered', outputs: [handoff] }] });",
    "const modulePage = (handoff) => <Modules module={handoff.output.module} snapshot={snapshot} run={run} view={view(handoff)} />;",
    "const research = entry('CP-DR',",
    "  section('TDR.1 — Locked questions', [table(10, ['question_id', 'text'], [['RQ-reserve', " +
      JSON.stringify(question) +
      "]])]),",
    "  section('TDR.3 — Answers', [table(14, ['question_id', 'answer_state', 'answer', 'uncertainty'], [['RQ-reserve', 'partly', " +
      JSON.stringify(answer) +
      ", " +
      JSON.stringify(uncertainty) +
      "]])]));",
    "const points = Array.from({ length: 9 }, (_, i) => ['r' + (i + 1), 'Point ' + (i + 1), 'Counter case', i === 8 ? " +
      JSON.stringify(ledgerText) +
      " : 'Cash balance', 'Higher costs', 'Refinancing progress', 'n/a']);",
    "const committee = entry('CP-6', section('T6A.4', [table(20, ['Item', 'CP-2 row', 'Counter-case', 'Evidence for', 'Evidence against', 'What would change the view', 'Basis'], points)]));",
    "const ratings = table(30, ['Agency', 'Issuer/instrument', 'Rating', 'Outlook/watch', 'Effective date', 'Status'], [['Example Ratings', 'Issuer', 'B3', 'Stable', '2024-09-30', 'Superseded']]);",
    "const market = (blocked) => entry('CP-3D', section('Bottom line', [{ type: 'text', line: 5, end: 5, text: blocked ? 'Not assessable: market quotes were not verified.' : 'The yield comparison is unavailable.' }]), section('Chart data: yield against maturity', [table(40, ['Instrument', 'Maturity date', 'Yield', 'Spread', 'Quote date', 'Source class', 'Reporting unit', 'Basis and limitation'], [['Indicative notes', '2029-06-30', '6.2', '247 bp', '2025-03-31', 'Last trade', '%', 'An indicative level.']])]));",
    "const dates = ['2026-04-15', '2026-05-15', '2026-06-15', '2026-08-15', '2026-10-15'];",
    "const events = ['April maturity', 'May review', 'June payment', 'August call', " +
      JSON.stringify(axisTarget) +
      "].map((event, i) => { const date = dates[i], time = Date.parse(date); return { date, precision: 'day', published: '', event, status: 'Scheduled', relevance: '', category: 'Scheduled', from: time, to: time, line: 50 + i }; });",
    "const judgement = entry('CP-6', section('Key findings', [table(60, ['Metric', 'Value'], [['Senior leverage', '3.6x']])]));",
    "const sites = { research: modulePage(research), committee: modulePage(committee), 'committee-text': modulePage(committee), ratings: <RatingRegister table={ratings} href={href} />, withheld: modulePage(market(false)), blocked: modulePage(market(true)), dates: <LaneTile label='Refinancing dates' title='Refinancing dates' span={12} lane={{ state: 'ready', line: 49, events, unplaced: [] }} asOf={run.asOf} href={href} />, judgement: <JudgementRow snapshot={snapshot} run={run} view={view(judgement)} /> };",
    "const site = new URLSearchParams(location.search).get('site');",
    "if (!Object.hasOwn(sites, site)) throw new Error('Unknown S4 fixture ' + site);",
    "createRoot(document.getElementById('root')).render(<MotionRoot><div className='cs-root block' data-density='comfortable'><main className='cs-main p-6'>{sites[site]}</main></div></MotionRoot>);",
  ].join("\n");
}

export async function buildFixture() {
  const web = path.resolve(import.meta.dirname, "..");
  const dist = path.join(web, "dist");
  const [source, built] = await Promise.all(
    [web, dist].map((dir) => readFile(path.join(dir, "connected.html"), "utf8")),
  );
  const csp = source.match(/http-equiv="Content-Security-Policy"\s+content="([^"]+)"/u)?.[1];
  const css = built.match(/\bhref="\.\/(connected-assets\/[^"/]+\.css)"/u)?.[1];
  assert.ok(csp && css, "The S4 fixture needs the connected CSP and compiled product stylesheet");

  const { build } = createRequire(import.meta.resolve("vite"))("esbuild");
  const { outputFiles } = await build({
    stdin: { contents: fixtureSource(), loader: "tsx", resolveDir: web },
    alias: { "@": path.join(web, "src") },
    bundle: true,
    format: "iife",
    jsx: "automatic",
    outfile: path.join(dist, "s4-fixture.js"),
    define: { "process.env.NODE_ENV": '"production"' },
    loader: { ".css": "empty" },
    write: false,
  });
  const script = outputFiles.find((file) => file.path.endsWith(".js"));
  const modules = outputFiles.find((file) => file.path.endsWith(".css"));
  assert.ok(script && modules, "The fixture must compile both its script and component CSS");
  const html = source
    .replace('src="./assets/theme-init.js"', 'src="/assets/theme-init.js"')
    .replace(
      '<script type="module" src="/src/connected-main.tsx"></script>',
      '<script defer src="' + fixturePath + '.js"></script>',
    )
    .replace(
      "</head>",
      '<link rel="stylesheet" href="/' +
        css +
        '" />' +
        '<link rel="stylesheet" href="' +
        fixturePath +
        '.css" /></head>',
    );
  return {
    csp,
    html,
    script: Buffer.from(script.contents),
    modules: Buffer.from(modules.contents),
    css,
    stylesheet: await readFile(path.join(dist, css)),
  };
}

async function serveFixture(page, endpoint, fixture) {
  const origin = new URL(endpoint).origin;
  await page.route(
    (url) => url.origin === origin && url.pathname === fixturePath,
    (route) =>
      route.fulfill({
        contentType: "text/html",
        headers: { "Content-Security-Policy": fixture.csp },
        body: fixture.html,
      }),
  );
  await page.route(new URL(fixturePath + ".js", endpoint).href, (route) =>
    route.fulfill({ contentType: "text/javascript", body: fixture.script }),
  );
  await page.route(new URL(fixturePath + ".css", endpoint).href, (route) =>
    route.fulfill({ contentType: "text/css", body: fixture.modules }),
  );
  await page.route(new URL("/" + fixture.css, endpoint).href, (route) =>
    route.fulfill({ contentType: "text/css", body: fixture.stylesheet }),
  );
}

async function disclosure(page, scope, name, includeHidden = false) {
  const initialTrigger = scope.getByRole("button", { name, exact: true, includeHidden });
  await initialTrigger.waitFor({ state: "attached" });
  const id = await initialTrigger.getAttribute("aria-controls");
  assert.ok(id, name + " must name its mounted panel");
  // Keep following the same control when it changes from Show more to Show less.
  const trigger = scope.locator("button[aria-controls=" + JSON.stringify(id) + "]");
  assert.equal(await trigger.count(), 1, name + " must uniquely control this panel");
  const panel = page.locator("[id=" + JSON.stringify(id) + "]");
  assert.equal(await panel.count(), 1, name + " must control exactly one panel");
  return { trigger, panel, id };
}

async function state({ trigger, panel }, open) {
  assert.equal(await trigger.getAttribute("aria-expanded"), String(open));
  assert.equal(await panel.getAttribute("hidden"), open ? null : "until-found");
}

async function sampleToggle({ trigger, id }) {
  return trigger.evaluate(async (button, panelId) => {
    const panel = document.getElementById(panelId);
    const before = panel.getBoundingClientRect().height;
    const frames = [];
    let frame;
    let started;
    const previous = button.getAttribute("aria-expanded");
    panel.dataset.sceneState = previous;
    const commit = new MutationObserver(() => {
      panel.dataset.sceneState = button.getAttribute("aria-expanded");
    });
    const read = (time) => {
      if (button.getAttribute("aria-expanded") !== previous) {
        started ??= time;
        frames.push({ time: time - started, height: panel.getBoundingClientRect().height });
      }
      if (frames.length < 45) frame = requestAnimationFrame(read);
    };
    const start = () => {
      frame = requestAnimationFrame(read);
    };
    commit.observe(button, { attributeFilter: ["aria-expanded"] });
    button.addEventListener("click", start, { once: true });
    try {
      const probe = await window.__motionProbe.sample(panel, button, { markedOnly: true });
      return { probe, frames, before, after: panel.getBoundingClientRect().height };
    } finally {
      cancelAnimationFrame(frame);
      commit.disconnect();
      button.removeEventListener("click", start);
      delete panel.dataset.sceneState;
    }
  }, id);
}

export function checkToggleTiming(frames, before, after) {
  const between = frames.filter(
    ({ height }) =>
      height > Math.min(before, after) + 0.5 && height < Math.max(before, after) - 0.5,
  );
  assert.ok(between.length >= 2, "Height must ease through intermediate values");
  const gaps = frames
    .slice(1)
    .map(({ time }, index) => time - frames[index].time)
    .sort((a, b) => a - b);
  const frameMs = gaps[Math.floor(gaps.length / 2)];
  const finish = frames[frames.indexOf(between.at(-1)) + 1];
  assert.ok(
    finish && Math.round(Math.abs(finish.time - envelopeMs) * 10) <= Math.round(frameMs * 30),
    "Height must finish in the 200 ms envelope within three sampled frames",
  );
  return { finishMs: finish.time, frameMs };
}

async function checkToggle(control, open, reduced) {
  const { probe, frames, before, after } = await sampleToggle(control);
  await state(control, open);
  assert.ok(probe.settled && !probe.overflow, "Frame probe must settle within its bounds");
  assert.ok(frames.length >= 2, "Height must be sampled from the first committed frame");
  assert.deepEqual(probe.atRest, []);
  assert.ok(open ? after > before : after < before, "Panel must change height");
  if (reduced) {
    assert.equal(reducedState(probe), "still");
    assert.ok(
      frames.every(({ height }) => height === after),
      "Reduced height changes on frame 1",
    );
    return { frames: probe.frames, reducedState: "still", height: after };
  }
  assert.equal(probe.state, "moved");
  const { finishMs, frameMs } = checkToggleTiming(frames, before, after);
  return { frames: probe.frames, finishMs, frameMs, height: after };
}

async function checkFocus(page, { trigger, panel }) {
  await trigger.blur();
  await page.keyboard.press("Tab");
  await trigger.evaluate((button) => {
    button.scrollIntoView({ block: "center" });
    button.focus({ preventScroll: true });
  });
  const fits = await trigger.evaluate((button) => {
    const { outlineStyle, outlineWidth, outlineOffset } = getComputedStyle(button);
    if (
      !button.matches(":focus-visible") ||
      outlineStyle === "none" ||
      parseFloat(outlineWidth) === 0
    )
      return false;
    const pad = Math.max(0, parseFloat(outlineWidth) + parseFloat(outlineOffset));
    const rect = button.getBoundingClientRect();
    for (let element = button.parentElement; element; element = element.parentElement) {
      const { overflowX, overflowY } = getComputedStyle(element);
      const bounds = element.getBoundingClientRect();
      if (
        (overflowX !== "visible" &&
          (rect.left - pad < bounds.left || rect.right + pad > bounds.right)) ||
        (overflowY !== "visible" &&
          (rect.top - pad < bounds.top || rect.bottom + pad > bounds.bottom))
      )
        return false;
    }
    return true;
  });
  assert.ok(fits, "Keyboard focus outline must be visible and unclipped");
  for (const key of ["Tab", "Shift+Tab"]) {
    await page.keyboard.press(key);
    assert.equal(await panel.evaluate((node) => node.contains(document.activeElement)), false);
  }
}

export function leadTextFragmentHref(hash, phrase, suffix) {
  const directive = encodeURIComponent(phrase) + (suffix ? ",-" + encodeURIComponent(suffix) : "");
  return (hash || "#") + ":~:text=" + directive;
}

async function checkFind(page, control, phrase, suffix) {
  await state(control, false);
  const href = leadTextFragmentHref(new URL(page.url()).hash, phrase, suffix);
  await control.panel.evaluate((panel, url) => {
    const trace = (event) => {
      if (event.isTrusted && event.target === panel) {
        panel.dataset.s4Match = "true";
        document.removeEventListener("beforematch", trace, true);
      }
    };
    document.addEventListener("beforematch", trace, true);
    const link = document.createElement("a");
    link.href = url;
    link.textContent = "Find the written passage";
    document.body.prepend(link);
  }, href);

  const link = page.getByRole("link", { name: "Find the written passage", exact: true });
  await link.click();
  await control.panel.and(page.locator('[data-s4-match="true"]')).waitFor({ state: "attached" });
  await state(control, true);
  await link.evaluate((element) => element.remove());
}

async function rest(page) {
  const probe = await page.evaluate(() =>
    window.__motionProbe.sample(document.body, undefined, { markedOnly: true }),
  );
  assert.ok(probe.settled && !probe.overflow);
  assert.deepEqual(
    probe.atRest,
    [],
    "Rendered motion elements must have opacity 1 and identity transform",
  );
}

async function checkPrint(page, control, content, open, fullHeight, artifact) {
  const { trigger, panel, id } = control;
  await trigger.scrollIntoViewIfNeeded();
  const started = await trigger.evaluate((button) => {
    const start = performance.now();
    button.click();
    return start;
  });
  const middle = await page.waitForFunction(
    ({ id, fullHeight }) => {
      const height = document.getElementById(id).getBoundingClientRect().height;
      return height > 0.5 && height < fullHeight - 0.5;
    },
    { id, fullHeight },
    { timeout: 1500 },
  );
  try {
    await page.emulateMedia({ media: "print" });
    const print = await panel.evaluate(
      (node, start) => ({
        elapsed: performance.now() - start,
        height: node.getBoundingClientRect().height,
        unclipped:
          node.scrollHeight <= node.clientHeight + 1 && getComputedStyle(node).maskImage === "none",
      }),
      started,
    );
    assert.ok(print.elapsed <= envelopeMs, "Print media must be active during the transition");
    assert.equal(await content.first().isVisible(), open);
    if (open) {
      assert.ok(print.height > 0);
      assert.ok(print.unclipped, "Print must show the full unmasked panel");
    } else {
      assert.equal(print.height, 0, "A closing panel must be absent in print");
    }
    await page.screenshot({ path: artifact });
    return { artifact, elapsedMs: print.elapsed };
  } finally {
    await page.emulateMedia({ media: "screen" });
    await middle.dispose();
  }
}

async function watchFirstPaint(page) {
  await page.addInitScript(
    (labels) => {
      const site = new URL(location.href).searchParams.get("s4Scene");
      const label = labels[site];
      if (!label) return;
      const observer = new MutationObserver(() => {
        const trigger = Array.from(
          document.querySelectorAll("main button[aria-controls][aria-expanded]"),
        ).find(
          (node) =>
            node.textContent.trim().replace(/\s+/gu, " ") === label && !node.closest("[hidden]"),
        );
        const panel = trigger && document.getElementById(trigger.getAttribute("aria-controls"));
        if (!panel) return;
        observer.disconnect();
        window.__s4FirstPaint = window.__motionProbe.sample(panel, undefined, { markedOnly: true });
      });
      observer.observe(document, { subtree: true, childList: true });
    },
    Object.fromEntries(
      scenes.map(({ site, label, nested }) => [site, nested ? "Show 1 more point" : label]),
    ),
  );
}

async function checkFirstPaint(page) {
  const probe = await page.evaluate(() => window.__s4FirstPaint);
  assert.ok(probe?.settled && !probe.overflow, "The reduced-motion first paint must be sampled");
  assert.equal(probe.state, "still");
  assert.equal(reducedState(probe), "still");
  assert.deepEqual(probe.atRest, []);
  return probe.frames;
}

async function checkAxis(page, control) {
  const mark = page
    .getByTestId("event-axis")
    .getByRole("button", { name: /^October refinancing,/u });
  await mark.click();
  await state(control, true);
  const row = control.panel.getByRole("listitem").filter({ hasText: axisTarget });
  assert.equal(await row.getAttribute("id"), await mark.getAttribute("aria-controls"));
  assert.equal(await row.evaluate((node) => document.activeElement === node), true);
}

function sceneUrl(endpoint, run, scene) {
  const pathname = scene.section ? "/report/" + encodeURIComponent(run) : fixturePath;
  const url = new URL(pathname, endpoint);
  url.searchParams.set("s4Scene", scene.site);
  if (scene.section) url.hash = scene.section;
  else url.searchParams.set("site", scene.site);
  return url;
}

async function loadScene(page, scene, url, theme) {
  await page.goto(url.href);
  await page.locator("html[data-theme=" + theme + "]").waitFor();
  if (!scene.section) {
    const link = page.locator('link[rel="stylesheet"][href^="/connected-assets/"]');
    assert.ok(
      await link.evaluate((node) => Boolean(node.sheet)),
      "The compiled fixture CSS must load",
    );
  }
}

async function checkNestedFind(page, scene, url, theme, outer, inner) {
  // Use the following cell's label as suffix context so only the full copy inside the inner
  // panel can satisfy this match.
  const findInner = (control) =>
    checkFind(
      page,
      control,
      "The maturity remains due in September.",
      "Evidence against this point",
    );
  await state(outer, true);
  await findInner(inner);
  await state(outer, true);
  assert.equal(await inner.panel.getByText(scene.text, { exact: true }).isVisible(), true);
  const diagnostics = await checkDiagnostics(page);
  await loadScene(page, scene, url, theme);
  const freshOuter = await disclosure(page, page.locator("main"), "Show 1 more point");
  const freshInner = await disclosure(page, freshOuter.panel, "Show more", true);
  await state(freshOuter, false);
  await findInner(freshInner);
  await state(freshOuter, true);
  assert.equal(await freshInner.panel.getByText(scene.text, { exact: true }).isVisible(), true);
  return { outerOpen: diagnostics, bothClosed: await checkDiagnostics(page) };
}

async function checkDiagnostics(page) {
  await rest(page);
  const diagnostics = await page.evaluate(() => window.__motionProbe.diagnostics);
  assert.deepEqual(diagnostics.csp, []);
  assert.equal(diagnostics.styleElementsAdded, 0);
  return diagnostics;
}

async function checkScene(
  page,
  scene,
  { endpoint, run, theme, width, reduced, artifacts, channel },
) {
  const url = sceneUrl(endpoint, run, scene);
  await loadScene(page, scene, url, theme);
  const main = page.locator("main");
  const scope = scene.region ? main.getByRole("region", { name: scene.region, exact: true }) : main;
  const outer = scene.nested && (await disclosure(page, scope, "Show 1 more point"));
  const target = await disclosure(page, outer ? outer.panel : scope, scene.label, Boolean(outer));
  await state(target, false);
  const content = scene.detail
    ? target.panel.locator("p").filter({ hasText: scene.detail })
    : target.panel.getByText(scene.text, { exact: true });
  assert.equal(await content.count(), 1);
  if (scene.lead) {
    const lead = scope.getByText(scene.lead, { exact: true });
    await lead.waitFor({ state: "visible" });
    assert.equal(await lead.count(), 1);
    assert.equal(await target.panel.getByText(scene.lead, { exact: true }).count(), 0);
  }
  const firstPaintFrames = reduced ? await checkFirstPaint(page) : undefined;
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
  if (outer) await checkToggle(outer, true, reduced);
  assert.equal(await target.trigger.locator('svg[aria-hidden="true"]').count(), 1);
  const opening = await checkToggle(target, true, reduced);
  if (scene.nested)
    assert.equal(
      await target.trigger
        .and(page.getByRole("button", { name: "Show less", exact: true }))
        .count(),
      1,
    );
  const closing = await checkToggle(target, false, reduced);
  if (scene.nested)
    assert.equal(
      await target.trigger
        .and(page.getByRole("button", { name: scene.label, exact: true }))
        .count(),
      1,
    );
  await checkFocus(page, target);

  let print;
  let find;
  if (theme === "light" && width === 1440) {
    if (!reduced) {
      const capture = (open) =>
        path.join(
          artifacts,
          [channel, "s4", scene.site, "print", open ? "open" : "closed"].join("-") + ".png",
        );
      print = [];
      for (const open of [true, false]) {
        print.push(await checkPrint(page, target, content, open, opening.height, capture(open)));
        await rest(page);
      }
    }
    if (outer) find = await checkNestedFind(page, scene, url, theme, outer, target);
    else if (["research", "security"].includes(scene.site))
      await checkFind(page, target, scene.text);
  }
  if (scene.site === "dates") await checkAxis(page, target);

  return {
    site: scene.site,
    theme,
    width,
    reduced,
    firstPaintFrames,
    opening,
    closing,
    print,
    find,
    ...(await checkDiagnostics(page)),
  };
}

// The connected proof supplies the published Northbridge run and a guarded context with
// motion-probe.mjs installed before navigation.
export async function checkMotionS4({ context, endpoint, run, artifacts, channel }) {
  assert.equal(envelopeMs, 200);
  const fixture = await buildFixture();
  const readings = [];
  for (const [theme, width] of [
    ["light", 1440],
    ["dim", 1440],
    ["dark", 1440],
    ["light", 1024],
  ]) {
    for (const reduced of [false, true]) {
      const page = await context.newPage();
      try {
        page.setDefaultTimeout(8000);
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
        await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
        if (reduced) await watchFirstPaint(page);
        await serveFixture(page, endpoint, fixture);
        for (const scene of scenes) {
          readings.push(
            await checkScene(page, scene, {
              endpoint,
              run,
              theme,
              width,
              reduced,
              artifacts,
              channel,
            }),
          );
        }
      } finally {
        await page.close();
      }
    }
  }
  return readings;
}
