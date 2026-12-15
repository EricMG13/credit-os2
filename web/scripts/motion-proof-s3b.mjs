import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";
import { ENVELOPE } from "../src/motion/tokens.ts";
import { reducedState } from "./motion-probe.mjs";

const envelopeMs = ENVELOPE.duration * 1000;

const record = "evidence/record";
const runRecordLabel = /^Show the run record\b/u;
const assumptionsPath = "/__s3b-assumptions-fixture";

async function buildAssumptionsFixture() {
  const web = path.resolve(import.meta.dirname, "..");
  const dist = path.join(web, "dist");
  const [source, built] = await Promise.all([
    readFile(path.join(web, "connected.html"), "utf8"),
    readFile(path.join(dist, "connected.html"), "utf8"),
  ]);
  const csp = source.match(/http-equiv="Content-Security-Policy"\s+content="([^"]+)"/u)?.[1];
  const css = built.match(/\bhref="\.\/(connected-assets\/[^"/]+\.css)"/u)?.[1];
  assert.ok(csp && css, "The fixture requires the connected CSP and built product stylesheet");
  const stylesheet = await readFile(path.join(dist, css));

  // Use Vite's installed esbuild, as in the S1 browser fixture. The connected build owns the CSS.
  const { build } = createRequire(import.meta.resolve("vite"))("esbuild");
  const { outputFiles } = await build({
    stdin: {
      loader: "tsx",
      resolveDir: web,
      contents: `
        import { createRoot } from "react-dom/client";
        import { MotionRoot } from "@/motion/MotionRoot";
        import { AssumptionsByCase } from "@/pages/connected/report/ForecastAssumptions";

        const forecastDocument = {
          currency: "USD",
          scale: 1,
          years: [{ year: 2027, start: "2027-01-01", end: "2027-12-31" }],
          base_drivers: {
            revenue_growth: {
              values: ["0.05"],
              rationale: "Existing customer contracts support the base case.",
              limitation: "Contract renewals are uncertain.",
            },
          },
          downside_drivers: {
            revenue_growth: {
              values: ["0.02"],
              rationale: "The downside assumes slower customer renewals.",
              limitation: "The timing of renewals is unknown.",
            },
          },
        };

        createRoot(document.getElementById("root")).render(
          <MotionRoot>
            <div className="cs-root block" data-density="comfortable">
              <main className="cs-main">
                <AssumptionsByCase document={forecastDocument} />
              </main>
            </div>
          </MotionRoot>,
        );
      `,
    },
    alias: { "@": path.join(web, "src") },
    bundle: true,
    format: "iife",
    jsx: "automatic",
    define: { "process.env.NODE_ENV": '"production"' },
    loader: { ".css": "empty" },
    write: false,
  });
  const scriptPath = `${assumptionsPath}.js`;
  const cssPath = `/${css}`;
  const html = source
    .replace('src="./', 'src="/')
    .replace(
      '<script type="module" src="/src/connected-main.tsx"></script>',
      `<script defer src="${scriptPath}"></script>`,
    )
    .replace("</head>", `<link rel="stylesheet" href="${cssPath}" /></head>`);
  return { csp, html, scriptPath, script: outputFiles[0].text, cssPath, stylesheet };
}

async function serveAssumptionsFixture(page, endpoint, fixture) {
  const { origin } = new URL(endpoint);
  await page.route(
    (url) => url.origin === origin && url.pathname === assumptionsPath,
    (route) =>
      route.fulfill({
        contentType: "text/html",
        headers: { "Content-Security-Policy": fixture.csp },
        body: fixture.html,
      }),
  );
  await page.route(new URL(fixture.scriptPath, endpoint).href, (route) =>
    route.fulfill({ contentType: "text/javascript", body: fixture.script }),
  );
  await page.route(new URL(fixture.cssPath, endpoint).href, (route) =>
    route.fulfill({ contentType: "text/css", body: fixture.stylesheet }),
  );
}

