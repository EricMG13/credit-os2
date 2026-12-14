import assert from "node:assert/strict";
import { cp, mkdtemp, rm } from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { ENVELOPE, SPRING } from "../src/motion/tokens.ts";
import { writeDataFile } from "./fixture-data.mjs";
import { reducedState } from "./motion-probe.mjs";

const envelopeMs = ENVELOPE.duration * 1000;
const springMs = SPRING.duration * 1000;
const layouts = [
  ["light", 1440],
  ["dim", 1440],
  ["dark", 1440],
  ["light", 1024],
];
const runCode = "The run code";
const handoffHash = "The hash of the handoff set";
const activeToast = '[role="status"], [role="alert"]';
const leaving = '[data-motion="leaving"]';
const auditName = "Audit records";

// Arm before the actual input or dwell expiry. Start both clocks when the DOM commits its
// new state, before that state's first paint. A trusted click still reaches the real clipboard.
async function arm(page, scene) {
  await page.evaluate(
    ({ scene, activeToast, leaving, runCode, handoffHash }) => {
      const { phase, panelId, text } = scene;
      const panel = panelId ? document.getElementById(panelId) : null;
      const root = panel ?? document.body;
      const isCopy = (element) =>
        [runCode, handoffHash].some((label) => element.textContent.includes(label));
      const copies = (selector) => Array.from(root.querySelectorAll(selector)).filter(isCopy);
      const active = () =>
        copies(activeToast).find((element) => element.textContent.includes(text));
      const start = () => {
        if (panel) {
          const trigger = document.querySelector(`button[aria-controls="${CSS.escape(panelId)}"]`);
          if (trigger.getAttribute("aria-expanded") !== phase) return;
        } else {
          const current = active();
          if (phase === "enter" ? !current : current && !current.matches(leaving)) return;
        }
        observer.disconnect();

        const started = performance.now();
        const frames = [];
        let frame;
        const capture = () => {
          const exits = panel ? [] : copies(leaving);
          const shown = panel ?? (phase === "enter" ? active() : exits[0]);
          frames.push({
            time: performance.now() - started,
            value: panel
              ? panel.getBoundingClientRect().height
              : shown
                ? Number(getComputedStyle(shown).opacity)
                : 0,
            hidden: panel?.getAttribute("hidden"),
            hasRecords: panel?.textContent.includes("Script checks"),
            active: panel ? 0 : copies(activeToast).length,
            leaving: exits.length,
            inertExit: exits.every(
              (node) =>
                node.hasAttribute("inert") &&
                node.getAttribute("aria-hidden") === "true" &&
                !node.hasAttribute("role"),
            ),
          });
          if (frames.length < 90) frame = requestAnimationFrame(capture);
        };
        frame = requestAnimationFrame(capture);
        window.__s7bSample = window.__motionProbe
          .sample(root, undefined, { markedOnly: true })
          .then((probe) => ({ frames, probe }))
          .finally(() => cancelAnimationFrame(frame));
        window.__s7bStarted = started;
      };
      delete window.__s7bSample;
      delete window.__s7bStarted;
      const observer = new MutationObserver(start);
      observer.observe(panel?.parentElement ?? root, {
        subtree: true,
        childList: true,
        characterData: true,
        attributes: true,
        attributeFilter: ["aria-expanded", "role", "data-motion"],
      });
    },
    { scene, activeToast, leaving, runCode, handoffHash },
  );
}

async function readSample(page, reduced) {
  await page.waitForFunction(() => window.__s7bStarted !== undefined, null, { timeout: 8000 });
  const result = await page.evaluate(() => window.__s7bSample);
  const { frames, probe } = result;
  assert.ok(probe.settled && !probe.overflow && frames.length >= 2, "S7b probe must settle");
  assert.deepEqual(probe.atRest, []);
  if (reduced) assert.equal(reducedState(probe), "still");
  return result;
}

function findSettledIndex(frames, predicate) {
  if (frames.length === 0 || !predicate(frames[frames.length - 1])) return -1;
  return frames.findLastIndex((frame) => !predicate(frame)) + 1;
}

