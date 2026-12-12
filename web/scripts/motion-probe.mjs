import { execFileSync } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";
import { preview } from "vite";
import browserLauncher from "../../docs/design/preview/test-browser.cjs";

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

export function animationCounts(animations) {
  let animationCount = 0;
  let instantAnimations = 0;
  for (const { effect } of animations) {
    if (!effect) continue;
    const { duration, activeDuration } = effect.getComputedTiming();
    if (duration > 0 || activeDuration > 0) animationCount += 1;
    else if (duration === 0 || activeDuration === 0) instantAnimations += 1;
  }
  return { animationCount, instantAnimations };
}

export function motionState({ changed, animationCount }) {
  return Object.keys(changed).length > 0 || animationCount > 0 ? "moved" : "still";
}

// Installed before navigation, so the observer also sees stylesheet additions during startup.
function installProbe(animationCounts, motionState) {
  const selector = "[data-motion], [data-static]";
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

  function isRendered(element) {
    if (element.closest("[hidden]")) return false;
    for (let node = element; node; node = node.parentElement) {
      const { display, contentVisibility } = getComputedStyle(node);
      if (display === "none" || contentVisibility === "hidden") return false;
    }
    return true;
  }

  function frame(root) {
    return [...root.querySelectorAll(selector)].map((element) => {
      if (!ids.has(element)) ids.set(element, ++lastId);
      const style = getComputedStyle(element);
      const rendered = isRendered(element);
      const rect = rendered ? element.getBoundingClientRect() : null;
      return {
        id: ids.get(element),
        name: element.dataset.sample ?? element.className,
        motion: element.getAttribute("data-motion"),
        hidden: element.getAttribute("hidden"),
        rendered,
        display: style.display,
        values: {
          transform: style.transform,
          opacity: style.opacity,
          left: style.left,
          width: style.width,
          height: style.height,
          clipPath: style.clipPath,
          heat: style.getPropertyValue("--heat").trim(),
          fill: style.backgroundColor,
          rect: rect && `${rect.x},${rect.y},${rect.width},${rect.height}`,
        },
      };
    });
  }

  function atRest(samples) {
    return samples.filter(({ motion, rendered, values }) => {
      if (motion === null || !rendered) return false;
      const identity =
        values.transform === "none" || new DOMMatrixReadOnly(values.transform).isIdentity;
      return values.opacity !== "1" || !identity;
    });
  }

  function changedValues(previous, current, changes) {
    const byId = new Map(previous.map((sample) => [sample.id, sample]));
    for (const { id, name, rendered, values } of current) {
      const before = byId.get(id);
      if (!rendered || !before?.rendered) continue;
      for (const key of Object.keys(values)) {
        if (before.values[key] !== values[key]) (changes[name] ??= new Set()).add(key);
      }
    }
  }

  async function sample(root, trigger) {
    const before = frame(root);
    trigger?.click();
    await nextFrame();
    const first = frame(root);
    let styleMutations = 0;
    const observer = new MutationObserver((records) => {
      styleMutations += records.filter(({ target }) => target.matches(selector)).length;
    });
    observer.observe(root, { subtree: true, attributes: true, attributeFilter: ["style"] });

    const changes = Object.create(null);
    let last = first;
    let { animationCount, instantAnimations } = animationCounts(document.getAnimations());
    let stableFrames = 0;
    let frames = 1;
    try {
      // Keep sampling beyond the control window if a spring is still settling.
      while (frames < 120 && (frames < 30 || stableFrames < 5)) {
        await nextFrame();
        const current = frame(root);
        const { animationCount: timed, instantAnimations: instant } = animationCounts(
          document.getAnimations(),
        );
        animationCount = Math.max(animationCount, timed);
        instantAnimations = Math.max(instantAnimations, instant);
        stableFrames =
          !timed && JSON.stringify(last) === JSON.stringify(current) ? stableFrames + 1 : 0;
        changedValues(last, current, changes);
        last = current;
        frames += 1;
      }
    } finally {
      observer.disconnect();
    }
    const changed = Object.fromEntries(
      Object.entries(changes).map(([name, properties]) => [name, [...properties]]),
    );
    return {
      state: motionState({ changed, animationCount }),
      frames,
      settled: stableFrames >= 5,
      changed,
      styleMutations,
      animationCount,
      instantAnimations,
      before,
      first,
      last,
      atRest: atRest(last),
    };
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

function sceneChecks(name, result, reduced) {
  const issues = [];
  if (result.csp.length) issues.push("Content Security Policy violation");
  if (result.styleElementsAdded) issues.push("Runtime style elements added");
  const expected = controls[name];
  const state = reduced || expected.length === 0 ? "still" : "moved";
  if (result.state !== state) issues.push(`Expected ${state}, observed ${result.state}`);
  if (!reduced) {
    const properties = Object.values(result.changed).flat();
    for (const property of expected) {
      if (!properties.includes(property)) issues.push(`No computed ${property} change`);
    }
  }
  if (!result.settled) issues.push("Did not settle within 120 frames");
  if (!result.last.length) issues.push("No elements were sampled at rest");
  if (result.atRest.length)
    issues.push("Rendered motion element at rest lacks opacity 1 or identity transform");

  if (
    ["layout", "layout-id"].includes(name) &&
    result.last[0]?.values.rect === result.before[0]?.values.rect
  ) {
    issues.push("The layout did not reach a different position");
  }
  if (
    name === "bar" &&
    (result.last[0]?.values.left !== "100px" || result.last[0]?.values.width !== "132px")
  ) {
    issues.push("The bar did not reach its changed left and width");
  }
  if (
    name === "heat" &&
    (result.last[0]?.values.heat !== "84" ||
      result.last[0]?.values.fill === result.before[0]?.values.fill)
  ) {
    issues.push("Fill did not reach the changed endpoint with --heat: 84");
  }
  if (name === "stagger") {
    if (result.last.length !== 3) issues.push("Expected three stagger items at rest");
    if (!reduced) {
      for (const step of ["step-1", "step-2", "step-3"]) {
        if (!result.changed[step]?.includes("opacity")) issues.push(`${step} did not fade`);
      }
    }
  }
  if (
    name === "exit" &&
    (result.last.some(({ name }) => name === "outgoing") ||
      (!reduced && !result.changed.outgoing?.includes("opacity")))
  ) {
    issues.push("Outgoing card did not fade and leave the DOM in default presence mode");
  }
  if (name === "disclosure") {
    const [closed] = result.before;
    const [opened] = result.last;
    if (
      closed?.hidden !== "until-found" ||
      closed.motion === null ||
      closed.rendered ||
      !opened?.rendered ||
      opened.id !== closed.id ||
      opened.values.opacity !== "1"
    ) {
      issues.push(
        "Disclosure did not keep its marked panel mounted, hidden until found when closed, and rendered at opacity 1 when open",
      );
    }
  }
  if (name === "static" && JSON.stringify(result.before) !== JSON.stringify(result.last)) {
    issues.push("The static control changed after its trigger");
  }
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

async function measure(browser, url, reduced, print) {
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
    const issues = [];
    if (reduced && firstPaint.state !== "still")
      issues.push("Reduced motion moved from first paint");
    if (!firstPaint.settled || firstPaint.atRest.length)
      issues.push("Initial matrix did not settle at rest");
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
      printResult.diagnostics = await page.evaluate(() => window.__motionProbe?.diagnostics);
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

async function run({ url, reduce, print }) {
  if (reduce && print) throw new Error("Run --print and --reduce separately");
  if (url && !["http:", "https:", "file:"].includes(new URL(url).protocol))
    throw new Error("Use an HTTP or file URL");
  const temp = url ? undefined : await mkdtemp(path.join(os.tmpdir(), "credit-os-motion-probe-"));
  let server;
  let browser;
  try {
    let urls = [url];
    if (temp) {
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
      urls = [
        `http://127.0.0.1:${port}/`,
        pathToFileURL(path.join(temp, "offline/index.html")).href,
      ];
    }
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
      if (temp) await rm(temp, { recursive: true, force: true });
    }
  }
}

if (import.meta.main) {
  try {
    const { values } = parseArgs({
      options: {
        url: { type: "string" },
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