async function proofScenes(context, endpoint, run) {
  // Use the same retained Northbridge check as connected-proof. The publication is the input,
  // so the test does not infer the expected status from the disclosure it is checking.
  const url = new URL("/connected/snapshot", endpoint);
  url.searchParams.set("run", run);
  const response = await context.request.get(url.href, { maxRedirects: 0 });
  assert.ok(response.ok(), "Northbridge snapshot must be available");
  const { workspace } = await response.json();
  const current = Object.values(workspace.runs).find(({ folder }) => folder === run);
  assert.ok(current, "Northbridge proof run must be published");
  const checks = current.evidence.scriptChecks?.find(({ module }) => module === "CP-2E");
  const rateCheck = checks?.outcomes.find(({ figure }) => figure === "Unhedged floating-rate debt");
  assert.ok(rateCheck, "Northbridge must retain the CP-2E floating-rate debt check");
  const filingHash = current.evidence.record.hashes.find(
    ({ name }) => name === "northbridge-filing.txt",
  );
  assert.ok(filingHash?.sha256, "Northbridge must retain the filing SHA-256 hash");

  return [
    {
      name: "run-record",
      section: record,
      label: runRecordLabel,
      text: "Run record",
      findText: "Approved summary limits",
    },
    {
      name: "file-hashes",
      section: record,
      label: /^Recorded file hashes$/u,
      text: filingHash.sha256,
      findText: filingHash.sha256,
      inRunRecord: true,
    },
    {
      name: "module-records",
      section: record,
      label: /^Financial foundation\b/u,
      text: "Synthetic adapter responses",
      inRunRecord: true,
    },
    {
      name: "script-checks",
      section: "evidence/checks/CP-2E",
      label: new RegExp("^" + RegExp.escape(rateCheck.status) + " · [1-9]\\d*\\b", "u"),
      text: [rateCheck.register, rateCheck.figure].filter(Boolean).join(" · "),
      initiallyOpen: true,
    },
    {
      name: "history-modules",
      section: "history",
      label: /^\d+ modules? run$/u,
      text: /(?:^|, )Financial foundation(?:,|$)/u,
      currentRunOnly: true,
    },
    {
      name: "forecast-assumptions",
      section: "forecast",
      fixturePath: assumptionsPath,
      label: /^Recorded drivers, rationale and limitations$/u,
      text: "Recorded forecast drivers",
      marker: "Values are the module's recorded fractions (0.05 is 5%) or amounts, as recorded.",
    },
  ];
}

async function sampleHeight(trigger, id) {
  return trigger.evaluate(async (button, panelId) => {
    const panel = document.getElementById(panelId);
    const root = panel;
    const { sample } = window.__motionProbe;
    const priorState = root.getAttribute("data-scene-state");
    root.dataset.sceneState = button.getAttribute("aria-expanded");
    const frames = [];
    const before = panel.getBoundingClientRect().height;
    const initialStyleHeight = panel.style.height;
    let frame;
    const start = () => {
      const started = performance.now();
      const read = () => {
        root.dataset.sceneState = button.getAttribute("aria-expanded");
        frames.push({
          time: performance.now() - started,
          height: panel.getBoundingClientRect().height,
          styleHeight: panel.style.height,
        });
        if (frames.length < 45) frame = requestAnimationFrame(read);
      };
      frame = requestAnimationFrame(read);
    };
    button.addEventListener("click", start, { once: true });
    try {
      const result = await sample(root, button, { markedOnly: true });
      return {
        result,
        frames,
        before,
        after: panel.getBoundingClientRect().height,
        initialStyleHeight,
      };
    } finally {
      button.removeEventListener("click", start);
      cancelAnimationFrame(frame);
      if (priorState === null) root.removeAttribute("data-scene-state");
      else root.setAttribute("data-scene-state", priorState);
    }
  }, id);
}