function positiveGaps(list) {
  return list
    .slice(1)
    .map(({ time }, i) => time - list[i].time)
    .filter((gap) => gap > 0)
    .sort((a, b) => a - b);
}

function median(sorted) {
  assert.ok(sorted.length >= 1, "Need at least one positive frame gap");
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

function toTicks(ms) {
  return Math.round(ms * 10);
}

export function checkTravel(
  frames,
  { from, to, completion, settle = completion, bound, settleMargin = 2, label },
) {
  const lo = Math.min(from, to);
  const hi = Math.max(from, to);
  const intermediate = frames.filter(({ value }) => value > lo + 0.01 && value < hi - 0.01);
  assert.ok(new Set(intermediate.map(({ value }) => value)).size >= 2, `${label} must ease`);

  const firstMoved = frames.findIndex(({ value }) => Math.abs(value - from) > 1e-3);
  assert.ok(firstMoved >= 0, `${label} must move from ${from}`);
  const motionStart = Math.max(0, firstMoved - 1);

  const finishedIdx = findSettledIndex(frames, completion);
  assert.ok(finishedIdx >= 0, `${label} took more than the sampled interval`);
  const settledIdx = settle === completion ? finishedIdx : findSettledIndex(frames, settle);
  assert.ok(settledIdx >= 0, `${label} did not settle within the sampled interval`);

  let gaps = positiveGaps(frames.slice(motionStart, Math.max(finishedIdx, settledIdx) + 1));
  if (gaps.length < 2) gaps = positiveGaps(frames);
  const frameInterval = median(gaps);

  const startMs = frames[motionStart].time;
  assert.ok(
    toTicks(startMs) <= toTicks(4 * frameInterval),
    `${label} stalled ${startMs.toFixed(1)} ms before starting`,
  );

  const finishElapsed = frames[finishedIdx].time - startMs;
  const settleElapsed = frames[settledIdx].time - startMs;
  if (settle !== completion) {
    assert.ok(
      toTicks(finishElapsed) <= toTicks(bound) + toTicks(2 * frameInterval),
      `${label} took ${finishElapsed.toFixed(1)} ms`,
    );
  }
  assert.ok(
    toTicks(settleElapsed) <= toTicks(bound) + toTicks(settleMargin * frameInterval),
    `${label} took ${settleElapsed.toFixed(1)} ms to settle`,
  );
  return intermediate;
}

async function openScene(page, theme, url, ready) {
  await page.goto(url);
  await page.locator(`html[data-theme="${theme}"]`).waitFor();
  await ready.waitFor();
  await page.evaluate(() => document.fonts.ready);
}

async function checkToast(page, reduced) {
  const copy = page.getByRole("button", { name: "Copy run code", exact: true });
  const toast = page.locator(activeToast).filter({ hasText: runCode });
  await arm(page, { phase: "enter", text: runCode });
  await copy.click();
  const entered = await readSample(page, reduced);
  assert.match(
    await toast.innerText(),
    /Copied\s+The run code is on your clipboard\.|Could not copy\s+The run code was not copied\./u,
  );
  assert.notEqual(await toast.getAttribute("data-motion"), null, "Mark the entering toast");
  if (reduced) assert.ok(entered.frames.every(({ value, active }) => value === 1 && active === 1));
  else
    checkTravel(entered.frames, {
      from: 0,
      to: 1,
      completion: ({ value }) => value === 1,
      bound: envelopeMs,
      label: "Toast entry",
    });

  await arm(page, { phase: "exit", text: runCode });
  const exited = await readSample(page, reduced);
  assert.ok(
    exited.frames.every(
      ({ active, inertExit, leaving }) => active === 0 && inertExit && leaving <= 1,
    ),
  );
  if (reduced) assert.ok(exited.frames.every(({ leaving }) => leaving === 0));
  else
    checkTravel(exited.frames, {
      from: 1,
      to: 0,
      completion: ({ leaving }) => leaving === 0,
      bound: springMs,
      settleMargin: 3,
      label: "Toast exit",
    });
  assert.equal(await page.locator(leaving).filter({ hasText: runCode }).count(), 0);
  return [entered.probe.frames, exited.probe.frames];
}

async function waitForLeavingToast(page, trigger = async () => {}, timeout = 8000) {
  await page.evaluate(
    ({ leaving, runCode, timeout }) => {
      window.__s7bLeavingToastCancel?.();
      delete window.__s7bLeavingToast;
      delete window.__s7bLeavingToastCancel;
      const find = () =>
        Array.from(document.querySelectorAll(leaving)).find((node) =>
          node.textContent.includes(runCode),
        );
      const promise = new Promise((resolve, reject) => {
        const existing = find();
        if (existing) {
          resolve(existing);
          return;
        }
        let observer;
        const timer = setTimeout(() => {
          observer.disconnect();
          reject(new Error(`Timed out after ${timeout}ms waiting for leaving toast`));
        }, timeout);
        window.__s7bLeavingToastCancel = () => {
          clearTimeout(timer);
          observer.disconnect();
        };
        observer = new MutationObserver(() => {
          const node = find();
          if (!node) return;
          clearTimeout(timer);
          observer.disconnect();
          resolve(node);
        });
        observer.observe(document.body, {
          subtree: true,
          childList: true,
          attributes: true,
          attributeFilter: ["data-motion"],
        });
      });
      // Prevent unhandledrejection noise if timeout fires while trigger() is still settling.
      promise.catch(() => {});
      window.__s7bLeavingToast = promise;
    },
    { leaving, runCode, timeout },
  );
  try {
    await trigger();
    const handle = await page.evaluateHandle(() => window.__s7bLeavingToast);
    try {
      const element = handle.asElement();
      if (!element) throw new Error("Expected ElementHandle for leaving toast");
      return element;
    } catch (error) {
      await handle.dispose();
      throw error;
    }
  } finally {
    await page.evaluate(() => {
      window.__s7bLeavingToastCancel?.();
      delete window.__s7bLeavingToast;
      delete window.__s7bLeavingToastCancel;
    });
  }
}

export async function checkToastPrintAndReplacement(page, capture) {
  const copy = page.getByRole("button", { name: "Copy run code", exact: true });
  const nextCopy = page.getByRole("button", { name: "Copy hash", exact: true });
  const exit = page.locator(leaving).filter({ hasText: runCode });
  const toast = await waitForLeavingToast(page, () => copy.click());
  try {
    await page.waitForFunction(
      (node) => {
        const opacity = Number(getComputedStyle(node).opacity);
        return node.isConnected && opacity > 0 && opacity < 1;
      },
      toast,
      { timeout: 1000 },
    );
    await page.emulateMedia({ media: "print" });
    assert.equal(
      await toast.evaluate((node) => node.isConnected && getComputedStyle(node).display === "none"),
      true,
    );
    await page.screenshot({ path: capture });
  } finally {
    await page.emulateMedia({ media: "screen" });
    await toast?.dispose();
  }
  await exit.waitFor({ state: "detached" });

  await copy.click();
  // Capture the trusted second press itself, even if the clipboard settles after the old fade.
  await nextCopy.evaluate(
    (button, { leaving, runCode }) => {
      delete window.__s7bCopyDuringExit;
      button.addEventListener(
        "click",
        () => {
          window.__s7bCopyDuringExit = Array.from(document.querySelectorAll(leaving)).some(
            (node) =>
              node.textContent.includes(runCode) && Number(getComputedStyle(node).opacity) > 0,
          );
        },
        { once: true, capture: true },
      );
    },
    { leaving, runCode },
  );
  await arm(page, { phase: "enter", text: handoffHash });
  const leavingToast = await waitForLeavingToast(page);
  await leavingToast.dispose();
  await nextCopy.click();
  assert.equal(
    await page.evaluate(() => window.__s7bCopyDuringExit),
    true,
    "Copy again during exit",
  );
  const { frames } = await readSample(page, false);
  assert.ok(
    frames.every(({ active, leaving, inertExit }) => active === 1 && leaving <= 1 && inertExit),
  );
  assert.equal(await page.locator(activeToast).filter({ hasText: handoffHash }).count(), 1);
}

async function checkFocusRing(control) {
  assert.equal(
    await control.evaluate((node) => {
      const style = getComputedStyle(node);
      const width = parseFloat(style.outlineWidth);
      const margin = Math.max(0, width + parseFloat(style.outlineOffset));
      const rect = node.getBoundingClientRect();
      if (
        document.activeElement !== node ||
        !node.matches(":focus-visible") ||
        style.outlineStyle === "none" ||
        width <= 0
      )
        return false;
      for (let parent = node.parentElement; parent; parent = parent.parentElement) {
        const { overflowX, overflowY } = getComputedStyle(parent);
        const bounds = parent.getBoundingClientRect();
        if (
          overflowX !== "visible" &&
          (rect.left - margin < bounds.left || rect.right + margin > bounds.right)
        )
          return false;
        if (
          overflowY !== "visible" &&
          (rect.top - margin < bounds.top || rect.bottom + margin > bounds.bottom)
        )
          return false;
      }
      return true;
    }),
    true,
    "The keyboard focus outline must be fully visible",
  );
}

async function checkAudit(page, trigger, panel, panelId, reduced) {
  const scriptChecks = panel.getByRole("heading", { name: "Script checks", exact: true });
  assert.equal(await trigger.getAttribute("aria-expanded"), "false");
  assert.equal(await panel.getAttribute("hidden"), "until-found");
  assert.equal(await panel.getByText("Script checks", { exact: true }).count(), 0);
  await trigger.scrollIntoViewIfNeeded();
  await page.keyboard.press("Tab");
  await trigger.focus();
  await checkFocusRing(trigger);

  // Let the actual unused-sections chunk settle on first open so later height samples
  // describe the disclosure, with the same content at both open endpoints.
  await trigger.press("Space");
  await scriptChecks.waitFor();
  await panel.getByRole("heading", { name: "Unused handoff sections" }).waitFor();
  await panel.evaluate((node) =>
    window.__motionProbe.sample(node, undefined, { markedOnly: true }),
  );
  assert.notEqual(await panel.getAttribute("data-motion"), null);
  const height = await panel.evaluate((node) => node.getBoundingClientRect().height);
  assert.ok(height > 0);
  const readings = [];
  for (const open of [false, true]) {
    await arm(page, { panelId, phase: String(open) });
    await trigger.press("Space");
    const { frames, probe } = await readSample(page, reduced);
    assert.equal(await trigger.getAttribute("aria-expanded"), String(open));
    assert.equal(await panel.getAttribute("hidden"), open ? null : "until-found");
    assert.equal(await scriptChecks.isVisible(), open);
    await checkFocusRing(trigger);
    await page.keyboard.press("Tab");
    assert.equal(await panel.evaluate((node) => node.contains(document.activeElement)), open);
    await trigger.focus();
    const target = open ? height : 0;
    const completion = ({ value }) => Math.abs(value - target) <= 0.5;
    const settle = ({ value, hidden }) =>
      Math.abs(value - target) <= 0.5 && hidden === (open ? null : "until-found");
    assert.ok(settle(frames.at(-1)), "Audit records must reach its target height");
    if (reduced) assert.ok(frames.every(settle), "Reduced height must change in one frame");
    else {
      const intermediate = checkTravel(frames, {
        from: open ? 0 : height,
        to: target,
        completion,
        settle,
        bound: envelopeMs,
        settleMargin: open ? 2 : 3,
        label: `Audit ${open ? "open" : "close"}`,
      });
      assert.ok(
        intermediate.every(({ hasRecords }) => hasRecords),
        "Keep records drawn while the panel animates",
      );
    }
    readings.push(probe.frames);
  }
  return { readings, height };
}

async function checkAuditPrint(page, trigger, panel, panelId, height, capture) {
  for (const open of [false, true]) {
    await arm(page, { panelId, phase: String(open) });
    await trigger.press("Space");
    await page.waitForFunction(
      ({ panelId, height }) => {
        const value = document.getElementById(panelId).getBoundingClientRect().height;
        return value > 0.5 && value < height - 0.5 && window.__s7bStarted !== undefined;
      },
      { panelId, height },
      { timeout: 1000 },
    );
    await page.emulateMedia({ media: "print" });
    try {
      const print = await panel.evaluate((node) => ({
        elapsed: performance.now() - window.__s7bStarted,
        height: node.getBoundingClientRect().height,
        overflow: node.scrollHeight - node.clientHeight,
        display: getComputedStyle(node).display,
      }));
      assert.ok(print.elapsed <= envelopeMs, "Enter print media while the panel is moving");
      if (open) {
        assert.ok(
          print.height >= height - 1 && print.overflow <= 1,
          "Print the full opening panel",
        );
      } else {
        assert.equal(print.display, "none", "Hide closing Audit records in print");
        assert.equal(print.height, 0);
      }
      await page.screenshot({ path: capture(open) });
    } finally {
      await page.emulateMedia({ media: "screen" });
    }
    await readSample(page, false);
  }
}

async function checkDiagnostics(page) {
  const { atRest, diagnostics } = await page.evaluate(async () => {
    const probe = window.__motionProbe;
    const { atRest } = await probe.sample(document.body, undefined, { markedOnly: true });
    return { atRest, diagnostics: probe.diagnostics };
  });
  assert.deepEqual(atRest, [], "Rendered motion elements must be at rest");
  assert.deepEqual(diagnostics, { csp: [], styleElementsAdded: 0 });
  return diagnostics;
}

// The connected-proof browser context has the S0 probe and offline guard installed.
export async function checkMotionS7b({ context, endpoint, run, artifacts, channel }) {
  const dist = path.resolve(import.meta.dirname, "../dist");
  const folder = await mkdtemp(path.join(artifacts, `${channel}-s7b-file-`));
  const results = [];
  try {
    // Keep the shipped file:// HTML, scripts, CSS and policy. Supply only the existing Library data.
    await cp(dist, folder, { recursive: true });
    writeDataFile(folder);
    const offline = new URL(
      "#/library/halden-aerostructures/2026-09-30/evidence",
      pathToFileURL(path.join(folder, "index.html")),
    );
    const connected = new URL(`/report/${encodeURIComponent(run)}#evidence/audit`, endpoint);
    for (const [theme, width] of layouts) {
      for (const reduced of [false, true]) {
        const page = await context.newPage();
        page.setDefaultTimeout(15000);
        try {
          await page.setViewportSize({ width, height: 900 });
          await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
          await page.addInitScript(
            (theme) => localStorage.setItem("credit-os:theme", theme),
            theme,
          );
          const capture = (name) =>
            path.join(artifacts, `${channel}-s7b-${theme}-${width}-${name}.png`);
          const print = !reduced && theme === "light" && width === 1440;
          const copy = page.getByRole("button", { name: "Copy run code", exact: true });
          await openScene(page, theme, offline.href, copy);
          const toastFrames = await checkToast(page, reduced);
          if (print) await checkToastPrintAndReplacement(page, capture("toast-print"));
          const toast = await checkDiagnostics(page);

          const main = page.locator("main");
          await openScene(page, theme, connected.href, main.getByText(auditName, { exact: true }));
          const trigger = main.getByRole("button", { name: auditName, exact: true });
          assert.equal(
            await trigger.count(),
            1,
            "D646: replace the native Audit records summary with a button",
          );
          const panelId = await trigger.getAttribute("aria-controls");
          assert.ok(panelId, "The Audit records button must control a panel");
          const panel = page.locator(`[id=${JSON.stringify(panelId)}]`);
          const { readings: auditFrames, height } = await checkAudit(
            page,
            trigger,
            panel,
            panelId,
            reduced,
          );
          if (print)
            await checkAuditPrint(page, trigger, panel, panelId, height, (open) =>
              capture(`audit-print-${open ? "open" : "closed"}`),
            );
          const audit = await checkDiagnostics(page);
          results.push({ theme, width, reduced, toastFrames, auditFrames, toast, audit });
        } finally {
          await page.close();
        }
      }
    }
  } finally {
    await rm(folder, { recursive: true, force: true });
  }
  return results;
}
