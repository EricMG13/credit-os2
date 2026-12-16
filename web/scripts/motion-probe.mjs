import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, realpathSync } from "node:fs";
import { mkdtemp, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { parseArgs } from "node:util";
import { preview } from "vite";
import browserLauncher from "../../docs/design/preview/test-browser.cjs";
import { ENVELOPE } from "../src/motion/tokens.ts";

const web = path.resolve(import.meta.dirname, "..");
const controls = {
  layout: ["rect"],
  "layout-id": ["rect"],
  exit: ["opacity"],
  heat: ["heat", "fill"],
  bar: ["left", "width"],
  stagger: ["opacity"],
  disclosure: ["opacity"],
  static: [],
};

export function animationCounts(animations, root) {
  let animationCount = 0;
  let instantAnimations = 0;
  for (const { effect, playState, pending } of animations) {
    if (!effect?.target || !root.contains(effect.target)) continue;
    if (!pending && playState !== "running") continue;
    const { duration, activeDuration } = effect.getComputedTiming();
    if (duration > 0 || activeDuration > 0) animationCount += 1;
    else if (duration === 0 || activeDuration === 0) instantAnimations += 1;
  }
  return { animationCount, instantAnimations };
}

export function motionState({
  changed,
  membership = [],
  styleMutations = 0,
  svgMutations = 0,
  animationCount,
}) {
  return Object.keys(changed).length ||
    membership.length ||
    styleMutations ||
    svgMutations ||
    animationCount
    ? "moved"
    : "still";
}

// D724: under reduce, the change from the pre-trigger state to the first post-trigger frame is the
// intended instant change. After that frame no sampled value, rendered membership or real write may
// change, and no timed animation may run in any sampled frame. Removing an element drawn at opacity 0
// on the first frame (an exit Motion completed at 0 ms) is not a visible change.
export function reducedState({ first, afterFirst, animationCount }) {
  const transparent = new Set();
  for (const { id, parent, values } of first) {
    if (values.opacity === "0" || transparent.has(parent)) transparent.add(id);
  }
  const visible = afterFirst.membership.filter(
    ({ id, change }) => change !== "removed" || !transparent.has(id),
  );
  return Object.keys(afterFirst.changed).length ||
    visible.length ||
    afterFirst.styleMutations ||
    afterFirst.svgMutations ||
    animationCount
    ? "moved"
    : "still";
}

export async function withPrintMedia(page, readPrint) {
  try {
    await page.emulateMedia({ media: "print" });
    return await readPrint();
  } finally {
    if (!page.isClosed()) await page.emulateMedia({ media: "screen" });
  }
}

export function withDisclosurePrint(trigger, { fullHeight, open, space = false }, readPrint) {
  return withMotionPrint(
    trigger,
    { kind: "disclosure", fullHeight, open, space, envelopeMs: ENVELOPE.duration * 1000 },
    "Print did not catch two consecutive intermediate heights in the requested direction",
    readPrint,
  );
}

export function withTransformPrint(trigger, { selector, springMs }, readPrint) {
  return withMotionPrint(
    trigger,
    { kind: "transform", selector, envelopeMs: springMs },
    "Print did not catch two consecutive moving marker transforms",
    readPrint,
  );
}

async function withMotionPrint(trigger, target, missed, readPrint) {
  const page = trigger.page();
  const hold = await trigger.evaluateHandle((button, options) => {
    const { kind, fullHeight, open, selector, envelopeMs, space } = options;
    // React Aria toggles the disclosure on keyboard press start, before keyup.
    const inputEvent = space ? "keydown" : "click";
    const inputTarget = space ? window : button;
    const id = kind === "disclosure" && button.getAttribute("aria-controls");
    if (kind === "disclosure" && !id) throw new Error("Missing disclosure panel id for print");
    const originalNow = Object.getOwnPropertyDescriptor(performance, "now");
    const nativeNow = performance.now.bind(performance);
    let startedAt;
    let lastNativeTime;
    let previousPanel;
    let previousHeight;
    let heldDisclosure;
    let previousMarker;
    let previousTransform;
    let now;
    let frame;
    let task;
    let outcome;
    const intermediateHeight = (height) => height > 0.5 && height < fullHeight - 0.5;

    function moving() {
      if (kind === "transform") {
        const marker = button.querySelector(selector);
        const transform = marker && getComputedStyle(marker).transform;
        const displaced =
          transform && transform !== "none" && !new DOMMatrixReadOnly(transform).isIdentity;
        const changed =
          displaced &&
          marker === previousMarker &&
          previousTransform !== undefined &&
          transform !== previousTransform;
        previousMarker = marker;
        previousTransform = displaced ? transform : undefined;
        return changed;
      }
      const panel = document.getElementById(id);
      const height = panel?.getBoundingClientRect().height;
      const intermediate = intermediateHeight(height);
      const changed =
        intermediate &&
        panel === previousPanel &&
        previousHeight !== undefined &&
        (open ? height > previousHeight : height < previousHeight);
      previousPanel = panel;
      previousHeight = intermediate ? height : undefined;
      if (!changed) return false;
      const inlineHeight = panel.style.height;
      if (!inlineHeight.endsWith("px") || !intermediateHeight(Number(inlineHeight.slice(0, -2)))) {
        return false;
      }
      heldDisclosure = { panel, inlineHeight };
      return true;
    }

    function nextFrame() {
      frame = requestAnimationFrame(() => {
        // Read after Motion's callbacks for this frame have applied their writes.
        task = setTimeout(() => {
          const changed = moving();
          const nativeTime = nativeNow();
          if (nativeTime - startedAt >= envelopeMs) {
            outcome = "missed";
            return;
          }
          if (changed) {
            outcome = "held";
            return;
          }
          const step = Math.min(1000 / 60, nativeTime - lastNativeTime);
          now = Math.min(now + step, nativeTime);
          lastNativeTime = nativeTime;
          nextFrame();
        }, 0);
      });
    }

    function start(event) {
      if (!event.isTrusted || startedAt !== undefined) return;
      if (
        space &&
        (event.key !== " " ||
          event.repeat ||
          event.target !== button ||
          document.activeElement !== button)
      ) {
        return;
      }
      // As in S1, Motion reads performance.now() on native frames. Keep the last tick
      // fixed while the driver switches media and takes the print reading.
      startedAt = lastNativeTime = now = nativeNow();
      performance.now = () => now;
      nextFrame();
    }

    inputTarget.addEventListener(inputEvent, start, true);
    return {
      get outcome() {
        return outcome;
      },
      printElapsed() {
        // Print CSS overrides layout height, so check Motion's actual inline value.
        if (kind === "disclosure") {
          const { panel, inlineHeight } = heldDisclosure;
          if (document.getElementById(id) !== panel || panel.style.height !== inlineHeight) {
            throw new Error("Print lost the held disclosure panel or inline height");
          }
        }
        return now - startedAt;
      },
      stop() {
        inputTarget.removeEventListener(inputEvent, start, true);
        cancelAnimationFrame(frame);
        clearTimeout(task);
        if (startedAt === undefined) return;
        if (originalNow) Object.defineProperty(performance, "now", originalNow);
        else delete performance.now;
      },
    };
  }, target);

  try {
    if (target.space) await trigger.press("Space");
    else await trigger.click();
    const outcome = await page.waitForFunction((sample) => sample.outcome, hold, { timeout: 1500 });
    try {
      assert.equal(await outcome.jsonValue(), "held", missed);
    } finally {
      await outcome.dispose();
    }
    return await withPrintMedia(page, async () =>
      readPrint(await hold.evaluate((sample) => sample.printElapsed())),
    );
  } finally {
    try {
      if (!page.isClosed()) await hold.evaluate((sample) => sample.stop());
    } finally {
      await hold.dispose();
    }
  }
}

// Installed before navigation, so the observer also sees stylesheet additions during startup.
export function installProbe(animationCounts, motionState, options = {}) {
  const svgAttributes = ["d", "x", "y", "width", "height"];
  const svgNamespace = "http://www.w3.org/2000/svg";
  const layoutValues = new Set(["rect", "width", "height"]);
  // Computed (not used) values of the properties that size an element's own box.
  const sizeProperties = [
    "width",
    "height",
    "min-width",
    "min-height",
    "max-width",
    "max-height",
    "flex-basis",
    "flex-grow",
    "flex-shrink",
    "box-sizing",
    "aspect-ratio",
    "padding-top",
    "padding-right",
    "padding-bottom",
    "padding-left",
    "border-top-width",
    "border-right-width",
    "border-bottom-width",
    "border-left-width",
  ];
  const limit = 500;
  const timeCap = 2500;
  const diagnostics = { csp: [], styleElementsAdded: 0 };
  const ids = new WeakMap();
  let lastId = 0;
  let printStartedAt;
  let printEffects = [];
  const nextFrame = () =>
    new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));

  document.addEventListener("securitypolicyviolation", (event) => {
    const { effectiveDirective, blockedURI, disposition } = event;
    diagnostics.csp.push({ effectiveDirective, blockedURI, disposition });
  });
  new MutationObserver((records) => {
    for (const { addedNodes } of records) {
      for (const node of addedNodes) {
        if (!(node instanceof Element)) continue;
        diagnostics.styleElementsAdded +=
          Number(node.matches("style")) + node.querySelectorAll("style").length;
      }
    }
  }).observe(document, { subtree: true, childList: true });

  function notRenderedBecause(element, style, rect) {
    if (style.visibility === "hidden" || style.visibility === "collapse") return "visibility";
    if (style.display === "contents") return "display: contents";
    for (let node = element; node; node = node.parentElement) {
      const { display, contentVisibility } = node === element ? style : getComputedStyle(node);
      if (display === "none") return "display: none";
      if (contentVisibility === "hidden") {
        if (node !== element) return "ancestor content-visibility: hidden";
        if (!rect.width || !rect.height) return "content-visibility: hidden with zero-size box";
      }
    }
    return null;
  }

  function readElement(element) {
    if (!ids.has(element)) ids.set(element, ++lastId);
    const style = getComputedStyle(element);
    const rect = element.getBoundingClientRect();
    const notRendered = notRenderedBecause(element, style, rect);
    const motion = element.getAttribute("data-motion");
    // Typed OM gives the computed size (for example "auto" or "100%"), before layout
    // resolves it to pixels. Keep that separate from the used size reported by CSSOM.
    const computed = !notRendered && motion === null ? element.computedStyleMap?.() : undefined;
    const values = {
      transform: style.transform,
      opacity: style.opacity,
      left: style.left,
      width: style.width,
      height: style.height,
      clipPath: style.clipPath,
      heat: style.getPropertyValue("--heat").trim(),
      fill: style.backgroundColor,
      rect: notRendered ? null : `${rect.x},${rect.y},${rect.width},${rect.height}`,
    };
    if (element.namespaceURI === svgNamespace) {
      for (const attr of svgAttributes) {
        const key = { width: "attrWidth", height: "attrHeight" }[attr] ?? attr;
        values[key] = element.getAttribute(attr);
      }
    }
    return {
      id: ids.get(element),
      parent: ids.get(element.parentElement),
      name: element.dataset.sample ?? (element.getAttribute("class") || element.localName),
      motion,
      hidden: element.getAttribute("hidden"),
      rendered: !notRendered,
      notRenderedBecause: notRendered,
      display: style.display,
      inlineStyle: element.getAttribute("style"),
      declaredSize:
        computed &&
        Object.fromEntries(sizeProperties.map((name) => [name, computed.get(name)?.toString()])),
      className: element.getAttribute("class"),
      values,
    };
  }

  function frame(root) {
    const samples = [];
    const tree = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
    let element = root;
    while (element && samples.length < limit) {
      samples.push(readElement(element));
      element = tree.nextNode();
    }
    return { samples, overflow: element !== null };
  }

  function atRest(samples) {
    return samples.filter(({ motion, rendered, values }) => {
      if (motion === null || !rendered) return false;
      const identity =
        values.transform === "none" || new DOMMatrixReadOnly(values.transform).isIdentity;
      return values.opacity !== "1" || !identity;
    });
  }

  function markedSamples(root) {
    const marked = root.querySelectorAll("[data-motion]");
    const includeRoot = root.matches("[data-motion]");
    if (marked.length + Number(includeRoot) > limit)
      throw new Error("Motion sample exceeded the 500-element limit");
    const samples = Array.from(marked, readElement);
    if (includeRoot) samples.unshift(readElement(root));
    return samples;
  }

  function frameDiff(baseline) {
    const byId = new Map(baseline.map((sample) => [sample.id, sample]));
    const values = new Map();
    const members = new Map();
    const unmarked = new Set();
    function record({ id, name }, change) {
      members.set(`${id}:${change}`, { id, name, change });
    }
    return {
      compare(current) {
        const seen = new Set();
        for (const sample of current) {
          const { id, name, rendered } = sample;
          const before = byId.get(id);
          seen.add(id);
          if (rendered && !before?.rendered) record(sample, before ? "shown" : "added");
          if (!rendered && before?.rendered) record(sample, "hidden");
          if (!rendered || !before?.rendered) continue;
          if (sample.motion === null && sample.inlineStyle !== before.inlineStyle)
            unmarked.add(name);
          for (const [key, value] of Object.entries(sample.values)) {
            if (before.values[key] === value) continue;
            if (!values.has(name)) values.set(name, new Set());
            values.get(name).add(key);
            // Used sizes can change through reflow alone. A changed computed size, or
            // a class-driven size change where Typed OM is unavailable, belongs to the element.
            const ownSize = key === "width" || key === "height";
            const sizeChanged =
              ownSize &&
              (sample.declaredSize && before.declaredSize
                ? sizeProperties.some(
                    (name) => sample.declaredSize[name] !== before.declaredSize[name],
                  )
                : sample.className !== before.className);
            if (sample.motion === null && (!layoutValues.has(key) || sizeChanged))
              unmarked.add(name);
          }
        }
        for (const sample of baseline) {
          if (sample.rendered && !seen.has(sample.id)) record(sample, "removed");
        }
      },
      result() {
        return {
          changed: Object.fromEntries([...values].map(([name, keys]) => [name, [...keys]])),
          membership: [...members.values()],
          unmarked: [...unmarked],
        };
      },
    };
  }

  function countWrites(records, counts) {
    const nextValues = new Map();
    // The next record's old value is this record's new value, even for an A → B → A burst.
    for (let i = records.length - 1; i >= 0; i -= 1) {
      const { target, attributeName: attr, oldValue } = records[i];
      if (!target.isConnected || (attr !== "style" && target.namespaceURI !== svgNamespace)) {
        continue;
      }
      if (!nextValues.has(target)) nextValues.set(target, new Map());
      const attrs = nextValues.get(target);
      const value = attrs.has(attr) ? attrs.get(attr) : target.getAttribute(attr);
      if (value !== oldValue) counts[attr === "style" ? "styleMutations" : "svgMutations"] += 1;
      attrs.set(attr, oldValue);
    }
  }

  async function sample(root, trigger, { markedOnly = false } = {}) {
    const pending = [];
    const counts = { styleMutations: 0, svgMutations: 0, animationCount: 0, instantAnimations: 0 };
    const observer = new MutationObserver((records) => {
      for (const record of records) pending.push(record);
    });
    try {
      observer.observe(root, {
        subtree: true,
        attributes: true,
        attributeOldValue: true,
        attributeFilter: ["style", ...svgAttributes],
      });

      const readFrame = markedOnly
        ? () => ({ samples: markedSamples(root), overflow: false })
        : () => frame(root);
      const snapshot = readFrame();
      const before = snapshot.samples;
      let overflow = snapshot.overflow;
      const sinceTrigger = frameDiff(before);
      const opacityFrames = [];
      const observed = new Map();
      const layoutScene = root.dataset.scene === "layout" || root.dataset.scene === "layout-id";
      const unmarkedAnimations = new Set();
      const started = performance.now();
      const capture = () => {
        const time = performance.now() - started;
        const { samples: current, overflow: exceeded } = readFrame();
        overflow ||= exceeded;
        for (const record of observer.takeRecords()) pending.push(record);
        countWrites(pending, counts);
        pending.length = 0;
        const animations = document
          .getAnimations()
          .filter(({ effect }) => !markedOnly || effect?.target?.hasAttribute("data-motion"));
        const { animationCount, instantAnimations } = animationCounts(animations, root);
        if (root.dataset.scene === "disclosure") {
          for (const animation of animations) {
            const target = animation.effect?.target;
            if (
              target instanceof Element &&
              !target.hasAttribute("data-motion") &&
              animationCounts([animation], root).animationCount
            ) {
              unmarkedAnimations.add(target.dataset.sample ?? target.localName);
            }
          }
        }
        counts.animationCount = Math.max(counts.animationCount, animationCount);
        counts.instantAnimations = Math.max(counts.instantAnimations, instantAnimations);
        sinceTrigger.compare(current);
        if (root.dataset.scene === "stagger") {
          const opacities = current
            .filter(({ name, rendered }) => rendered && /^step-[1-4]$/.test(name))
            .map(({ values }) => Number(values.opacity));
          opacityFrames.push({ time, opacities });
        } else if (root.dataset.scene !== "static") {
          for (const { name, motion, rendered, values } of current) {
            if (!rendered || motion === null || (!trigger && name !== "mount")) continue;
            if (!observed.has(name)) observed.set(name, new Map());
            const properties = observed.get(name);
            for (const [key, value] of Object.entries(values)) {
              if (!properties.has(key)) properties.set(key, new Set());
              // Keep the layout path even if a spring samples beyond an endpoint.
              const samples = properties.get(key);
              if ((layoutScene && key === "rect") || samples.size < 3) samples.add(value);
            }
          }
        }
        return { current, animationCount };
      };
      const previousState = root.dataset.sceneState;
      trigger?.click();
      // The first frame whose animation-frame callback sees the commit paints it: a commit in an
      // earlier task or an earlier callback of that frame is drawn at the end of it. Capture in
      // the task after that frame. A commit made by a callback queued after this one is not seen.
      const committedFrame = () =>
        new Promise((resolve) =>
          requestAnimationFrame(() => {
            const seen = !trigger || root.dataset.sceneState !== previousState;
            setTimeout(() => resolve(seen), 0);
          }),
        );
      while (!(await committedFrame())) {
        if (performance.now() - started >= timeCap)
          throw new Error(`Motion scene ${root.dataset.scene} did not commit a new state`);
      }
      const { current: first } = capture();
      // Writes taken by the first capture produced the first frame: the instant change (D724).
      const instant = { ...counts };
      const sinceFirst = frameDiff(first);
      let last = first;
      let stableFrames = 0;
      let frames = 1;
      const firstTime = performance.now();
      // Keep sampling beyond the control window if a spring is still settling.
      while (performance.now() - firstTime < timeCap && (frames < 30 || stableFrames < 5)) {
        await nextFrame();
        const { current, animationCount } = capture();
        stableFrames =
          !animationCount && JSON.stringify(last) === JSON.stringify(current)
            ? stableFrames + 1
            : 0;
        sinceFirst.compare(current);
        last = current;
        frames += 1;
      }
      const changes = sinceTrigger.result();
      const afterFirst = sinceFirst.result();
      return {
        state: motionState({ ...changes, ...counts }),
        frames,
        settled: stableFrames >= 5,
        overflow,
        ...changes,
        ...counts,
        before,
        first,
        last,
        afterFirst: {
          ...afterFirst,
          unmarked: [...new Set([...afterFirst.unmarked, ...unmarkedAnimations])],
          styleMutations: counts.styleMutations - instant.styleMutations,
          svgMutations: counts.svgMutations - instant.svgMutations,
        },
        opacityFrames,
        observed: Object.fromEntries(
          [...observed].map(([name, properties]) => [
            name,
            Object.fromEntries([...properties].map(([key, values]) => [key, [...values]])),
          ]),
        ),
        atRest: atRest(last),
      };
    } finally {
      observer.disconnect();
    }
  }

  function scene(name) {
    const root = document.querySelector(`[data-scene="${name}"]`);
    const trigger = root?.querySelector("[data-trigger]");
    if (!trigger) throw new Error(`Missing trigger for ${name}`);
    if (root.dataset.sceneState === undefined)
      throw new Error(`Missing committed-state marker for ${name}`);
    return { root, trigger };
  }

  // Watch the first full frame with the mounted matrix, including when navigation is still in flight.
  const firstPaint = options.firstPaint
    ? new Promise((resolve, reject) => {
        const mounted = new MutationObserver(() => {
          const root = document.querySelector("[data-motion-probe-page]");
          if (!root) return;
          mounted.disconnect();
          sample(root).then(resolve, reject);
        });
        mounted.observe(document, { subtree: true, childList: true });
      })
    : undefined;

  window.__motionProbe = {
    diagnostics,
    firstPaint,
    sample,
    printIssues(root) {
      const samples = markedSamples(root);
      const issues = samples.filter(({ motion, display, rendered, values }) =>
        motion === "mark" || motion === "leaving"
          ? display !== "none"
          : rendered &&
            (values.opacity !== "1" || values.transform !== "none" || values.clipPath !== "none"),
      );
      return { printChecked: samples.length, issues };
    },
    async run(name) {
      const { root, trigger } = scene(name);
      const { styleElementsAdded, csp } = diagnostics;
      const firstEvent = csp.length;
      const result = await sample(root, trigger);
      return {
        ...result,
        csp: csp.slice(firstEvent),
        styleElementsAdded: diagnostics.styleElementsAdded - styleElementsAdded,
      };
    },
    async printStart() {
      const { root, trigger } = scene("exit");
      printStartedAt = performance.now();
      trigger.click();
      for (let count = 0; count < 12; count += 1) {
        await nextFrame();
        const { samples } = frame(root);
        const incoming = samples.find(({ name }) => name === "incoming");
        if (
          incoming &&
          Number(incoming.values.opacity) > 0 &&
          Number(incoming.values.opacity) < 1 &&
          incoming.values.transform !== "none" &&
          incoming.values.clipPath !== "none" &&
          samples.some(
            ({ motion, rendered, values }) =>
              motion === "mark" && rendered && Number(values.opacity) < 1,
          ) &&
          samples.some(({ motion, rendered }) => motion === "leaving" && rendered)
        ) {
          const target = root.querySelector('[data-sample="incoming"]');
          printEffects = document
            .getAnimations()
            .filter(
              ({ effect, playState }) => effect?.target === target && playState === "running",
            );
          return samples;
        }
      }
      throw new Error(
        "Print scene did not show a fade, transform, clip, mark and leaving element in flight",
      );
    },
    printFrame: () => frame(scene("exit").root).samples,
    // Web Animations seen on incoming at printStart: null when none (script-driven effects).
    printInFlight: () =>
      printEffects.length ? printEffects.every(({ playState }) => playState === "running") : null,
    get printElapsedMs() {
      return performance.now() - printStartedAt;
    },
  };
}

