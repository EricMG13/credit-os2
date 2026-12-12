import { execFileSync } from "node:child_process";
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
  layout: ["transform"],
  "layout-id": ["transform"],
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
  for (const { effect } of animations) {
    if (!effect?.target || !root.contains(effect.target)) continue;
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
  const visible = afterFirst.membership.filter(
    ({ id, change }) =>
      change !== "removed" || first.find((sample) => sample.id === id)?.values.opacity !== "0",
  );
  return Object.keys(afterFirst.changed).length ||
    visible.length ||
    afterFirst.styleMutations ||
    afterFirst.svgMutations ||
    animationCount
    ? "moved"
    : "still";
}

// Installed before navigation, so the observer also sees stylesheet additions during startup.
export function installProbe(animationCounts, motionState) {
  const svgAttributes = ["d", "x", "y", "width", "height"];
  const svgNamespace = "http://www.w3.org/2000/svg";
  const diagnostics = { csp: [], styleElementsAdded: 0 };
  const ids = new WeakMap();
  let lastId = 0;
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

  function frame(root) {
    const samples = [];
    const tree = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
    for (let element = root; element && samples.length < 500; element = tree.nextNode()) {
      if (!ids.has(element)) ids.set(element, ++lastId);
      const style = getComputedStyle(element);
      const rect = element.getBoundingClientRect();
      const notRendered = notRenderedBecause(element, style, rect);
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
        for (const attr of svgAttributes) values[attr] = element.getAttribute(attr);
      }
      samples.push({
        id: ids.get(element),
        name: element.dataset.sample ?? (element.getAttribute("class") || element.localName),
        motion: element.getAttribute("data-motion"),
        hidden: element.getAttribute("hidden"),
        rendered: !notRendered,
        notRenderedBecause: notRendered,
        display: style.display,
        values,
      });
    }
    return samples;
  }

  function atRest(samples) {
    return samples.filter(({ motion, rendered, values }) => {
      if (motion === null || !rendered) return false;
      const identity =
        values.transform === "none" || new DOMMatrixReadOnly(values.transform).isIdentity;
      return values.opacity !== "1" || !identity;
    });
  }

  function frameDiff(baseline) {
    const byId = new Map(baseline.map((sample) => [sample.id, sample]));
    const values = new Map();
    const members = new Map();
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
          for (const [key, value] of Object.entries(sample.values)) {
            if (before.values[key] === value) continue;
            if (!values.has(name)) values.set(name, new Set());
            values.get(name).add(key);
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

  async function sample(root, trigger) {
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

      const before = frame(root);
      const sinceTrigger = frameDiff(before);
      const opacityFrames = [];
      const started = performance.now();
      const capture = () => {
        const time = performance.now() - started;
        const current = frame(root);
        for (const record of observer.takeRecords()) pending.push(record);
        countWrites(pending, counts);
        pending.length = 0;
        const { animationCount, instantAnimations } = animationCounts(
          document.getAnimations(),
          root,
        );
        counts.animationCount = Math.max(counts.animationCount, animationCount);
        counts.instantAnimations = Math.max(counts.instantAnimations, instantAnimations);
        sinceTrigger.compare(current);
        if (root.dataset.scene === "stagger") {
          const opacities = ["step-1", "step-2", "step-3"].map((name) => {
            const step = current.find((item) => item.name === name && item.rendered);
            return step ? Number(step.values.opacity) : null;
          });
          opacityFrames.push({ time, opacities });
        }
        return { current, animationCount };
      };
      trigger?.click();
      await nextFrame();
      const { current: first } = capture();
      // Writes taken by the first capture produced the first frame: the instant change (D724).
      const instant = { ...counts };
      const sinceFirst = frameDiff(first);
      let last = first;
      let stableFrames = 0;
      let frames = 1;
      // Keep sampling beyond the control window if a spring is still settling.
      while (frames < 120 && (frames < 30 || stableFrames < 5)) {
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
      return {
        state: motionState({ ...changes, ...counts }),
        frames,
        settled: stableFrames >= 5,
        ...changes,
        ...counts,
        before,
        first,
        last,
        afterFirst: {
          ...sinceFirst.result(),
          styleMutations: counts.styleMutations - instant.styleMutations,
          svgMutations: counts.svgMutations - instant.svgMutations,
        },
        opacityFrames,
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
    return { root, trigger };
  }

  // Watch the first full frame with the mounted matrix, including when navigation is still in flight.
  const firstPaint = new Promise((resolve, reject) => {
    const mounted = new MutationObserver(() => {
      const root = document.querySelector("[data-motion-probe-page]");
      if (!root) return;
      mounted.disconnect();
      sample(root).then(resolve, reject);
    });
    mounted.observe(document, { subtree: true, childList: true });
  });

  window.__motionProbe = {
    diagnostics,
    firstPaint,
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
      trigger.click();
      for (let count = 0; count < 12; count += 1) {
        await nextFrame();
        const samples = frame(root);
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
        )
          return samples;
      }
      throw new Error(
        "Print scene did not show a fade, transform, clip, mark and leaving element in flight",
      );
    },
    printFrame: () => frame(scene("exit").root),
  };
}

const steps = ["step-1", "step-2", "step-3"];
const sampled = (frame, name) => frame.find((item) => item.name === name);
const opaque = (sample) => sample?.rendered && sample.values.opacity === "1";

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
  if (!(starts[0] < starts[1] && starts[1] < starts[2]))
    issues.push("Expected three ordered stagger starts");
  if (!complete || complete.time > ENVELOPE.duration * 1000 + tolerance)
    issues.push("Stagger did not complete within the envelope plus one frame");
  return issues;
}

