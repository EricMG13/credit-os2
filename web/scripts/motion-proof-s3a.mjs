import assert from "node:assert/strict";
import path from "node:path";
import { ENVELOPE } from "../src/motion/tokens.ts";
import { reducedState } from "./motion-probe.mjs";

const envelopeMs = ENVELOPE.duration * 1000;

// Page-side recorder, injected as source text, so it may not refer to this module. `begin(panel)`
// starts recording the panel's style.height writes and the animations created on it, and returns
// `stop()`. A write made inside an animation-frame callback is stamped with the time that callback
// began (Motion's height is written from performance.now() inside it); any other write with its own
// time. The MutationObserver microtask is queued by the write, before the one that clears the stamp.
export function installMotionClock() {
  const skipped = ["offset", "easing", "composite", "computedOffset"];
  const byElement = new WeakMap();
  const made = new WeakSet();
  let frameAt = null;
  const nativeFrame = window.requestAnimationFrame;
  window.requestAnimationFrame = function (callback) {
    return nativeFrame.call(this, function (...args) {
      frameAt = performance.now();
      try {
        return callback.apply(this, args);
      } finally {
        queueMicrotask(() => {
          frameAt = null;
        });
      }
    });
  };
  const nativeAnimate = Element.prototype.animate;
  Element.prototype.animate = function (...args) {
    const createdAt = performance.now();
    const animation = nativeAnimate.apply(this, args);
    made.add(animation);
    const timing = animation.effect.getTiming();
    const keyframes = animation.effect.getKeyframes();
    const names = keyframes.flatMap((keyframe) =>
      Object.keys(keyframe).filter((name) => !skipped.includes(name)),
    );
    const record = {
      property: [...new Set(names)].join(","),
      createdAt,
      start: animation.startTime ?? null,
      duration: timing.duration ?? null,
      delay: timing.delay ?? null,
      endDelay: timing.endDelay ?? null,
      iterations: timing.iterations ?? null,
      playbackRate: animation.playbackRate ?? null,
      easing: timing.easing ?? null,
      keyframeEasings: keyframes.map((keyframe) => keyframe.easing ?? null),
      events: [],
    };
    const latch = () => {
      record.playbackRate = animation.playbackRate ?? null;
      if (record.start === null) record.start = animation.startTime ?? null;
    };
    // Motion cancels the animation after it finishes, which clears startTime; read it once ready. A
    // cancel before ready rejects this promise; the cancel is recorded as an event, so nothing is hidden.
    animation.ready.then(latch, () => {});
    for (const type of ["finish", "cancel"])
      animation.addEventListener(type, (event) => {
        latch();
        record.events.push({
          type,
          at: performance.now(),
          currentTime: event.currentTime ?? null,
          timelineTime: event.timelineTime ?? null,
        });
      });
    byElement.set(this, [...(byElement.get(this) ?? []), record]);
    return animation;
  };
  return {
    // Animations on the element itself that the animate wrapper did not make: CSS transitions and animations.
    foreign(element) {
      return element
        .getAnimations()
        .filter((animation) => !made.has(animation))
        .map((animation) => ({
          type: animation.constructor.name,
          property: animation.transitionProperty ?? animation.animationName ?? null,
        }));
    },
    begin(panel) {
      const first = (byElement.get(panel) ?? []).length;
      const writes = [];
      let last = panel.style.height;
      const note = () => {
        if (panel.style.height === last) return;
        last = panel.style.height;
        writes.push({ at: frameAt ?? performance.now(), value: last });
      };
      const observer = new MutationObserver(note);
      observer.observe(panel, { attributes: true, attributeFilter: ["style"] });
      return () => {
        if (observer.takeRecords().length) note();
        observer.disconnect();
        return { writes, animations: (byElement.get(panel) ?? []).slice(first) };
      };
    },
  };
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
    const heights = [];
    const styles = [];
    const foreign = [];
    const before = panel.getBoundingClientRect().height;
    const stop = window.__s3aClock.begin(panel);
    let frame;
    let clicked = null;
    const start = () => {
      clicked = performance.now();
      const read = () => {
        root.dataset.sceneState = button.getAttribute("aria-expanded");
        heights.push(panel.getBoundingClientRect().height);
        styles.push(panel.style.height);
        foreign.push(...window.__s3aClock.foreign(panel));
        if (heights.length < 45) frame = requestAnimationFrame(read);
      };
      frame = requestAnimationFrame(read);
    };
    button.addEventListener("click", start, { once: true });
    try {
      const result = await sample(root, button);
      // Read after the probe settled and the frame loop saw the end; a finish still missing is reported.
      const { writes, animations } = stop();
      return {
        result,
        clicked,
        heights,
        styles,
        foreign,
        writes,
        animations,
        before,
        after: panel.getBoundingClientRect().height,
      };
    } finally {
      button.removeEventListener("click", start);
      cancelAnimationFrame(frame);
      if (priorState === null) root.removeAttribute("data-scene-state");
      else root.setAttribute("data-scene-state", priorState);
    }
  }, id);
}

