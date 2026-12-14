import assert from "node:assert/strict";
import path from "node:path";
import { ENVELOPE } from "../src/motion/tokens.ts";
import { reducedState } from "./motion-probe.mjs";

const envelopeMs = ENVELOPE.duration * 1000;

// Page-side recorder, injected as source text, so neither function may refer to this module.
// The creation time is taken just before the real animate call, so a late start shows as a gap.
export function installFadeClock() {
  const created = new WeakMap();
  const animate = Element.prototype.animate;
  Element.prototype.animate = function (...args) {
    const at = performance.now();
    const result = animate.apply(this, args);
    created.set(result, at);
    return result;
  };
  return created;
}

// One record per animation on the panel; an absent value reads as null.
export function readFades({ panel }, created) {
  const skipped = ["offset", "easing", "composite", "computedOffset"];
  return panel.getAnimations().map((animation) => {
    const { effect } = animation;
    const timing = effect.getTiming();
    const properties = effect
      .getKeyframes()
      .flatMap((keyframe) => Object.keys(keyframe).filter((name) => !skipped.includes(name)));
    return {
      property: [...new Set(properties)].join(","),
      createdAt: created.get(animation) ?? null,
      start: animation.startTime ?? null,
      duration: timing.duration ?? null,
      delay: timing.delay ?? null,
      endDelay: timing.endDelay ?? null,
      iterations: timing.iterations ?? null,
      playbackRate: animation.playbackRate ?? null,
    };
  });
}
const scenes = [
  { section: "calendar", label: "Table of events", initiallyOpen: true, text: "Synthetic note" },
  { section: "changes", label: "Show the 1 measure", text: "Interest cover" },
  {
    section: "forecast",
    label: "Recorded drivers, rationale and limitations",
    text: "Recorded forecast drivers",
    findText: "Fractions are shown as recorded.",
  },
];

async function addPriorFixture(page, endpoint, run) {
  // Use the published Northbridge handoffs. The no-cost proof service does not seed history.
  await page.route(
    new URL(`/connected/snapshot?run=${encodeURIComponent(run)}`, endpoint).href,
    async (route) => {
      const response = await route.fetch({ maxRedirects: 0 });
      assert.ok(response.ok());
      const snapshot = await response.json();
      const current = Object.values(snapshot.workspace.runs).find(({ folder }) => folder === run);
      assert.ok(current, "The Northbridge proof run must be published");
      const prior = { ...current, folder: "s3a-prior", asOf: "2024-12-31", changes: null };
      snapshot.workspace.runs[prior.folder] = prior;
      current.changes = {
        pack: {
          current: { run: current.folder, as_of: current.asOf, pathway: current.pathway },
          prior: { run: prior.folder, as_of: prior.asOf, pathway: prior.pathway },
          measures: [
            {
              key: "cover",
              label: scenes[1].text,
              prior: { value: "3.2", unit: "x" },
              current: { value: "3.2", unit: "x" },
              difference: 0,
              unit: "x",
            },
          ],
        },
        verdicts: { measures: { cover: { kind: "comparable", label: "Same definition" } } },
      };
      await route.fulfill({ response, json: snapshot });
    },
  );
}

async function sampleHeight(trigger, id) {
  return trigger.evaluate(async (button, panelId) => {
    const panel = document.getElementById(panelId);
    const root = button.parentElement.closest(`:has([id=${CSS.escape(panelId)}])`);
    const { sample } = window.__motionProbe;
    const priorState = root.getAttribute("data-scene-state");
    root.dataset.sceneState = button.getAttribute("aria-expanded");
    const frames = [];
    const before = panel.getBoundingClientRect().height;
    let frame;
    let clicked = null;
    const start = () => {
      clicked = performance.now();
      const read = (time) => {
        root.dataset.sceneState = button.getAttribute("aria-expanded");
        frames.push({
          time,
          now: performance.now(),
          height: panel.getBoundingClientRect().height,
          fades: window.__s3aFade.read({ panel }, window.__s3aFade.createdAt),
        });
        if (frames.length < 45) frame = requestAnimationFrame(read);
      };
      frame = requestAnimationFrame(read);
    };
    button.addEventListener("click", start, { once: true });
    try {
      const result = await sample(root, button);
      return { result, clicked, frames, before, after: panel.getBoundingClientRect().height };
    } finally {
      button.removeEventListener("click", start);
      cancelAnimationFrame(frame);
      if (priorState === null) root.removeAttribute("data-scene-state");
      else root.setAttribute("data-scene-state", priorState);
    }
  }, id);
}

