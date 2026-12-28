import assert from "node:assert/strict";
import { mkdtemp, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { build } from "vite";
import { ENVELOPE, SPRING } from "../src/motion/tokens.ts";
import { animationCounts, installProbe, motionState, reducedState } from "./motion-probe.mjs";

const web = path.resolve(import.meta.dirname, "..");
const themes = [
  ["light", 1440],
  ["dim", 1440],
  ["dark", 1440],
  ["light", 1024],
];
const continuation = "Earnings view, continued";
const passage = "Liquidity covers the next maturity.";
const signalGroup = "#/signal/main/group/1";
const headline = "Corvane Packaging to close two plants as volumes fall";
const dialogSelector = '[role="dialog"]';

function installPageProbe(page) {
  return page.addInitScript(
    "(" + installProbe + ")(" + animationCounts + ", " + motionState + ");",
  );
}

export function frameCapForRate(rate = 1) {
  if (!Number.isFinite(rate) || rate <= 0) {
    throw new RangeError(`Expected positive playback rate, got ${String(rate)}`);
  }
  return Math.ceil(90 / rate);
}

export function setOverlayPlaybackRate(overlay, rate) {
  let count = 0;
  if (!overlay) return count;
  for (const animation of document.getAnimations()) {
    const target = animation.effect?.target;
    if (!target || (target !== overlay && !overlay.contains(target))) continue;
    if (animation.playState !== "running") continue;
    if (animation.updatePlaybackRate) animation.updatePlaybackRate(rate);
    else animation.playbackRate = rate;
    count += 1;
  }
  return count;
}

async function ensureOverlayPlaybackRate(page) {
  const installed = await page.evaluate(
    () => typeof window.__s7aSetOverlayPlaybackRate === "function",
  );
  if (!installed) {
    await page.evaluate(
      "window.__s7aSetOverlayPlaybackRate = (" + setOverlayPlaybackRate + "); undefined;",
    );
  }
}

async function diagnostics(page) {
  const result = await page.evaluate(() => window.__motionProbe.diagnostics);
  assert.deepEqual(result, { csp: [], styleElementsAdded: 0 });
  return result;
}

async function focusIs(page, handle) {
  const result = await page.waitForFunction(
    (element) => document.activeElement === element,
    handle,
  );
  await result.dispose();
}

async function shield(page, background) {
  return page.evaluate(
    (element) => ({
      overflow: document.documentElement.style.overflow,
      hidden: Boolean(element.closest('[inert], [aria-hidden="true"]')),
    }),
    background,
  );
}

async function settled(page, dialog) {
  await dialog.waitFor();
  await page.evaluate(() => document.fonts.ready);
  await dialog.locator("xpath=../self::*[not(@data-entering)]").waitFor();
  const resting = await dialog.evaluate((node) => {
    const overlay = node.parentElement.parentElement;
    const marked = [overlay, ...overlay.querySelectorAll("[data-motion]")];
    return marked
      .filter((element) => element.matches("[data-motion]") && !element.closest("[hidden],[inert]"))
      .every((element) => {
        const style = getComputedStyle(element);
        return (
          style.opacity === "1" &&
          new DOMMatrixReadOnly(style.transform === "none" ? "" : style.transform).isIdentity
        );
      });
  });
  assert.ok(resting, "The open drawer rests at full opacity and an identity transform");
}

async function backdropPress(page, dialog) {
  const point = await dialog.evaluate((node) => {
    const modal = node.parentElement;
    const overlay = modal.parentElement;
    const panel = modal.getBoundingClientRect();
    const back = overlay.getBoundingClientRect();
    const x =
      panel.left - back.left > back.right - panel.right
        ? (panel.left + back.left) / 2
        : (panel.right + back.right) / 2;
    const y = back.top + back.height / 2;
    return { x, y, backdrop: document.elementFromPoint(x, y) === overlay };
  });
  assert.ok(point.backdrop, "The outside press must hit the real backdrop");
  await page.mouse.click(point.x, point.y);
}

// The slowdown is done in the page: CDP Animation.setPlaybackRate did not reach these CSS
// animations in headless Chromium (measured: getAnimations() kept playbackRate 1 and real time).
async function armExit(dialog, rate = 1) {
  await ensureOverlayPlaybackRate(dialog.page());
  const frameCap = frameCapForRate(rate);
  await dialog.evaluate(
    (node, { rate, frameCap }) => {
      const modal = node.parentElement;
      const overlay = modal.parentElement;
      const start = node.getBoundingClientRect().x;
      const frames = [];
      let slowed = false;
      const committed = () =>
        !node.isConnected ||
        overlay.hasAttribute("data-exiting") ||
        modal.hasAttribute("data-exiting");
      overlay.dataset.sceneState = "open";
      window.s7aExit = window.__motionProbe
        .sample(overlay, {
          click() {
            const began = performance.now();
            const capture = (time) => {
              if (!committed()) {
                if (performance.now() - began < 2500) requestAnimationFrame(capture);
                return;
              }
              if (!slowed) {
                slowed = true;
                // Only animations running at the first committed frame are slowed; none are
                // expected to start later in the same exit.
                if (rate !== 1) window.__s7aSetOverlayPlaybackRate(overlay, rate);
              }
              overlay.dataset.sceneState = "closed";
              const connected = node.isConnected;
              frames.push({
                time,
                x: connected ? node.getBoundingClientRect().x : null,
                cssSlide: connected && modal.classList.contains("animate-out"),
                framed: document.documentElement.dataset.csDrawer === "true",
                rate: (() => {
                  // The common rate of every running animation on the modal, null if they differ.
                  const rates = document
                    .getAnimations()
                    .filter(
                      (animation) =>
                        animation.playState === "running" && animation.effect?.target === modal,
                    )
                    .map((animation) => animation.playbackRate);
                  return rates.length > 0 && rates.every((value) => value === rates[0])
                    ? rates[0]
                    : null;
                })(),
              });
              if (connected && frames.length < frameCap && performance.now() - began < 2500)
                requestAnimationFrame(capture);
            };
            requestAnimationFrame(capture);
          },
        })
        .then(
          (probe) => ({ probe, frames, start }),
          (error) => ({ error: String(error) }),
        );
    },
    { rate, frameCap },
  );
}

export function assertTravel({ probe, frames, start }, reduced, name, rate = 1) {
  assert.ok(
    probe?.settled && !probe.overflow,
    name + " frame sample did not settle within its bounds",
  );
  const travel = frames.filter(({ x }) => x !== null && Math.abs(x - start) > 1);
  assert.equal(frames.at(-1)?.x, null, name + " never left the DOM");
  if (reduced) {
    assert.equal(
      reducedState(probe),
      "still",
      name + " moves after the first reduced-motion frame",
    );
    assert.equal(travel.length, 0, name + " has horizontal travel under reduce");
    assert.equal(
      frames[0]?.x,
      null,
      name + " must close by the first committed frame under reduce",
    );
    return;
  }
  assert.equal(probe.state, "moved", name + " exit was not detected by the probe");
  assert.ok(
    new Set(travel.map(({ x }) => Math.round(x))).size >= 2,
    name + " needs multiple horizontal positions before unmount",
  );
  assert.ok(
    travel.every(({ x }) => x > start),
    name + " must leave through the right edge",
  );
  const intervals = frames
    .slice(1)
    .map(({ time }, index) => time - frames[index].time)
    .sort((a, b) => a - b);
  const frame = intervals[Math.floor(intervals.length / 2)];
  const firstMoved = frames.findIndex(({ x }) => x !== null && Math.abs(x - start) > 1);
  const motionStart = Math.max(0, firstMoved - 1);
  const startup = frames[motionStart].time - frames[0].time;
  assert.ok(startup <= 4 * frame, name + " exit startup took " + startup + " ms");
  if (rate !== 1) {
    assert.ok(
      travel.every(({ cssSlide }) => cssSlide),
      name + " slowed exit must be the CSS slide",
    );
    // updatePlaybackRate() is asynchronous, so frame 0 can still report rate 1 before the
    // compositor commits the slowed rate. Require the slowed phase to cover at least half of
    // travel so an exit cannot travel mostly at 1x and drop to `rate` only near the end.
    const firstSlowed = frames.findIndex(({ rate: applied }) => applied === rate);
    assert.ok(firstSlowed >= 0, name + " exit was not slowed");
    const afterSlowed = frames.slice(firstSlowed);
    const lastSlowed = afterSlowed.findLastIndex(({ rate: applied }) => applied === rate);
    // Heuristic rather than an exact per-frame invariant: at most one trailing connected frame may
    // report `rate: null` while React unmounts after the CSS animation reaches `finished`.
    assert.ok(
      afterSlowed.slice(0, lastSlowed + 1).every(({ rate: applied }) => applied === rate) &&
        afterSlowed.slice(lastSlowed + 1).every(({ rate: applied }) => applied === null) &&
        afterSlowed.slice(lastSlowed + 1).filter(({ x }) => x !== null).length <= 1,
      name + " exit rate did not stay at " + rate,
    );
    const slowedTravel = afterSlowed
      .slice(0, lastSlowed + 1)
      .filter(({ x }) => x !== null && Math.abs(x - start) > 1);
    assert.ok(
      slowedTravel.length * 2 >= travel.length,
      name + " exit slowed too late (" + slowedTravel.length + "/" + travel.length + " frames)",
    );
  }
  const limit =
    (travel.some(({ cssSlide }) => cssSlide) ? ENVELOPE.duration / rate : SPRING.duration) * 1000;
  const elapsed = frames.at(-1).time - frames[motionStart].time;
  assert.ok(elapsed <= limit + 2 * frame, name + " exit took " + elapsed + " ms");
}

async function printClosed(page, artifact) {
  await page.emulateMedia({ media: "print" });
  try {
    assert.equal(await page.locator(dialogSelector).count(), 0);
    if (artifact) await page.screenshot({ path: artifact });
  } finally {
    await page.emulateMedia({ media: "screen" });
  }
}

/**
 * Print while a drawer is leaving. The print rule draws a leaving element with `display: none`,
 * which cancels its exit animation; the drawer must be undrawn in print and must still leave the
 * DOM once the page is back on screen. The exit is slowed tenfold so print lands inside it.
 */
export async function checkDrawerPrintMidExit(page, dialog, artifact) {
  await settled(page, dialog);
  await ensureOverlayPlaybackRate(page);
  const original = await dialog.elementHandle();
  try {
    await page.keyboard.press("Escape");
    await page.waitForFunction(
      (node) => node.isConnected && node.closest("[data-exiting]") !== null,
      original,
    );
    let hasPrimaryError = false;
    try {
      // Slowed in the page, as armExit does: CDP Animation.setPlaybackRate does not reach these
      // CSS animations. At 0.1 the exit outlasts the print check below.
      const count = await original.evaluate((node) => {
        return window.__s7aSetOverlayPlaybackRate(node.closest('[data-motion="leaving"]'), 0.1);
      });
      assert.ok(count > 0, "Expected running exit animations on the leaving overlay");
      await page.emulateMedia({ media: "print" });
      try {
        // Undrawn: either still mounted with display: none, or already dropped when print
        // cancelled its exit animation (useExitCancelled).
        const undrawn = await original.evaluate((node) => {
          if (!node.isConnected) return true;
          const overlay = node.closest('[data-motion="leaving"]');
          return overlay !== null && getComputedStyle(overlay).display === "none";
        });
        assert.equal(undrawn, true, "A leaving drawer must not be drawn in print");
        if (artifact) await page.screenshot({ path: artifact });
      } finally {
        if (!page.isClosed()) await page.emulateMedia({ media: "screen" });
      }
    } catch (error) {
      hasPrimaryError = true;
      throw error;
    } finally {
      if (!page.isClosed()) {
        try {
          await original.evaluate((node) => {
            window.__s7aSetOverlayPlaybackRate(node.closest('[data-motion="leaving"]'), 1);
          });
        } catch (restoreError) {
          console.warn("motion-proof-s7a could not restore overlay playback rate:", restoreError);
          if (!hasPrimaryError) throw restoreError;
        }
      }
    }
    await page.waitForFunction((node) => !node.isConnected, original, { timeout: 3000 });
  } finally {
    await original.dispose();
  }
}

async function closeDrawer({
  page,
  dialog,
  opener,
  background = opener,
  baseline,
  reduced,
  outside,
  name,
  report,
  print,
  rate = 1,
}) {
  await settled(page, dialog);
  const locked = await shield(page, background);
  assert.deepEqual(
    locked,
    { overflow: "hidden", hidden: true },
    name + " must lock scroll and shield the background while open",
  );
  if (report) assert.equal(await opener.getAttribute("aria-expanded"), "true");
  const original = await dialog.elementHandle();
  await armExit(dialog, rate);
  try {
    if (outside) await backdropPress(page, dialog);
    else await page.keyboard.press("Escape");
    if (report) {
      const collapsed = await page.waitForFunction(
        (element) => element.getAttribute("aria-expanded") === "false",
        opener,
      );
      await collapsed.dispose();
    }
    const reading = await page.evaluate(() => window.s7aExit);
    assert.ok(!reading.error, reading.error);
    assertTravel(reading, reduced, name, rate);
    assert.ok(!(await original.evaluate((node) => node.isConnected)), name + " must unmount");
    if (report) {
      const visible = reading.frames.filter(({ x }) => x !== null);
      assert.ok(
        visible.every(({ framed }) => framed),
        "Published trace framing must last through exit",
      );
      assert.equal(await page.locator("html").getAttribute("data-cs-drawer"), null);
    }
    await focusIs(page, opener);
    assert.deepEqual(
      await shield(page, background),
      baseline,
      name + " did not restore background interactivity and scroll",
    );
    if (print) await printClosed(page, print);
    return {
      frames: reading.probe.frames,
      path: reading.frames,
      diagnostics: await diagnostics(page),
    };
  } finally {
    await original.dispose();
  }
}

async function interruptTrace(page, first, second, dialogs, baseline) {
  const replacement = await second.elementHandle();
  try {
    await first.press("Enter");
    await settled(page, dialogs);
    const firstText = await dialogs.innerText();
    const firstHref = await dialogs
      .getByRole("link", { name: "Open in Evidence" })
      .getAttribute("href");
    // The modal shields the second opener from physical input. Schedule a real DOM click on
    // that existing control when the live exit is partway through, as a programmatic reopen.
    await dialogs.evaluate((node, next) => {
      const modal = node.parentElement;
      const before = node.getBoundingClientRect().x;
      const began = performance.now();
      window.s7aInterrupted = new Promise((resolve, reject) => {
        const watch = () => {
          if (!node.isConnected) {
            reject(
              new Error("The original drawer unmounted before a replacement could interrupt it"),
            );
          } else if (
            modal.hasAttribute("data-exiting") &&
            node.getBoundingClientRect().x > before + 1
          ) {
            next.click();
            resolve(node);
          } else if (performance.now() - began > 1500) {
            reject(new Error("No visible exit to interrupt"));
          } else {
            requestAnimationFrame(watch);
          }
        };
        requestAnimationFrame(watch);
      }).then(
        (dialog) => ({ dialog }),
        (error) => ({ error: String(error) }),
      );
    }, replacement);
    await page.keyboard.press("Escape");
    const result = await page.evaluateHandle(() => window.s7aInterrupted);
    try {
      const failure = await result.getProperty("error");
      assert.equal(await failure.jsonValue(), undefined);
      await failure.dispose();
      const oldDialog = await result.getProperty("dialog");
      const check = await page.waitForFunction(
        ({ opener, dialog }) =>
          opener.getAttribute("aria-expanded") === "true" &&
          dialog.isConnected &&
          !dialog.parentElement.hasAttribute("data-exiting"),
        { opener: replacement, dialog: oldDialog },
      );
      await check.dispose();
      const href = await dialogs
        .getByRole("link", { name: "Open in Evidence" })
        .getAttribute("href");
      assert.match(href, /#evidence\/.+~[0-9a-f]{64}-\d+$/u);
      assert.notEqual(href, firstHref, "The replacement must show its own evidence");
      assert.notEqual(
        await dialogs.innerText(),
        firstText,
        "The replacement must show its own content",
      );
      assert.equal(await page.locator(dialogSelector).count(), 1);
      await oldDialog.evaluate((node) => window.__motionProbe.sample(node));
      assert.equal(
        await oldDialog.evaluate((node) => document.querySelector('[role="dialog"]') === node),
        true,
      );
      assert.equal(await page.locator("html").getAttribute("data-cs-drawer"), "true");
      await oldDialog.dispose();
    } finally {
      await result.dispose();
    }
    await page.keyboard.press("Escape");
    await page.locator(dialogSelector).waitFor({ state: "detached" });
    assert.deepEqual(await shield(page, replacement), baseline);
  } finally {
    await replacement.dispose();
  }
}

async function reportProof(page, endpoint, run, reduced, print) {
  await page.goto(new URL("/report/" + encodeURIComponent(run) + "#overview", endpoint).href);
  const first = page.getByRole("button", { name: "Show sources for Key findings 1", exact: true });
  await first.waitFor();
  const other = page
    .getByRole("button", { name: /^Show sources for /u })
    .and(page.locator('[aria-expanded]:not([aria-label="Show sources for Key findings 1"])'))
    .first();
  await other.waitFor();
  const dialog = page.getByRole("dialog");
  const opener = await first.elementHandle();
  try {
    const baseline = await shield(page, opener);
    const readings = [];
    for (const outside of [false, true]) {
      await first.press("Enter");
      await dialog
        .getByText(/annual\.txt, page 2/u)
        .first()
        .waitFor();
      readings.push(
        await closeDrawer({
          page,
          dialog,
          opener,
          baseline,
          reduced,
          outside,
          report: true,
          // Software compositing with this drawer's blurred full-viewport backdrop paints too few
          // frames for a real-time count of the 200 ms slide. The slowed exit still proves path,
          // direction, unmount and the scaled envelope.
          rate: reduced ? 1 : 0.25,
          name: "Report trace",
          print: outside && print,
        }),
      );
    }
    if (print) {
      await first.press("Enter");
      await dialog
        .getByText(/annual\.txt, page 2/u)
        .first()
        .waitFor();
      await checkDrawerPrintMidExit(page, dialog, print.replace(/\.png$/u, "-mid-exit.png"));
      await focusIs(page, opener);
    }
    if (!reduced) await interruptTrace(page, first, other, dialog, baseline);
    return readings;
  } finally {
    await opener.dispose();
  }
}

async function coverageProof(page, endpoint, reduced) {
  await page.goto(new URL("/coverage", endpoint).href);
  const table = page.getByRole("table", { name: "Monitor Summary Table", exact: true });
  const button = table.getByRole("button", { name: /^Open details for Northbridge/u });
  const opener = await button.elementHandle();
  const inspector = page.getByRole("dialog", { name: "Issuer inspector", exact: true });
  const trace = page.getByRole("dialog", { name: "Trace", exact: true });
  const readings = [];
  try {
    const baseline = await shield(page, opener);
    for (const outside of [false, true]) {
      await button.click();
      await inspector.getByRole("heading", { name: "Northbridge Synthetic Group" }).waitFor();
      const traceButton = inspector.getByRole("button", {
        name: "Trace for Key credit ratios",
        exact: true,
      });
      const nestedOpener = await traceButton.elementHandle();
      try {
        const nestedBaseline = await shield(page, nestedOpener);
        await traceButton.click();
        await trace.getByRole("heading", { name: "Trace" }).waitFor();
        await trace.locator("ol li, code").first().waitFor();
        readings.push(
          await closeDrawer({
            page,
            dialog: trace,
            opener: nestedOpener,
            baseline: nestedBaseline,
            reduced,
            outside,
            name: "Coverage trace",
          }),
        );
        assert.deepEqual(await shield(page, opener), { overflow: "hidden", hidden: true });
        await inspector.waitFor();
      } finally {
        await nestedOpener.dispose();
      }
      readings.push(
        await closeDrawer({
          page,
          dialog: inspector,
          opener,
          baseline,
          reduced,
          outside,
          name: "Issuer inspector",
        }),
      );
    }
    return readings;
  } finally {
    await opener.dispose();
  }
}

async function signalProof(page, endpoint, reduced, sample) {
  let refusals = 0;
  // The empty synthetic service has no research thread. Use the retained service sample and
  // the same deliberately refused write as Signal's moderation test, through the real /signal app.
  await page.route(
    (url) => url.pathname === "/signal/api/snapshot",
    (route) => route.fulfill({ json: sample }),
  );
  await page.route(
    (url) => url.pathname === "/signal/api/admin/threads/1",
    (route) => {
      assert.equal(route.request().method(), "DELETE");
      refusals += 1;
      return route.fulfill({ status: 409, json: { error: "the thread was already removed" } });
    },
  );
  await page.route(
    (url) =>
      url.origin === new URL(endpoint).origin &&
      (url.pathname === "/signal" || url.pathname === "/signal/"),
    async (route) => {
      const response = await route.fetch({ maxRedirects: 0 });
      const body = (await response.text())
        .replace(
          'name="credit-os-mode" content="synthetic"',
          'name="credit-os-mode" content="live"',
        )
        .replace("</head>", '  <meta name="credit-os-signal" content="on">\n  </head>');
      return route.fulfill({ response, status: 200, body });
    },
  );
  await page.goto(new URL("/signal" + signalGroup, endpoint).href);
  const link = page.getByRole("link", { name: "Open thread: " + headline, exact: true });
  const opener = await link.elementHandle();
  const thread = page.getByRole("dialog", { name: "Thread", exact: true });
  const readings = [];
  try {
    const baseline = await shield(page, opener);
    for (const outside of [false, true]) {
      await link.click();
      await thread.getByRole("heading", { name: headline }).waitFor();
      readings.push(
        await closeDrawer({
          page,
          dialog: thread,
          opener,
          baseline,
          reduced,
          outside,
          name: "Signal thread",
        }),
      );
      assert.equal(new URL(page.url()).hash, signalGroup);
    }
    await link.click();
    const remove = thread.getByRole("button", { name: "Remove this thread", exact: true });
    const removeHandle = await remove.elementHandle();
    try {
      await remove.click();
      const question = page.getByRole("dialog", { name: "Remove this thread?", exact: true });
      await question.getByRole("button", { name: "Remove thread", exact: true }).click();
      await question
        .getByRole("alert")
        .getByText("Error: the thread was already removed", { exact: true })
        .waitFor();
      assert.equal(refusals, 1);
      await question.getByRole("button", { name: "Cancel", exact: true }).click();
      await question.waitFor({ state: "detached" });
      await focusIs(page, removeHandle);
      await thread.getByRole("heading", { name: headline }).waitFor();
    } finally {
      await removeHandle.dispose();
    }
    readings.push(
      await closeDrawer({
        page,
        dialog: thread,
        opener,
        baseline,
        reduced,
        name: "Signal thread after removal refusal",
      }),
    );
    return readings;
  } finally {
    await opener.dispose();
  }
}

function fixtureSource() {
  return [
    'import { createRoot } from "react-dom/client";',
    'import { MotionRoot } from "./motion/MotionRoot";',
    'import { ReportFindings } from "./pages/connected/ReportContent";',
    'import "./index.css";',
    'const folder = "s7a";',
    "const snapshot = { catalogue: { real: [] }, workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] }, chips: {} };",
    "const run = { folder, evidence: { handoffs: [] } };",
    'const entry = { selected: true, output: { id: "s7a/CP-1B.md", module: "CP-1B", label: "Earnings changes", href: "CP-1B.md", sha256: "a".repeat(64) },',
    '  sections: [{ heading: "Findings", level: 2, line: 1, blocks: [] }, { heading: "Bottom line", level: 3, line: 3, blocks: [',
    '    { type: "text", line: 4, end: 4, text: "Interest cover fell to 2.1x." },',
    '    { type: "text", line: 6, end: 6, text: ' + JSON.stringify(passage) + " },",
    "  ] }] };",
    'createRoot(document.getElementById("root")).render(<MotionRoot><main className="cs-root"><ReportFindings snapshot={snapshot} run={run} entry={entry} entryIndex={0} overview /></main></MotionRoot>);',
  ].join("\n");
}

export async function buildDisclosureFixture(outDir) {
  // ReportFindings has no route in the shipped offline App. Exercise it with the shipped
  // offline Vite configuration, the product CSP and real production styles, in a fixture build.
  const input = path.join(web, "src", "__motion-proof-s7a.tsx");
  const { output } = await build({
    root: web,
    configFile: path.join(web, "vite.config.ts"),
    logLevel: "error",
    plugins: [
      {
        name: "s7a-fixture",
        resolveId: (id) => (id === input ? input : null),
        load: (id) => (id === input ? fixtureSource() : null),
      },
    ],
    build: { outDir, rollupOptions: { input } },
  });
  const script = output.find((file) => file.type === "chunk" && file.isEntry);
  const css = output.find((file) => file.fileName.endsWith(".css"));
  assert.ok(
    script && css,
    "The offline fixture must emit an external classic script and stylesheet",
  );
  const template = await readFile(path.join(web, "index.html"), "utf8");
  const markup = template
    .replace('<script src="./data.js"></script>', "")
    .replace(
      '<script type="module" src="/src/main.tsx"></script>',
      '<script defer src="./' + script.fileName + '"></script>',
    )
    .replace("</head>", '  <link rel="stylesheet" href="./' + css.fileName + '" />\n  </head>');
  assert.ok(markup.includes('<script defer src="./' + script.fileName + '"></script>'));
  await writeFile(path.join(outDir, "index.html"), markup);
  const entries = await readdir(outDir, { recursive: true, withFileTypes: true });
  const files = new Set(
    entries
      .filter((entry) => entry.isFile())
      .map((entry) =>
        path.relative(outDir, path.join(entry.parentPath, entry.name)).split(path.sep).join("/"),
      ),
  );
  return { files, outDir };
}

async function measureDisclosure(trigger, id, expanded, reduced) {
  const result = await trigger.evaluate(async (button, panelId) => {
    const panel = document.getElementById(panelId);
    const root = panel.parentElement;
    const before = panel.getBoundingClientRect().height;
    const initial = button.getAttribute("aria-expanded");
    root.dataset.sceneState = initial;
    const frames = [];
    let raf;
    const probe = await window.__motionProbe
      .sample(root, {
        click() {
          button.click();
          const capture = (time) => {
            root.dataset.sceneState = button.getAttribute("aria-expanded");
            if (root.dataset.sceneState !== initial) {
              frames.push({ time, height: panel.getBoundingClientRect().height });
            }
            if (frames.length < 90) raf = requestAnimationFrame(capture);
          };
          raf = requestAnimationFrame(capture);
        },
      })
      .finally(() => {
        cancelAnimationFrame(raf);
        delete root.dataset.sceneState;
      });
    return { probe, frames, before, after: panel.getBoundingClientRect().height };
  }, id);
  const { probe, frames, before, after } = result;
  assert.ok(probe.settled && !probe.overflow, "Disclosure probe did not settle within its bounds");
  assert.deepEqual(probe.atRest, []);
  assert.equal(await trigger.getAttribute("aria-expanded"), String(expanded));
  assert.ok(expanded ? after > before : after < before, "The disclosure must change height");
  if (reduced) {
    assert.equal(reducedState(probe), "still");
    assert.ok(frames.length && frames.every(({ height }) => height === after));
  } else {
    const between = frames.filter(
      ({ height }) =>
        height > Math.min(before, after) + 0.5 && height < Math.max(before, after) - 0.5,
    );
    assert.ok(between.length >= 2, "The disclosure must ease through intermediate heights");
    const intervals = frames
      .slice(1)
      .map(({ time }, index) => time - frames[index].time)
      .sort((a, b) => a - b);
    const frame = intervals[Math.floor(intervals.length / 2)];
    const finish = frames[frames.indexOf(between.at(-1)) + 1];
    assert.ok(
      finish && finish.time - frames[0].time <= ENVELOPE.duration * 1000 + 2 * frame,
      "The disclosure must settle within its 200 ms envelope",
    );
  }
  return probe.frames;
}

async function findPassage(page, trigger, id) {
  await page.evaluate(
    ({ id, passage }) => {
      const panel = document.getElementById(id);
      panel.addEventListener("beforematch", (event) => {
        if (event.isTrusted) panel.dataset.s7aFound = "true";
      });
      const link = document.createElement("a");
      link.textContent = "Find continuation text";
      link.href = "#:~:text=" + encodeURIComponent(passage);
      document.body.prepend(link);
    },
    { id, passage },
  );
  // Use a real Chromium text-fragment match so a synthetic beforematch cannot pass this key.
  await page.getByRole("link", { name: "Find continuation text", exact: true }).click();
  const found = await page.waitForFunction(
    (id) => document.getElementById(id)?.dataset.s7aFound === "true",
    id,
  );
  await found.dispose();
  assert.equal(await trigger.getAttribute("aria-expanded"), "true");
  await page.getByText(passage, { exact: true }).waitFor();
}

async function disclosureProof(page, url, reduced, file) {
  await page.goto(url);
  await page.getByText(continuation, { exact: true }).waitFor();
  await page.evaluate(() => document.fonts.ready);
  const trigger = page.getByRole("button", { name: continuation, exact: true });
  assert.equal(await trigger.count(), 1, "The continuation must be a disclosure button");
  const id = await trigger.getAttribute("aria-controls");
  assert.ok(id);
  const panel = page.locator("[id=" + JSON.stringify(id) + "]");
  assert.equal(await panel.getAttribute("hidden"), "until-found");
  assert.equal(await page.locator("main details").count(), 0);
  const opened = await measureDisclosure(trigger, id, true, reduced);
  const closed = await measureDisclosure(trigger, id, false, reduced);
  assert.equal(await panel.getAttribute("hidden"), "until-found");
  if (!file) await findPassage(page, trigger, id);
  else await trigger.click();
  await panel.getByText(passage, { exact: true }).waitFor();
  const source = panel.getByRole("button", { name: "Show sources for this passage", exact: true });
  const opener = await source.elementHandle();
  try {
    const baseline = await shield(page, opener);
    await source.press("Enter");
    const dialog = page.getByRole("dialog", { name: "Sources for Bottom line", exact: true });
    await dialog.getByText(passage, { exact: true }).waitFor();
    const exit = await closeDrawer({
      page,
      dialog,
      opener,
      baseline,
      reduced,
      name: file ? "file:// findings trace" : "Findings trace",
    });
    return { opened, closed, exit, diagnostics: await diagnostics(page) };
  } finally {
    await opener.dispose();
  }
}

async function fixtureRoute(page, endpoint, fixture) {
  const base = new URL("/s7a-fixture/", endpoint).href;
  await page.route(base + "**", (route) => {
    const relative = new URL(route.request().url()).pathname.slice("/s7a-fixture/".length);
    assert.ok(fixture.files.has(relative), "Unknown disclosure fixture asset " + relative);
    return route.fulfill({ path: path.join(fixture.outDir, relative) });
  });
  return base + "index.html";
}

export async function checkMotionS7a({ context, endpoint, run, artifacts, channel }) {
  const resources = new AsyncDisposableStack();
  try {
    const output = await mkdtemp(path.join(tmpdir(), "credit-os-s7a-"));
    resources.defer(() => rm(output, { recursive: true, force: true }));
    const fixture = await buildDisclosureFixture(output);
    const sample = JSON.parse(
      await readFile(path.join(web, "src/pages/signal/live/snapshot.sample.json"), "utf8"),
    );
    sample.scenes[0].snapshot.viewer.profileType = "admin";
    const readings = [];
    for (const [theme, width] of themes) {
      for (const reduced of [false, true]) {
        const page = await context.newPage();
        try {
          page.setDefaultTimeout(10000);
          await installPageProbe(page);
          await page.setViewportSize({ width, height: 900 });
          await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
          await page.addInitScript((theme) => {
            if (location.protocol === "http:") localStorage.setItem("credit-os:theme", theme);
          }, theme);
          const print =
            theme === "light" &&
            width === 1440 &&
            !reduced &&
            path.join(artifacts, channel + "-s7a-closed-drawer-print.png");
          const report = await reportProof(page, endpoint, run, reduced, print);
          assert.equal(await page.locator("html").getAttribute("data-theme"), theme);
          const coverage = await coverageProof(page, endpoint, reduced);
          const signal = await signalProof(page, endpoint, reduced, sample);
          const served = await fixtureRoute(page, endpoint, fixture);
          const disclosure = await disclosureProof(page, served, reduced, false);
          assert.equal(await page.locator("html").getAttribute("data-theme"), theme);
          const offline =
            theme === "light" && width === 1440
              ? await disclosureProof(
                  page,
                  pathToFileURL(path.join(output, "index.html")).href,
                  reduced,
                  true,
                )
              : null;
          readings.push({ theme, width, reduced, report, coverage, signal, disclosure, offline });
        } finally {
          await page.close();
        }
      }
    }
    return readings;
  } finally {
    await resources.disposeAsync();
  }
}