// The panel's easing, cubic-bezier(0.2, 0, 0, 1), run backwards: the elapsed fraction of the envelope
// at which the height has reached `progress`.
function inverseEase(progress) {
  const [x1, y1, x2, y2] = ENVELOPE.ease;
  const point = (a, b, t) => 3 * a * (1 - t) ** 2 * t + 3 * b * (1 - t) * t ** 2 + t ** 3;
  let low = 0;
  let high = 1;
  for (let i = 0; i < 40; i += 1) {
    const mid = (low + high) / 2;
    if (point(y1, y2, mid) < progress) low = mid;
    else high = mid;
  }
  return point(x1, x2, (low + high) / 2);
}

const raw = {
  duration: envelopeMs,
  delay: 0,
  endDelay: 0,
  iterations: 1,
  playbackRate: 1,
};
const easingText = `cubic-bezier(${ENVELOPE.ease.join(", ")})`;

// Motion writes the height in JavaScript, once per frame, from performance.now(); the recorder pairs
// each write with that time, so the value written at `at` must be the easing's value for the elapsed
// time. The panel's opacity and filter are Web Animations created in the same commit. Frames only
// show that the written heights were painted, with no times.
export function checkHeightTiming(trace) {
  const { clicked, open, before, after, animations, writes, heights, styles, foreign } = trace;
  const opacities = animations.filter(({ property }) => property === "opacity");
  const [opacity] = opacities;
  const start = opacity?.start ?? Number.NaN;
  const initial = open ? "0px" : "auto";
  const target = open ? "auto" : "0px";
  const e = 0.5 / Math.abs(after - before);
  const progress = (height) => (height - before) / (after - before);
  const eased = writes.slice(
    Math.max(
      0,
      writes.findIndex(({ value }) => value !== initial),
    ),
  );
  const end = eased.findIndex(({ value }) => value === target);
  const moving = (end === -1 ? eased : eased.slice(0, end)).map(({ at, value }) => {
    const p = /^-?\d*\.?\d+(e-?\d+)?px$/u.test(value) ? progress(parseFloat(value)) : Number.NaN;
    const usable = p >= 0.02 && p <= 0.98;
    return {
      at: at - start,
      p,
      deviation: usable ? at - start - envelopeMs * inverseEase(p) : null,
    };
  });
  const terminalAt = end === -1 ? null : eased[end].at - start;
  const painted = heights.map(progress);
  const check = (message, ok, offending = []) =>
    assert.ok(
      ok,
      `${message}: ${JSON.stringify({
        clicked,
        opacity,
        writes: moving,
        terminal: terminalAt,
        heights,
        styles,
        foreign,
        offending,
      })}`,
    );

  check(
    "Height must ease through intermediate values",
    painted.filter((p) => p > e && p < 1 - e).length >= 2,
  );
  const fell = painted.filter((p, i) => i > 0 && p < painted[i - 1] - e);
  check("Painted height must not fall back", fell.length === 0, fell);
  const outside = painted.filter((p) => p < -e || p > 1 + e);
  check("Painted height must stay between its start and end", outside.length === 0, outside);
  check(
    "Painted height must settle at its end",
    Math.abs(painted.at(-1) - 1) <= e,
    painted.slice(-1),
  );
  check("The panel must have no CSS transition or animation", foreign.length === 0, foreign);
  const stranded = painted.filter((p, i) => styles[i] === target && Math.abs(p - 1) > e);
  check(
    "Painted height must be at its end once the target is written",
    stranded.length === 0,
    stranded,
  );

  check("The panel must have exactly one opacity fade", opacities.length === 1, opacities);
  const names = animations.map(({ property }) => property);
  check("Panel animations must not repeat a property", new Set(names).size === names.length, names);
  const every = (message, ok) =>
    check(
      message,
      animations.every(ok),
      animations.filter((item) => !ok(item)),
    );
  every(
    "Every panel animation must have a start and a creation time",
    ({ createdAt, start: at }) => Number.isFinite(createdAt) && Number.isFinite(at),
  );
  every(
    "Every panel animation must be created after the click",
    ({ createdAt }) => clicked <= createdAt,
  );
  every(
    "Every panel animation must start with the opacity fade",
    ({ start: at }) => Math.abs(at - start) <= 5,
  );
  every(
    "Every panel animation must start within 40 ms of its creation",
    ({ createdAt, start: at }) => Math.abs(createdAt - at) <= 40,
  );
  for (const [key, value] of Object.entries(raw))
    every(`Every panel animation must have ${key} ${value}`, (item) => item[key] === value);
  // The click-to-start latency measured up to 49 ms at 4x and 126 ms at 8x throttle.
  check(
    "The opacity fade must start within 200 ms of the click",
    opacity.start - clicked <= envelopeMs,
    [opacity],
  );
  check("The opacity fade must use the panel's easing", opacity.easing === easingText, [opacity]);
  check(
    "The opacity fade's keyframes must be linear",
    opacity.keyframeEasings.every((easing) => easing === "linear"),
    [opacity],
  );
  const finishes = opacity.events.filter(({ type }) => type === "finish");
  check("The opacity fade must finish exactly once", finishes.length === 1, opacity.events);
  const [done] = finishes;
  check("The opacity fade must finish at 200 ms of its own time", done.currentTime === envelopeMs, [
    done,
  ]);
  check(
    "The opacity fade must run its full 200 ms",
    done.timelineTime - start >= envelopeMs - 0.5,
    [done],
  );
  check(
    "The opacity fade must finish within 250 ms of its start",
    done.timelineTime - start <= 250,
    [done],
  );
  const cancelled = opacity.events.slice(0, opacity.events.indexOf(done));
  check(
    "The opacity fade must not be cancelled before it finishes",
    cancelled.every(({ type }) => type !== "cancel"),
    cancelled,
  );

  check("Height must end at its target value", end !== -1, writes);
  const held = eased.slice(end + 1).filter(({ value }) => value !== target);
  check("Height must stay at its target once it is written", held.length === 0, held);
  check(
    "Height must be written in px until it ends",
    moving.every(({ p }) => !Number.isNaN(p)),
    moving.filter(({ p }) => Number.isNaN(p)),
  );
  const outsideWrites = moving.filter(({ p }) => p < -e || p > 1 + e);
  check(
    "Height must stay between its start and its target",
    outsideWrites.length === 0,
    outsideWrites,
  );
  const back = moving.filter(({ p }, i) => i > 0 && p < moving[i - 1].p - e);
  check("Height must not fall back while it eases", back.length === 0, back);
  check(
    "Height must reach its target 195 to 250 ms after the fade starts",
    terminalAt >= 195 && terminalAt <= 250,
    [terminalAt],
  );
  const usable = moving.filter(({ deviation }) => deviation !== null);
  check("Height must be written at least 3 times while it eases", usable.length >= 3, usable);
  const off = usable.filter(({ deviation }) => Math.abs(deviation) > 5);
  check("Height must follow the panel's easing", off.length === 0, off);
}