const steps = ["step-1", "step-2", "step-3", "step-4"];
const sampled = (frame, name) => frame.find((item) => item.name === name);
const opaque = (sample) => sample?.rendered && sample.values.opacity === "1";
const targets = {
  layout: "tile",
  "layout-id": "underline",
  exit: "outgoing",
  heat: "heat tile",
  bar: "bar",
  disclosure: "panel",
};

function isIntermediateRect(rect, start, end) {
  const position = (value) => value?.split(",", 2).map(Number) ?? [];
  const current = position(rect);
  const target = position(end);
  return position(start).some((from, axis) => {
    const to = target[axis];
    return current[axis] > Math.min(from, to) && current[axis] < Math.max(from, to);
  });
}

function intermediateIssues(name, expected, { before, last, observed }) {
  const target = targets[name];
  const start = sampled(before, target)?.values;
  const end = sampled(last, target)?.values;
  return expected.flatMap((property) => {
    const from = name === "disclosure" ? "0" : start?.[property];
    const to = name === "exit" ? "0" : end?.[property];
    const values = observed?.[target]?.[property] ?? [];
    const moved = values.some((value) =>
      property === "rect" ? isIntermediateRect(value, from, to) : value !== from && value !== to,
    );
    return moved ? [] : [`No intermediate ${property} value on ${target}`];
  });
}