// The panel's easing, cubic-bezier(0.2, 0, 0, 1): progress for a fraction of the envelope.
function curve(x) {
  if (x <= 0) return 0;
  if (x >= 1) return 1;
  const [x1, y1, x2, y2] = ENVELOPE.ease;
  const point = (a, b, t) => 3 * a * (1 - t) ** 2 * t + 3 * b * (1 - t) * t ** 2 + t ** 3;
  let low = 0;
  let high = 1;
  for (let i = 0; i < 40; i += 1) {
    const mid = (low + high) / 2;
    if (point(x1, x2, mid) < x) low = mid;
    else high = mid;
  }
  return point(y1, y2, (low + high) / 2);
}

const median = (values) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)];

// The height may run at most one frame ahead of its easing and three behind, and never fall back.
// Past the end the easing is the target itself, so this also holds the height there.
function offFrames({ frames, before, after }, start, interval, limit) {
  const e = 0.5 / Math.abs(after - before);
  return frames.flatMap(({ time, height }, frame) => {
    const progress = (height - before) / (after - before);
    const t = time - start;
    const fell = frame > 0 && progress < (frames[frame - 1].height - before) / (after - before) - e;
    const early = progress > curve((t + interval) / envelopeMs) + e;
    const late = progress < curve((t - limit) / envelopeMs) - e;
    return early || late || fell ? [{ frame, time, height }] : [];
  });
}

// Times the height from the panel's own animation, not the click: the animation can start late and
// callbacks run late on a slow machine. The height is driven in JavaScript, but the panel's opacity
// and filter run as Web Animations created in the same commit with the same transition.
export function checkHeightTiming(trace) {
  const { clicked, frames, before, after } = trace;
  const intermediate = frames.filter(
    ({ height }) =>
      height > Math.min(before, after) + 0.5 && height < Math.max(before, after) - 0.5,
  );
  const interval = median(frames.slice(1).map(({ time }, i) => time - frames[i].time));
  const limit = 3 * interval;
  const fades = frames.flatMap((frame, index) =>
    frame.fades.map((item) => ({ frame: index, ...item })),
  );
  const [opacity, ...extra] = frames[0].fades.filter(({ property }) => property === "opacity");
  const start = opacity?.start ?? null;
  const finishAt = frames.indexOf(intermediate.at(-1)) + 1;
  const finish = frames[finishAt];
  const check = (message, ok, offending = []) =>
    assert.ok(
      ok,
      `${message}: ${JSON.stringify({
        clicked,
        interval,
        limit,
        start,
        frames: frames
          .slice(0, finishAt + 1)
          .map(({ time, now, height }) => ({ time, now, height })),
        offending,
      })}`,
    );
  const startsWithClick = ({ createdAt, start: at }) =>
    Number.isFinite(createdAt) &&
    Number.isFinite(at) &&
    clicked <= createdAt &&
    createdAt <= frames[0].now &&
    clicked - interval <= at &&
    at <= frames[0].now &&
    Math.abs(createdAt - at) <= Math.max(40, limit) &&
    // The click-to-start latency measured up to 49 ms at 4x and 126 ms at 8x throttle.
    at - clicked <= envelopeMs;
  const raw = ({ duration, delay, endDelay, iterations, playbackRate }) =>
    duration === envelopeMs &&
    delay === 0 &&
    endDelay === 0 &&
    iterations === 1 &&
    playbackRate === 1;
  check("Height must ease through intermediate values", intermediate.length >= 2);
  check(
    "The panel's opacity fade must start with the click",
    opacity !== undefined && extra.length === 0,
    frames[0].fades.map((item) => ({ frame: 0, ...item })),
  );
  check(
    "Every panel animation must start with the click",
    fades.every(startsWithClick),
    fades.filter((item) => !startsWithClick(item)),
  );
  check(
    `Every panel animation must be ${envelopeMs} ms long`,
    fades.every(raw),
    fades.filter((item) => !raw(item)),
  );
  const missing = frames.flatMap(({ time, fades: list }, frame) =>
    time - start <= envelopeMs - limit && !list.some(({ property }) => property === "opacity")
      ? [{ frame, time }]
      : [],
  );
  check("The opacity fade must run to its end", missing.length === 0, missing);
  const wrong = (item) => Math.abs(finish.time - item.start - envelopeMs) > limit;
  check(
    "Height must ease over the 200 ms envelope",
    finish !== undefined && !fades.some(wrong),
    finish ? fades.filter(wrong) : fades,
  );
  const off = offFrames(trace, start, interval, limit);
  check("Height must follow the panel's easing", off.length === 0, off);
}

async function checkToggle(trigger, panel, id, open, reduced) {
  const { result, clicked, frames, before, after } = await sampleHeight(trigger, id);
  assert.equal(await trigger.getAttribute("aria-expanded"), String(open));
  assert.equal(await panel.getAttribute("hidden"), open ? null : "until-found");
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
    checkHeightTiming({ clicked, frames, before, after });
  }
  return result.frames;
}