export function assertReportHeightEnvelope(frames, before, after, initialStyleHeight) {
  const intermediate = frames.filter(
    ({ height }) =>
      height > Math.min(before, after) + 0.5 && height < Math.max(before, after) - 0.5,
  );
  assert.ok(intermediate.length >= 2, "Height must ease through intermediate values");
  const gaps = frames
    .slice(1)
    .map(({ time }, index) => time - frames[index].time)
    .sort((a, b) => a - b);
  const frameInterval = gaps[Math.floor(gaps.length / 2)];
  const startIdx = frames.findIndex(({ height, styleHeight }) => {
    if (Math.abs(height - before) > 0.02) return true;
    const parsedStyle = Number.parseFloat(styleHeight);
    return (
      styleHeight !== initialStyleHeight &&
      Number.isFinite(parsedStyle) &&
      Math.abs(parsedStyle - before) > 0.001
    );
  });
  const start = startIdx >= 0 ? frames[startIdx] : undefined;
  const lastMoving = frames.findLastIndex(({ height }) => Math.abs(height - after) > 0.02);
  const finish = lastMoving >= 0 ? frames[lastMoving + 1] : undefined;
  const duration = start && finish ? finish.time - start.time : undefined;
  assert.ok(
    start &&
      finish &&
      lastMoving >= startIdx &&
      Math.abs(duration - envelopeMs) <= 3 * frameInterval,
    `Height must ease over the 200 ms envelope (got ${duration === undefined ? "missing" : duration.toFixed(1)} ms)`,
  );
}

async function panelFor(page, trigger, message) {
  const id = await trigger.getAttribute("aria-controls");
  assert.ok(id, message);
  return { id, panel: page.locator("[id=" + JSON.stringify(id) + "]") };
}

async function assertDisclosureState(trigger, panel, open) {
  assert.equal(await trigger.getAttribute("aria-expanded"), String(open));
  assert.equal(await panel.getAttribute("hidden"), open ? null : "until-found");
}

async function checkToggle(trigger, panel, id, open, reduced) {
  const { result, frames, before, after, initialStyleHeight } = await sampleHeight(trigger, id);
  await assertDisclosureState(trigger, panel, open);
  assert.ok(
    result.settled && !result.overflow,
    "The disclosure probe must finish within its bounds",
  );
  assert.deepEqual(result.atRest, []);
  assert.ok(
    await panel.evaluate(
      (node) => node.matches("[data-motion]") || node.querySelector("[data-motion]") !== null,
    ),
    "Disclosure animation must be marked for the probe and print",
  );
  assert.ok(open ? after > before : after < before, "The panel must change height");
  if (reduced) {
    assert.equal(
      reducedState(result),
      "still",
      "Reduced motion must be still from the first committed frame",
    );
    assert.ok(
      frames.every(({ height }) => height === after),
      "Reduced height changes in one frame",
    );
  } else {
    assertReportHeightEnvelope(frames, before, after, initialStyleHeight);
  }
  return result.frames;
}

async function checkFocus(page, trigger, panel) {
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
  });
  await page.keyboard.press("Tab");
  await trigger.evaluate((button) => {
    button.scrollIntoView({ block: "center" });
    button.focus({ preventScroll: true });
  });
  const ring = await trigger.evaluate((button) => {
    const { outlineStyle, outlineWidth, outlineOffset } = getComputedStyle(button);
    const padding = Math.max(0, parseFloat(outlineWidth) + parseFloat(outlineOffset));
    const rect = button.getBoundingClientRect();
    for (let parent = button.parentElement; parent; parent = parent.parentElement) {
      const { overflowX, overflowY } = getComputedStyle(parent);
      const bounds = parent.getBoundingClientRect();
      if (
        (overflowX !== "visible" &&
          (rect.left - padding < bounds.left || rect.right + padding > bounds.right)) ||
        (overflowY !== "visible" &&
          (rect.top - padding < bounds.top || rect.bottom + padding > bounds.bottom))
      )
        return false;
    }
    return (
      button.matches(":focus-visible") && outlineStyle !== "none" && parseFloat(outlineWidth) > 0
    );
  });
  assert.equal(ring, true, "Keyboard focus outline must be visible and unclipped");
  await page.keyboard.press("Tab");
  assert.equal(await panel.evaluate((node) => node.contains(document.activeElement)), false);
}