function matchesHeatReference(fill) {
  // Independent sRGB interpolation of #739cea (84%) over #eff5ff (16%).
  const reference = [0.528784, 0.667608, 0.930824];
  const tuple = fill?.match(/^(color\(srgb |rgb\()([\d.]+)[, ]+([\d.]+)[, ]+([\d.]+)\)$/u);
  if (!tuple) return false;
  const scale = tuple[1] === "rgb(" ? 255 : 1;
  return reference.every(
    (expected, i) => Math.abs(Number(tuple[i + 2]) / scale - expected) <= 0.002,
  );
}

function staggerIssues(frames) {
  const starts = steps.map(
    (_, i) => frames.find(({ opacities }) => opacities[i] > 0 && opacities[i] < 1)?.time,
  );
  const lastIncomplete = frames.findLastIndex(({ opacities }) =>
    opacities.some((opacity) => opacity !== 1),
  );
  const complete = frames[lastIncomplete + 1];
  const intervals = frames
    .slice(1)
    .map(({ time }, i) => time - frames[i].time)
    .sort((a, b) => a - b);
  const tolerance = intervals[Math.floor(intervals.length / 2)] ?? 0;
  const issues = [];
  if (!(starts[0] < starts[1] && starts[1] < starts[2] && starts[2] === starts[3]))
    issues.push("Expected three ordered stagger starts, with item four starting with item three");
  if (!complete || complete.time > ENVELOPE.duration * 1000 + tolerance)
    issues.push("Stagger did not complete within the envelope plus one frame");
  return issues;
}

export function sceneChecks(name, result, reduced) {
  const issues = [];
  if (result.csp.length) issues.push("Content Security Policy violation");
  if (result.styleElementsAdded) issues.push("Runtime style elements added");
  const expected = controls[name === "disclosure-close" ? "disclosure" : name];
  const { before, first, last } = result;
  if (!expected.length) {
    if (motionState(result) !== "still")
      issues.push("Expected still frames with no changed style/SVG writes or timed animations");
  } else if (reduced) {
    if (reducedState(result) !== "still")
      issues.push("Expected no change after the first post-trigger frame (D724)");
  } else if (name !== "disclosure-close") {
    if (result.state !== "moved") issues.push("Expected movement");
    if (name !== "stagger") issues.push(...intermediateIssues(name, expected, result));
  }
  if (!result.settled) issues.push("Did not settle within 2.5 seconds");
  if (result.overflow) issues.push("Motion sample exceeded the 500-element limit");
  if (!result.last.length) issues.push("No elements were sampled at rest");
  if (result.atRest.length)
    issues.push("Rendered motion element at rest lacks opacity 1 or identity transform");

  const endpoint = reduced ? first : last;
  if (["layout", "layout-id"].includes(name)) {
    const target = targets[name];
    const start = sampled(before, target);
    const end = sampled(endpoint, target);
    if (!start?.rendered || !end?.rendered || end.values.rect === start.values.rect)
      issues.push("The layout did not reach a different position");
  }
  if (name === "bar") {
    const values = sampled(endpoint, "bar")?.values;
    if (values?.left !== "100px" || values.width !== "132px")
      issues.push("The bar did not reach its changed left and width");
  }
  if (name === "heat") {
    const values = sampled(endpoint, "heat tile")?.values;
    if (values?.heat !== "84" || !matchesHeatReference(values.fill))
      issues.push("Fill did not reach the 84% sRGB reference");
  }
  if (name === "stagger") {
    if (!reduced) issues.push(...staggerIssues(result.opacityFrames));
    if (steps.some((step) => !opaque(sampled(endpoint, step))))
      issues.push("Expected four fully opaque stagger items at the endpoint");
  }
  if (name === "exit") {
    if (reduced) {
      // Motion applies a seeded exit value instantly under reduce. An exit-only value can
      // instead use a 0 ms Web Animation timed from the trigger and miss this frame (D724).
      const outgoing = sampled(first, "outgoing");
      if (outgoing?.rendered && outgoing.values.opacity !== "0")
        issues.push("Outgoing card was visible on the first frame");
      for (const item of ["incoming", "mark"]) {
        if (!opaque(sampled(first, item))) issues.push(`${item} was not opaque on the first frame`);
      }
    }
    if (
      sampled(last, "outgoing") ||
      (!reduced && !result.afterFirst.changed.outgoing?.includes("opacity"))
    )
      issues.push("Outgoing card did not reach its required exit state");
  }
  if (name === "disclosure") {
    const closed = sampled(before, "panel");
    const opened = sampled(endpoint, "panel");
    if (
      closed?.hidden !== "until-found" ||
      closed.motion === null ||
      closed.rendered ||
      !closed.notRenderedBecause ||
      !opaque(opened) ||
      opened.id !== closed.id
    ) {
      issues.push(
        "Disclosure did not keep its marked panel mounted, hidden until found when closed, and rendered at opacity 1 when open",
      );
    }
  }
  if (name === "disclosure-close") {
    const closed = sampled(last, "panel");
    if (
      !opaque(sampled(before, "panel")) ||
      closed?.hidden !== "until-found" ||
      closed.rendered ||
      closed.id !== sampled(before, "panel").id
    ) {
      issues.push("Closing Disclosure did not restore its mounted hidden=until-found panel");
    }
  }
  if (name.startsWith("disclosure") && result.afterFirst.unmarked?.length)
    issues.push(`Unmarked Disclosure elements changed: ${result.afterFirst.unmarked.join(", ")}`);
  return issues;
}

export function firstPaintIssues(firstPaint, reduced) {
  const issues = [];
  if (reduced) {
    // H9: no trigger, so nothing is meant to change. Every frame equals the committed DOM, which is
    // what the browser paints first. Writes that change no sampled value may land by the first frame.
    if (
      Object.keys(firstPaint.changed).length ||
      firstPaint.membership.length ||
      reducedState(firstPaint) !== "still"
    )
      issues.push("Reduced motion moved from first paint");
    if (!opaque(sampled(firstPaint.before, "mount")) || !opaque(sampled(firstPaint.first, "mount")))
      issues.push("Reduced mount fade did not start at opacity 1");
  } else if (
    firstPaint.state !== "moved" ||
    !firstPaint.afterFirst.changed.mount?.includes("opacity") ||
    !firstPaint.observed?.mount?.opacity?.some((value) => Number(value) > 0 && Number(value) < 1) ||
    !opaque(sampled(firstPaint.last, "mount"))
  ) {
    issues.push("Default mount fade did not move and finish at opacity 1");
  }
  if (!firstPaint.settled || firstPaint.atRest.length || firstPaint.overflow)
    issues.push("Initial matrix did not settle at rest");
  return issues;
}

async function printCheck(page) {
  const before = await page.evaluate(() => window.__motionProbe.printStart());
  await page.emulateMedia({ media: "print" });
  const { after, elapsedMs, inFlight } = await page.evaluate(() => {
    const probe = window.__motionProbe;
    return {
      after: probe.printFrame(),
      elapsedMs: probe.printElapsedMs,
      inFlight: probe.printInFlight(),
    };
  });
  const incoming = after.find(({ name }) => name === "incoming");
  const issues = [];
  // Check the Web Animations seen in flight still run. Script-driven effects use the
  // ENVELOPE time bound on the page clock across the media emulation calls.
  if (!Number.isFinite(elapsedMs) || elapsedMs >= ENVELOPE.duration * 1000 || inFlight === false)
    issues.push("Print frame missed the verified mid-flight window");
  if (
    !incoming?.rendered ||
    incoming.values.opacity !== "1" ||
    incoming.values.transform !== "none" ||
    incoming.values.clipPath !== "none"
  ) {
    issues.push("Print did not reset incoming opacity, transform and clip");
  }
  for (const role of ["mark", "leaving"]) {
    const item = after.find(({ motion }) => motion === role);
    if (item && item.display !== "none")
      issues.push(`Print did not hide the mounted ${role} element`);
  }
  return { before, after, elapsedMs, inFlight, issues };
}

function classifyReduced(result) {
  return { ...result, rawState: result.state, state: reducedState(result) };
}

export async function measure(browser, url, reduced, print) {
  const page = await browser.newPage({ reducedMotion: reduced ? "reduce" : "no-preference" });
  const pageErrors = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  const load = async () => {
    await page.goto(url, { waitUntil: "load" });
    await page.locator("[data-motion-probe-page]").waitFor({ timeout: 5_000 });
    return page.evaluate(() => window.__motionProbe.firstPaint);
  };
  try {
    // Playwright serializes the initializer, so pass its helpers into the page with it.
    await page.addInitScript(
      `(${installProbe})(${animationCounts}, ${motionState}, { firstPaint: true });`,
    );
    const firstPaint = await load();
    const issues = firstPaintIssues(firstPaint, reduced);
    const scenes = {};
    for (const name of [...Object.keys(controls), "disclosure-close"]) {
      try {
        const scene = name === "disclosure-close" ? "disclosure" : name;
        const result = await page.evaluate((scene) => window.__motionProbe.run(scene), scene);
        const issues = sceneChecks(name, result, reduced);
        scenes[name] = { ...(reduced ? classifyReduced(result) : result), issues };
      } catch (error) {
        scenes[name] = { issues: [String(error)] };
      }
    }
    const screen = await page.evaluate(() => window.__motionProbe.diagnostics);
    let printResult;
    if (print) {
      try {
        await load();
        printResult = await printCheck(page);
      } catch (error) {
        printResult = { issues: [String(error)] };
      }
      try {
        printResult.diagnostics = await page.evaluate(() => window.__motionProbe?.diagnostics);
      } catch (error) {
        printResult.issues.push(`print diagnostics unavailable: ${error}`);
      }
    }
    for (const diagnostics of [screen, printResult?.diagnostics].filter(Boolean)) {
      if (diagnostics.csp.length) issues.push("Content Security Policy violation");
      if (diagnostics.styleElementsAdded) issues.push("Runtime style elements added");
    }
    if (pageErrors.length) issues.push("Uncaught page errors");
    const passed =
      !issues.length &&
      Object.values(scenes).every((scene) => !scene.issues.length) &&
      !printResult?.issues.length;
    return {
      url,
      passed,
      firstPaint: reduced ? classifyReduced(firstPaint) : firstPaint,
      scenes,
      screen,
      print: printResult,
      issues,
      pageErrors,
    };
  } finally {
    await page.close();
  }
}

function build(output, mode) {
  const args = ["build", "--config", "scripts/motion-probe.vite.config.mjs", "--mode", mode];
  execFileSync(process.execPath, ["node_modules/vite/bin/vite.js", ...args], {
    cwd: web,
    env: { ...process.env, MOTION_PROBE_OUT: output },
    stdio: ["ignore", 2, 2],
  });
}

async function run({ reduce, print }) {
  if (reduce && print) throw new Error("Run --print and --reduce separately");
  const temp = await mkdtemp(path.join(os.tmpdir(), "credit-os-motion-probe-"));
  let server;
  let browser;
  try {
    build(temp, "production");
    build(temp, "offline");
    server = await preview({
      root: path.join(temp, "served"),
      configFile: false,
      build: { outDir: "." },
      preview: { host: "127.0.0.1", port: 0, strictPort: true },
      logLevel: "silent",
    });
    const { port } = server.httpServer.address();
    const urls = [
      `http://127.0.0.1:${port}/`,
      pathToFileURL(path.join(temp, "offline/index.html")).href,
    ];
    browser = await browserLauncher.launchBrowser();
    const results = [];
    for (const target of urls) {
      try {
        results.push(await measure(browser, target, reduce, print));
      } catch (error) {
        results.push({ url: target, passed: false, error: String(error) });
      }
    }
    return { reduced: reduce, passed: results.every(({ passed }) => passed), results };
  } finally {
    try {
      const closed = await Promise.allSettled([browser?.close(), server?.close()]);
      const failed = closed.find(({ status }) => status === "rejected");
      if (failed) throw failed.reason;
    } finally {
      await rm(temp, { recursive: true, force: true });
    }
  }
}

if (
  process.argv[1] &&
  existsSync(process.argv[1]) &&
  realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)
) {
  try {
    const { values } = parseArgs({
      options: {
        reduce: { type: "boolean", default: false },
        print: { type: "boolean", default: false },
      },
    });
    const result = await run(values);
    console.log(JSON.stringify(result, null, 2));
    process.exitCode = result.passed ? 0 : 1;
  } catch (error) {
    console.log(JSON.stringify({ passed: false, error: String(error) }, null, 2));
    process.exitCode = 1;
  }
}