export function sceneChecks(name, result, reduced) {
  const issues = [];
  if (result.csp.length) issues.push("Content Security Policy violation");
  if (result.styleElementsAdded) issues.push("Runtime style elements added");
  const expected = controls[name];
  const { before, first, last } = result;
  if (!expected.length) {
    if (motionState(result) !== "still")
      issues.push("Expected still frames with no changed style/SVG writes or timed animations");
  } else if (reduced) {
    if (reducedState(result) !== "still")
      issues.push("Expected no change after the first post-trigger frame (D724)");
  } else {
    if (result.state !== "moved") issues.push("Expected movement");
    if (name !== "stagger") {
      // Intermediate values: the property kept changing after the first post-trigger frame (D724).
      const properties = Object.values(result.afterFirst.changed).flat();
      for (const property of expected) {
        if (!properties.includes(property)) issues.push(`No intermediate ${property} change`);
      }
    }
  }
  if (!result.settled) issues.push("Did not settle within 120 frames");
  if (!result.last.length) issues.push("No elements were sampled at rest");
  if (result.atRest.length)
    issues.push("Rendered motion element at rest lacks opacity 1 or identity transform");

  const endpoint = reduced ? first : last;
  if (["layout", "layout-id"].includes(name)) {
    const target = name === "layout" ? "tile" : "underline";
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
    if (values?.heat !== "84" || values.fill === sampled(before, "heat tile")?.values.fill)
      issues.push("Fill did not reach the changed endpoint with --heat: 84");
  }
  if (name === "stagger") {
    if (!reduced) issues.push(...staggerIssues(result.opacityFrames));
    if (steps.some((step) => !opaque(sampled(endpoint, step))))
      issues.push("Expected three fully opaque stagger items at the endpoint");
  }
  if (name === "exit") {
    if (reduced) {
      // Motion completes a 0 ms exit on the first frame and unmounts at the next commit (D724).
      const outgoing = sampled(first, "outgoing");
      if (outgoing?.rendered && outgoing.values.opacity !== "0")
        issues.push("Outgoing card was visible on the first frame");
      for (const item of ["incoming", "mark"]) {
        if (!opaque(sampled(first, item))) issues.push(`${item} was not opaque on the first frame`);
      }
    }
    if (sampled(last, "outgoing") || (!reduced && !result.changed.outgoing?.includes("opacity")))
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
    !opaque(sampled(firstPaint.last, "mount"))
  ) {
    issues.push("Default mount fade did not move and finish at opacity 1");
  }
  if (!firstPaint.settled || firstPaint.atRest.length)
    issues.push("Initial matrix did not settle at rest");
  return issues;
}

async function printCheck(page) {
  const before = await page.evaluate(() => window.__motionProbe.printStart());
  await page.emulateMedia({ media: "print" });
  const after = await page.evaluate(() => window.__motionProbe.printFrame());
  const incoming = after.find(({ name }) => name === "incoming");
  const issues = [];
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
    if (item?.display !== "none") issues.push(`Print did not hide the mounted ${role} element`);
  }
  return { before, after, issues };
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
    await page.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
    const firstPaint = await load();
    const issues = firstPaintIssues(firstPaint, reduced);
    const scenes = {};
    for (const name of Object.keys(controls)) {
      try {
        const result = await page.evaluate((scene) => window.__motionProbe.run(scene), name);
        scenes[name] = { ...result, issues: sceneChecks(name, result, reduced) };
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
    return { url, passed, firstPaint, scenes, screen, print: printResult, issues, pageErrors };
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

if (process.argv[1] === fileURLToPath(import.meta.url)) {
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