async function checkPrint(page, trigger, panel, text, capture) {
  const content = panel.getByText(text, { exact: true }).first();
  const height = () => panel.evaluate((node) => node.getBoundingClientRect().height);
  const print = async (open, expectedHeight, startedAt) => {
    await page.emulateMedia({ media: "print" });
    try {
      if (startedAt !== undefined) {
        const elapsed = await page.evaluate((start) => performance.now() - start, startedAt);
        assert.ok(
          elapsed <= envelopeMs,
          "Print media must be set within the running height transition",
        );
      }
      assert.equal(await content.isVisible(), open);
      const renderedHeight = await height();
      if (open) {
        assert.ok(
          await panel.evaluate((node) => node.scrollHeight <= node.clientHeight + 1),
          "Print must show the full height of the panel contents",
        );
        if (expectedHeight !== undefined)
          assert.ok(
            Math.abs(renderedHeight - expectedHeight) <= 1,
            "Print clipped the opening panel",
          );
      } else {
        assert.equal(renderedHeight, 0, "Print drew the closing panel");
      }
      if (startedAt !== undefined) {
        // A full-page capture resizes the viewport (at times to 1x1), crossing the report's
        // width breakpoints mid-check; capture the viewport with the panel centred instead.
        await panel.evaluate((node) => node.scrollIntoView({ block: "center" }));
        await page.screenshot({ path: capture(open) });
      }
      return renderedHeight;
    } finally {
      await page.emulateMedia({ media: "screen" });
    }
  };
  if ((await trigger.getAttribute("aria-expanded")) === "false") await trigger.click();
  await page.evaluate(() =>
    window.__motionProbe.sample(document.body, undefined, { markedOnly: true }),
  );
  const openHeight = await print(true);
  const screenHeight = await height();
  const id = await trigger.getAttribute("aria-controls");
  for (const open of [false, true]) {
    await trigger.evaluate((button) => {
      window.__s3bPrintStart = 0;
      button.addEventListener(
        "click",
        () => {
          window.__s3bPrintStart = performance.now();
        },
        { once: true },
      );
    });
    await trigger.click();
    const started = await page
      .waitForFunction(
        ({ id, screenHeight }) => {
          const height = document.getElementById(id).getBoundingClientRect().height;
          return height > 0.5 && height < screenHeight - 0.5 && window.__s3bPrintStart;
        },
        { id, screenHeight },
        { timeout: 1500 },
      )
      .then(async (handle) => {
        const time = await handle.jsonValue();
        await handle.dispose();
        return time;
      });
    await print(open, openHeight, started);
    await page.evaluate(() =>
      window.__motionProbe.sample(document.body, undefined, { markedOnly: true }),
    );
    await print(open);
  }
  await checkToggle(trigger, panel, id, false, false);
}

async function checkFind(page, trigger, panel, phrase) {
  // A trusted text-fragment navigation uses Chromium's hidden-until-found search/reveal path.
  // A synthetic beforematch event would pass even if CSS prevented the browser finding the text.
  assert.equal(await panel.getAttribute("hidden"), "until-found");
  await panel.evaluate((node) => {
    delete node.dataset.s3bFound;
    node.addEventListener(
      "beforematch",
      (event) => {
        if (event.isTrusted && event.target === node) node.dataset.s3bFound = "true";
      },
      { once: true },
    );
  });
  await page.evaluate((phrase) => {
    const link = document.createElement("a");
    link.href = `${location.hash}:~:text=${encodeURIComponent(phrase).replaceAll("-", "%2D")}`;
    link.textContent = "Find the recorded text";
    document.body.prepend(link);
  }, phrase);
  const link = page.getByRole("link", { name: "Find the recorded text", exact: true });
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
  });
  await link.click();
  await page.waitForFunction(
    (id) => document.getElementById(id)?.dataset.s3bFound === "true",
    await trigger.getAttribute("aria-controls"),
    { timeout: 5000 },
  );
  await trigger.and(page.locator('[aria-expanded="true"]')).waitFor();
  assert.equal(await trigger.getAttribute("aria-expanded"), "true");
  await link.evaluate((element) => element.remove());
}