async function checkToggle(trigger, panel, id, open, reduced) {
  const { result, clicked, heights, styles, foreign, writes, animations, before, after } =
    await sampleHeight(trigger, id);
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
      heights.every((height) => height === after),
      "Reduced height changes in one frame",
    );
  } else {
    checkHeightTiming({
      clicked,
      open,
      before,
      after,
      animations,
      writes,
      heights,
      styles,
      foreign,
    });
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

async function checkCalendarRegister(panel, capture) {
  const table = panel.getByRole("table", { name: "Published events", exact: true });
  await table.waitFor();
  assert.deepEqual(await table.getByRole("rowheader").allTextContents(), [
    "Synthetic note",
    "Synthetic call",
    "Synthetic review",
    "Synthetic maturity",
  ]);
  const row = table.getByRole("row").filter({
    has: panel.page().getByRole("rowheader", { name: "Synthetic note", exact: true }),
  });
  assert.equal(await row.getByRole("cell", { name: /31 Mar 2025 day/u }).count(), 1);
  assert.equal(
    await row.getByRole("button", { name: "Show sources for Synthetic note" }).count(),
    1,
  );
  // The register draws the written relevance "Wall" as "Maturity wall" (Calendar.tsx eventDisplay,
  // b4cef728e, kept by Calendar.auditFollowups.test.tsx), so the cell reads the reader's wording.
  const expected = ["Scheduled — matures", "Maturity wall"];
  const fields = await row.getByRole("cell").evaluateAll(
    (cells, expected) =>
      cells.flatMap((cell) => {
        const text = cell.textContent.trim();
        if (!expected.includes(text)) return [];
        const framed = [...cell.querySelectorAll("*")].some((node) => {
          if (node.textContent.trim() !== text) return false;
          const style = getComputedStyle(node);
          return ["Top", "Right", "Bottom", "Left"].every(
            (side) => Number.parseFloat(style[`border${side}Width`]) > 0,
          );
        });
        return [{ text, framed }];
      }),
    expected,
  );
  assert.deepEqual(
    fields.map(({ text }) => text),
    expected,
  );
  await table.screenshot({ path: capture });
  assert.ok(
    fields.filter(({ framed }) => framed).length <= 1,
    "U17-08 Calendar register repeats a bordered status frame in the same event row",
  );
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
      await page.addInitScript(`window.__s3aClock = (${installMotionClock})();`);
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
        if (section === "calendar" && !reduced) {
          await checkCalendarRegister(
            panel,
            path.join(artifacts, `${channel}-s3a-${theme}-${width}-calendar-register.png`),
          );
        }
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