async function checkFocus(page, trigger, panel) {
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
      button.addEventListener(
        "click",
        () => {
          window.__s3aPrintStart = performance.now();
        },
        { once: true },
      );
    });
    await trigger.click();
    const started = await page
      .waitForFunction(
        ({ id, screenHeight }) => {
          const height = document.getElementById(id).getBoundingClientRect().height;
          return height > 0.5 && height < screenHeight - 0.5 && window.__s3aPrintStart;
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
}

async function checkFind(page, trigger, panel, phrase) {
  // A trusted text-fragment navigation uses Chromium's hidden-until-found search/reveal path.
  // A synthetic beforematch event would pass even if CSS prevented the browser finding the text.
  await panel.evaluate((node) => {
    node.addEventListener(
      "beforematch",
      (event) => {
        if (event.isTrusted) node.dataset.s3aFound = "true";
      },
      { once: true },
    );
  });
  await page.evaluate((phrase) => {
    const link = document.createElement("a");
    link.href = `${location.hash}:~:text=${encodeURIComponent(phrase)}`;
    link.textContent = "Find the recorded forecast text";
    document.body.prepend(link);
  }, phrase);
  const link = page.getByRole("link", { name: "Find the recorded forecast text", exact: true });
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
  });
  await link.click();
  await page.waitForFunction(
    (id) => document.getElementById(id)?.dataset.s3aFound === "true",
    await trigger.getAttribute("aria-controls"),
    { timeout: 5000 },
  );
  assert.equal(await trigger.getAttribute("aria-expanded"), "true");
  await link.evaluate((element) => element.remove());
}

// Invoke from connected-proof once the Northbridge report is published and the offline guard is on.
export async function checkS3aMotion({ context, endpoint, run, artifacts, channel }) {
  const readings = [];
  assert.equal(envelopeMs, 200);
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
      await page.addInitScript(
        `window.__s3aFade = { createdAt: (${installFadeClock})(), read: ${readFades} };`,
      );
      if (reduced) {
        await page.addInitScript(
          (labels) => {
            const observer = new MutationObserver(() => {
              const trigger = Array.from(
                document.querySelectorAll("main button[aria-controls]"),
              ).find((button) => button.textContent.trim() === labels[location.hash]);
              const panel =
                trigger && document.getElementById(trigger.getAttribute("aria-controls"));
              if (!panel) return;
              observer.disconnect();
              window.__s3aFirstPaint = window.__motionProbe.sample(panel);
            });
            observer.observe(document, { subtree: true, childList: true });
          },
          Object.fromEntries(scenes.map(({ section, label }) => [`#${section}`, label])),
        );
      }
      await addPriorFixture(page, endpoint, run);
      for (const scene of scenes) {
        const { section, label, text, findText } = scene;
        await page.goto(new URL(`/report/${run}?s3a=${section}#${section}`, endpoint).href);
        await page.locator(`html[data-theme=${theme}]`).waitFor();
        await page.locator("main").getByText(label, { exact: true }).waitFor();
        const trigger = page.locator("main").getByRole("button", { name: label, exact: true });
        assert.equal(
          await trigger.count(),
          1,
          `D646 ${section}: native summary must become a button`,
        );
        assert.equal(await trigger.evaluate((element) => element.tagName), "BUTTON");
        const id = await trigger.getAttribute("aria-controls");
        assert.ok(id, `${section}: disclosure button must control its panel`);
        const panel = page.locator(`[id=${JSON.stringify(id)}]`);
        const open = Boolean(scene.initiallyOpen);
        assert.equal(await trigger.getAttribute("aria-expanded"), String(open));
        if (reduced) {
          const initial = await page.evaluate(() => window.__s3aFirstPaint);
          assert.ok(
            initial?.settled && !initial.overflow,
            `${section}: first paint must be sampled`,
          );
          assert.deepEqual(initial.changed, {}, `${section}: reduced motion changed after mount`);
          assert.equal(reducedState(initial), "still");
          assert.deepEqual(initial.atRest, []);
        }
        const frames = await checkToggle(trigger, panel, id, !open, reduced);
        await checkToggle(trigger, panel, id, open, reduced);
        if (open) await checkToggle(trigger, panel, id, false, reduced);
        await checkFocus(page, trigger, panel);
        if (!reduced && theme === "light" && width === 1440) {
          if (findText) await checkFind(page, trigger, panel, findText);
          await checkPrint(page, trigger, panel, text, (open) =>
            path.join(
              artifacts,
              `${channel}-s3a-${theme}-${width}-${section}-print-${open ? "open" : "closed"}.png`,
            ),
          );
        }
        const { csp, styleElementsAdded } = await page.evaluate(
          () => window.__motionProbe.diagnostics,
        );
        assert.deepEqual(csp, []);
        assert.equal(styleElementsAdded, 0);
        readings.push({ section, theme, width, reduced, frames, csp: csp.length });
      }
    } finally {
      await page.close();
    }
  }
  return readings;
}