async function checkForcedColors(page, trigger, panel) {
  await page.emulateMedia({ forcedColors: "active" });
  try {
    await checkFocus(page, trigger, panel);
    await trigger.focus();
    const ratios = await trigger.evaluate((button) => {
      // Resolve system colours in the active palette and composite transparent backgrounds.
      const canvas = document
        .createElement("canvas")
        .getContext("2d", { willReadFrequently: true });
      function rgba(fill) {
        canvas.clearRect(0, 0, 1, 1);
        canvas.fillStyle = fill;
        canvas.fillRect(0, 0, 1, 1);
        return canvas.getImageData(0, 0, 1, 1).data;
      }
      function background(element) {
        const layers = [];
        for (let node = element; node; node = node.parentElement) {
          layers.push(rgba(getComputedStyle(node).backgroundColor));
          if (layers.at(-1)[3] === 255) break;
        }
        let color = Array.from(rgba("Canvas").subarray(0, 3));
        for (const layer of layers.reverse()) {
          const opacity = layer[3] / 255;
          color = color.map((channel, index) => layer[index] * opacity + channel * (1 - opacity));
        }
        return color;
      }
      function luminance([r, g, b]) {
        const [red, green, blue] = [r, g, b].map((channel) => {
          const srgb = channel / 255;
          return srgb <= 0.04045 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
      }
      function contrast(foreground, behind) {
        const front = rgba(foreground);
        const opacity = front[3] / 255;
        const a = luminance(
          behind.map((channel, index) => front[index] * opacity + channel * (1 - opacity)),
        );
        const b = luminance(behind);
        return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      }
      const { color, outlineColor } = getComputedStyle(button);
      return {
        text: contrast(color, background(button)),
        focus: contrast(outlineColor, background(button.parentElement)),
      };
    });
    assert.ok(ratios.text >= 3, "Forced-colour trigger text must have at least 3:1 contrast");
    assert.ok(ratios.focus >= 3, "Forced-colour focus outline must have at least 3:1 contrast");
    return ratios;
  } finally {
    await page.emulateMedia({ forcedColors: "none" });
  }
}

async function watchFirstPaint(page, scene) {
  await page.addInitScript(
    ({ name, source, flags, currentRunOnly, marker }) => {
      if (new URL(location.href).searchParams.get("s3b") !== name) return;
      const label = new RegExp(source, flags);
      const observer = new MutationObserver(() => {
        const trigger = Array.from(document.querySelectorAll("main button[aria-controls]")).find(
          (button) =>
            !button.closest("[hidden], details:not([open])") &&
            label.test(button.textContent.trim().replace(/\s+/gu, " ")) &&
            (!marker ||
              button
                .closest('section[aria-label="Assumptions by case"]')
                ?.textContent.includes(marker)) &&
            (!currentRunOnly ||
              Array.from(button.closest("li")?.querySelectorAll("span") ?? []).some(
                (span) => span.textContent === "This run",
              )),
        );
        const panel = trigger && document.getElementById(trigger.getAttribute("aria-controls"));
        if (!panel) return;
        observer.disconnect();
        window.__s3bFirstPaint = window.__motionProbe.sample(panel, undefined, {
          markedOnly: true,
        });
      });
      observer.observe(document, {
        subtree: true,
        childList: true,
        attributes: true,
        attributeFilter: ["hidden", "open"],
      });
    },
    {
      name: scene.name,
      source: scene.label.source,
      flags: scene.label.flags,
      currentRunOnly: scene.currentRunOnly,
      marker: scene.marker,
    },
  );
}

async function waitForRunRecordReady(page, scope) {
  await page.evaluate(() => document.fonts.ready);
  await scope
    .getByText("Loading the approved summary limits…", { exact: true })
    .waitFor({ state: "detached" });
}

async function assertCleanDiagnostics(page) {
  const { csp, styleElementsAdded } = await page.evaluate(() => window.__motionProbe.diagnostics);
  assert.deepEqual(csp, []);
  assert.equal(styleElementsAdded, 0);
  return { csp, styleElementsAdded };
}

async function checkScenarioA(page, scene, trigger, panel) {
  let outerTrigger;
  let outerPanel;
  if (scene.inRunRecord) {
    outerTrigger = page.locator("main").getByRole("button", { name: runRecordLabel });
    ({ panel: outerPanel } = await panelFor(
      page,
      outerTrigger,
      "Run record must control its mounted panel",
    ));
    assert.equal(await outerTrigger.getAttribute("aria-expanded"), "true");
  }
  await checkFind(page, trigger, panel, scene.findText);
  if (scene.inRunRecord) {
    await assertDisclosureState(outerTrigger, outerPanel, true);
  }
}

async function checkScenarioB(page, scene, url, theme) {
  await assertCleanDiagnostics(page);
  const nestedUrl = new URL(url.href);
  nestedUrl.searchParams.set("s3b", `${scene.name}-nested`);
  await page.goto(nestedUrl.href);
  await page.locator("html[data-theme=" + theme + "]").waitFor();
  const main = page.locator("main");
  const outer = main.getByRole("button", { name: runRecordLabel });
  await outer.waitFor();
  await waitForRunRecordReady(page, main);
  const { panel: outerPanel } = await panelFor(
    page,
    outer,
    "Run record must control its mounted panel",
  );
  const nestedTrigger = main.getByRole("button", { name: scene.label, includeHidden: true });
  const { panel: nestedPanel } = await panelFor(
    page,
    nestedTrigger,
    scene.name + ": disclosure button must control its panel",
  );
  await assertDisclosureState(outer, outerPanel, false);
  await assertDisclosureState(nestedTrigger, nestedPanel, false);
  await checkFind(page, nestedTrigger, nestedPanel, scene.findText);
  await assertDisclosureState(outer, outerPanel, true);
  await assertDisclosureState(nestedTrigger, nestedPanel, true);
}

async function sceneScope(page, scene) {
  const main = page.locator("main");
  if (scene.marker) {
    // S3a's ForecastPlanningGrid has the same trigger label. Require the S3b tile's
    // own copy so the browser proof cannot pass by exercising the S3a disclosure.
    const tiles = main.getByRole("region", { name: "Assumptions by case", exact: true });
    await tiles.first().waitFor();
    const scope = tiles.filter({ has: page.getByText(scene.marker, { exact: true }) });
    assert.equal(
      await scope.count(),
      1,
      "D646: the assumptions fixture must render S3b's AssumptionsByCase with recorded drivers",
    );
    return scope;
  }
  if (scene.inRunRecord) {
    const outer = main.getByRole("button", { name: runRecordLabel });
    await outer.waitFor();
    const { id } = await panelFor(page, outer, "Run record must control its mounted panel");
    if ((await outer.getAttribute("aria-expanded")) === "false") await outer.click();
    const scope = main.locator("[id=" + JSON.stringify(id) + "]");
    await scope.getByRole("heading", { name: "Run record", exact: true }).waitFor();
    await waitForRunRecordReady(page, scope);
    await scope
      .getByRole("definition")
      .filter({ hasText: /^Synthetic test$/u })
      .waitFor();
    await page.evaluate(() =>
      window.__motionProbe.sample(document.body, undefined, { markedOnly: true }),
    );
    if (scene.name === "module-records")
      return scope.getByRole("heading", { name: "Module records", exact: true }).locator("..");
    return scope;
  }
  if (scene.currentRunOnly) {
    return main
      .getByRole("list", { name: "Runs, newest first" })
      .getByRole("listitem")
      .filter({ has: page.getByText("This run", { exact: true }) });
  }
  if (scene.name === "run-record") {
    await main.getByRole("button", { name: runRecordLabel }).waitFor();
    await waitForRunRecordReady(page, main);
  }
  return main;
}

async function checkScene(
  page,
  scene,
  { endpoint, run, theme, width, reduced, artifacts, channel },
) {
  if (reduced) await watchFirstPaint(page, scene);
  const url = new URL(scene.fixturePath ?? `/report/${encodeURIComponent(run)}`, endpoint);
  url.searchParams.set("s3b", scene.name);
  if (!scene.fixturePath) url.hash = scene.section;
  await page.goto(url.href);
  await page.locator("html[data-theme=" + theme + "]").waitFor();
  if (scene.fixturePath) {
    const css = page.locator('link[rel="stylesheet"][href^="/connected-assets/"]');
    assert.ok(await css.evaluate((link) => Boolean(link.sheet)), "The built stylesheet must load");
  }
  const scope = await sceneScope(page, scene);
  await scope.getByText(scene.label, { exact: true }).first().waitFor();
  const trigger = scope.getByRole("button", { name: scene.label });
  assert.equal(
    await trigger.count(),
    1,
    "D646 " + scene.name + ": native summary must become a button",
  );
  assert.equal(await trigger.evaluate((element) => element.tagName), "BUTTON");
  const { id, panel } = await panelFor(
    page,
    trigger,
    scene.name + ": disclosure button must control its panel",
  );
  const open = Boolean(scene.initiallyOpen);
  await assertDisclosureState(trigger, panel, open);
  if (reduced) {
    await page.waitForFunction(() => Boolean(window.__s3bFirstPaint));
    const initial = await page.evaluate(() => window.__s3bFirstPaint);
    assert.ok(initial?.settled && !initial.overflow, scene.name + ": first paint must be sampled");
    assert.deepEqual(initial.changed, {}, scene.name + ": reduced motion changed after mount");
    assert.equal(reducedState(initial), "still");
    assert.deepEqual(initial.atRest, []);
  }

  const frames = await checkToggle(trigger, panel, id, !open, reduced);
  await checkToggle(trigger, panel, id, open, reduced);
  if (open) await checkToggle(trigger, panel, id, false, reduced);
  await checkFocus(page, trigger, panel);
  let forcedColors;
  if (theme === "light" && width === 1440) {
    if (scene.findText) await checkScenarioA(page, scene, trigger, panel);
    if (!reduced) {
      await checkPrint(page, trigger, panel, scene.text, (open) =>
        path.join(
          artifacts,
          [channel, "s3b", theme, width, scene.name, "print", open ? "open" : "closed"].join("-") +
            ".png",
        ),
      );
      forcedColors = await checkForcedColors(page, trigger, panel);
    }
    if (scene.inRunRecord && scene.findText) {
      await checkScenarioB(page, scene, url, theme);
    }
  }

  const { csp, styleElementsAdded } = await assertCleanDiagnostics(page);
  return {
    section: scene.section,
    scene: scene.name,
    ...(scene.fixturePath ? { fixture: scene.fixturePath } : {}),
    theme,
    width,
    reduced,
    frames,
    csp: csp.length,
    styleElementsAdded,
    forcedColors,
  };
}

// Invoke from connected-proof once the Northbridge report is published and the offline guard is on.
export async function checkMotionS3b({ context, endpoint, run, artifacts, channel }) {
  const readings = [];
  assert.equal(envelopeMs, 200);
  const scenes = await proofScenes(context, endpoint, run);
  const fixture = await buildAssumptionsFixture();
  for (const [theme, width, reduced] of [
    ["light", 1440, false],
    ["dim", 1440, false],
    ["dark", 1440, false],
    ["light", 1024, false],
    ["light", 1440, true],
  ]) {
    const page = await context.newPage();
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
      await page.addInitScript((theme) => localStorage.setItem("credit-os:theme", theme), theme);
      await serveAssumptionsFixture(page, endpoint, fixture);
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
  return readings;
}
