import assert from "node:assert/strict";
import path from "node:path";
import { ENVELOPE } from "../src/motion/tokens.ts";
import { animationCounts, installProbe, motionState, reducedState } from "./motion-probe.mjs";

const envelopeMs = ENVELOPE.duration * 1000;
const paletteRoot = ".cs-dialog";
const railRoot = ".cs-rail";
const evidenceRoot = "#main";
const query = "net leverage";

// Start before Playwright sends the input. Begin the probe on the first frame that sees the
// committed selection or result. Frame zero is allowed to show the intended instant change.
async function arm(page, selector, scene) {
  await page.evaluate(
    ({ selector, scene }) => {
      const root = document.querySelector(selector);
      if (!root) throw new Error(`S13 scene root is missing: ${selector}`);
      const nodes = () => {
        const matches = root.querySelectorAll(scene === "evidence" ? "mark" : "[data-motion]");
        if (matches.length > 500) throw new Error("S13 exceeds the 500-element probe bound");
        return [...matches];
      };
      const id = (node) =>
        (scene === "palette" ? node?.id : node?.getAttribute("aria-label")) || null;
      const selected = () => {
        if (scene === "evidence") return nodes().length;
        if (scene === "palette")
          return root.querySelector('[role="combobox"]').getAttribute("aria-activedescendant");
        const pseudo = scene === "rail-focus" ? ":focus-visible" : ":hover";
        return id(root.querySelector(`.cs-rail-item${pseudo}`));
      };
      const sampleFrame = (time, state) => ({
        time,
        state,
        paint: nodes().map((node) => {
          const marker = node.matches("[data-motion]") ? node : node.querySelector("[data-motion]");
          if (!marker) return null;
          const host = scene === "evidence" ? node : marker.parentElement;
          const rect = marker.getBoundingClientRect();
          const target = host.getBoundingClientRect();
          const style = getComputedStyle(marker);
          return {
            owner: id(host),
            hidden: marker.getAttribute("aria-hidden"),
            y: rect.top + rect.height / 2,
            dy: rect.top + (rect.height - target.height) / 2 - target.top,
            dx: rect.left + (rect.width - target.width) / 2 - target.left,
            opacity: style.opacity,
            atRest: style.transform === "none" || new DOMMatrixReadOnly(style.transform).isIdentity,
            clip: style.clipPath,
            text: scene === "evidence" ? node.textContent : null,
          };
        }),
      });
      const before = selected();
      const baseline = sampleFrame(performance.now(), before);
      const armedAt = performance.now();
      const frames = [];
      let probe;
      window.__s13Frames = new Promise((resolve, reject) => {
        const tick = (time) => {
          try {
            const state = selected();
            if (frames.length || state !== before) {
              frames.push(sampleFrame(time, state));
              probe ??= window.__motionProbe.sample(root, undefined, { markedOnly: true });
            }
            if (frames.length === 32) {
              probe.then((sample) => resolve({ baseline, frames, sample }), reject);
            } else if (time - armedAt < 2500) {
              requestAnimationFrame(tick);
            } else {
              reject(new Error(`S13 ${scene} did not deliver 32 animation frames after input`));
            }
          } catch (error) {
            reject(error);
          }
        };
        requestAnimationFrame(tick);
      });
    },
    { selector, scene },
  );
}

function settleLimit(frames) {
  const intervals = frames
    .slice(1)
    .map(({ time }, index) => time - frames[index].time)
    .sort((a, b) => a - b);
  return envelopeMs + 2 * intervals[Math.floor(intervals.length / 2)];
}

async function measured(page, selector, scene, reduced, action, { multiStep = false } = {}) {
  await arm(page, selector, scene);
  await action();
  const result = await page.evaluate(() => window.__s13Frames);
  assert.ok(result.sample.settled && !result.sample.overflow, `${scene} probe must settle`);
  assert.deepEqual(
    result.sample.atRest,
    [],
    `${scene} must finish at opacity 1, transform identity`,
  );
  if (reduced && multiStep) {
    // Later inputs can move the highlight instantly while the sequence is being sampled.
    assert.equal(result.sample.animationCount, 0, `${scene} must not animate during rapid input`);
    const after = await page
      .locator(selector)
      .evaluate((root) => window.__motionProbe.sample(root, undefined, { markedOnly: true }));
    assert.ok(after.settled && !after.overflow, `${scene} post-input probe must settle`);
    assert.deepEqual(after.before, result.sample.last, `${scene} moved between probes`);
    assert.equal(after.state, "still", `${scene} moved after rapid input`);
  } else if (reduced) {
    assert.equal(reducedState(result.sample), "still", `${scene} under reduced motion`);
  }
  return { ...result, multiStep };
}

function checkHighlight({ baseline, frames, sample, multiStep }, label, reduced, moves, expected) {
  for (const frame of frames) {
    assert.equal(frame.paint.length, 1, `${label} should show one highlight in every frame`);
    assert.ok(frame.paint[0]?.owner, `${label} is missing its highlight host`);
    assert.equal(frame.paint[0].hidden, "true");
    assert.equal(frame.paint[0].owner, frame.state, `${label} highlight trails the active item`);
  }
  const final = frames.at(-1);
  if (expected !== undefined) assert.equal(final.state, expected, label);
  const target = final.paint[0];
  const seated = (frame) => {
    const marker = frame.paint[0];
    return (
      Math.abs(marker.dx) <= 1 &&
      Math.abs(marker.dy) <= 1 &&
      marker.atRest &&
      marker.opacity === "1"
    );
  };
  assert.ok(seated(final), `${label} did not settle inside its item`);
  const settled =
    frames.findLastIndex((frame) => frame.state !== final.state || !seated(frame)) + 1;
  const committed = frames.findLastIndex((frame) => frame.state !== final.state) + 1;
  assert.ok(
    frames[settled].time - frames[committed].time <= settleLimit(frames),
    `${label} did not settle in 200 ms plus two measured frames`,
  );
  if (moves && !reduced) {
    const start = baseline.paint[0].y;
    const low = Math.min(start, target.y) + 1;
    const high = Math.max(start, target.y) - 1;
    assert.ok(
      frames.some(({ paint }) => paint[0].y > low && paint[0].y < high && !paint[0].atRest),
      `${label} did not travel between items`,
    );
  }
  if (reduced) assert.ok(frames.every(seated), `${label} was offset under reduced motion`);
  if (reduced && multiStep) {
    assert.ok(
      frames
        .slice(committed)
        .every(({ paint }) => paint[0].y === target.y && paint[0].owner === final.state),
      `${label} drifted after the final selection under reduced motion`,
    );
  }
  return sample.frames;
}

async function paletteProof(page, reduced) {
  const dialog = page.getByRole("dialog", { name: "Command palette" });
  const box = dialog.getByRole("combobox");
  const options = dialog.getByRole("option");
  const run = (action, measurement) =>
    measured(page, paletteRoot, "palette", reduced, action, measurement);
  const opened = await run(() =>
    page.keyboard.press(process.platform === "darwin" ? "Meta+k" : "Control+k"),
  );
  assert.ok((await options.count()) >= 4, "palette proof needs at least four real options");
  const ids = await options.evaluateAll((items) => items.map((option) => option.id));
  const counts = [checkHighlight(opened, "palette open", reduced, false, ids[0])];
  for (const index of [1, 2]) {
    const moved = await run(() => box.press("ArrowDown"));
    counts.push(checkHighlight(moved, `palette ArrowDown to ${index}`, reduced, true, ids[index]));
  }
  const rapid = await run(
    async () => {
      for (const index of [3, 4 % ids.length, 5 % ids.length]) {
        await page.keyboard.press("ArrowDown");
        assert.equal(
          await box.getAttribute("aria-activedescendant"),
          ids[index],
          "rapid ArrowDown",
        );
        assert.equal(await options.nth(index).locator(":scope > [data-motion]").count(), 1);
      }
    },
    { multiStep: true },
  );
  counts.push(checkHighlight(rapid, "palette rapid arrows", reduced, false, ids[5 % ids.length]));
  const hoverIndex = 5 % ids.length === 0 ? 1 : 0;
  const hovered = await run(() => options.nth(hoverIndex).hover());
  counts.push(checkHighlight(hovered, "palette pointer", reduced, true, ids[hoverIndex]));
  await page.mouse.move(1, 1);
  // Move the containing box independently of selection. The marker must remain seated.
  const shift = await dialog.evaluate((node) => {
    const marker = node.querySelector('[role="option"][aria-selected="true"] > [data-motion]');
    const y = (element) => element.getBoundingClientRect().top;
    const previous = [y(node), y(marker.parentElement), y(marker)];
    node.style.marginTop = `${parseFloat(getComputedStyle(node).marginTop) + 12}px`;
    return [y(node), y(marker.parentElement), y(marker)].map(
      (value, index) => value - previous[index],
    );
  });
  assert.ok(Math.abs(shift[0]) > 1, "the palette layout shift must actually move the dialog");
  assert.ok(
    shift.every((delta) => Math.abs(delta - shift[0]) <= 1),
    "palette marker detached",
  );
  await dialog.evaluate((node) => node.style.removeProperty("margin-top"));
  return counts;
}

async function railProof(page, reduced) {
  const rail = page.getByRole("navigation", { name: "Areas" });
  const overlay = rail.locator(".cs-rail-content");
  const home = rail.getByRole("link", { name: "Credit OS home" });
  const coverage = rail.getByRole("link", { name: "Coverage", exact: true });
  const library = rail.getByRole("link", { name: "Library", exact: true });
  const main = page.locator("#main");
  const box = (locator) => locator.evaluate((node) => node.getBoundingClientRect().toJSON());
  const mainFootprint = async () => {
    const { x, width } = await box(main);
    return { x, width };
  };
  const mainBefore = await mainFootprint();
  const narrow = (await box(overlay)).width;
  const pointer = (action) => measured(page, railRoot, "rail-pointer", reduced, action);
  const focus = (action) => measured(page, railRoot, "rail-focus", reduced, action);
  const counts = [
    checkHighlight(
      await pointer(() => coverage.hover()),
      "rail initial hover",
      reduced,
      false,
      "Coverage",
    ),
    checkHighlight(
      await pointer(() => library.hover()),
      "rail pointer travel",
      reduced,
      true,
      "Library",
    ),
  ];
  assert.equal(await rail.getAttribute("data-expanded"), "true");
  assert.equal(await rail.getAttribute("data-pinned"), "false");
  assert.ok((await box(overlay)).width > narrow, "hover must widen the overlay");
  assert.deepEqual(await mainFootprint(), mainBefore, "rail hover must not shift the reader");
  await page.mouse.move((await box(main)).right - 1, 2);
  await rail.locator("[data-motion]").waitFor({ state: "detached" });
  // Establish keyboard modality, then traverse actual browser tab stops.
  await page.keyboard.press("Tab");
  await home.focus();
  counts.push(
    checkHighlight(
      await focus(() => page.keyboard.press("Tab")),
      "rail Tab to Coverage",
      reduced,
      false,
      "Coverage",
    ),
    checkHighlight(
      await focus(() => page.keyboard.press("Tab")),
      "rail Tab to Library",
      reduced,
      true,
      "Library",
    ),
  );
  assert.deepEqual(await mainFootprint(), mainBefore, "rail focus must not shift the reader");
  await main.focus();
  await rail.locator("[data-motion]").waitFor({ state: "detached" });
  return counts;
}

function clippedRight(clip) {
  if (clip === "none" || /^inset\(0(?:px|%)?(?: 0(?:px|%)?){0,3}\)$/u.test(clip)) return 0;
  const percent = /^inset\(0(?:px)? ([\d.]+)% 0(?:px)? 0(?:px)?\)/u.exec(clip)?.[1];
  assert.ok(percent !== undefined, `unexpected sweep clip: ${clip}`);
  return Number(percent);
}

async function evidenceProof(page, reduced) {
  const search = page.getByRole("searchbox", { name: "Search evidence" });
  const { frames, sample } = await measured(page, evidenceRoot, "evidence", reduced, () =>
    search.fill(query),
  );
  const final = frames.at(-1).paint;
  const words = final.map((marker) => marker?.text.toLowerCase());
  assert.ok(
    words.includes("net") && words.includes("leverage"),
    "published fixture needs both query words",
  );
  for (const index of final.keys()) {
    const clips = frames.map(({ paint }) => {
      assert.equal(paint.length, final.length, "the result count changed during the sweep");
      assert.ok(paint[index], "every rendered mark needs its sweep element");
      if (reduced) {
        assert.ok(
          paint[index].atRest && paint[index].opacity === "1",
          "search mark moved or faded under reduced motion",
        );
      }
      return clippedRight(paint[index].clip);
    });
    const completed = clips.findLastIndex((clip) => clip !== 0) + 1;
    assert.ok(completed < frames.length, "the search tint must be fully revealed");
    assert.ok(
      frames[completed].time - frames[0].time <= settleLimit(frames),
      "search tint took over 200 ms plus two measured frames",
    );
    if (reduced)
      assert.equal(completed, 0, "reduced search tint must be fully revealed in frame one");
    else {
      assert.ok(
        clips.some((clip) => clip > 0 && clip < 100),
        "search tint did not sweep",
      );
      assert.ok(
        clips.every((clip, index) => index === 0 || clip <= clips[index - 1]),
        "search tint restarted",
      );
    }
  }
  return sample.frames;
}

// Measure painted fills, borders and outlines against the actual inactive ground. Canvas
// normalizes modern CSS and forced-colour values to sRGB; alpha is composited before comparison.
async function checkContrast(subject, inactive, print) {
  const reference = await inactive.elementHandle();
  try {
    const { ratio, exact, stroke } = await subject.evaluate((host, other) => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 1;
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      const paint = (color) => {
        ctx.fillStyle = color;
        ctx.fillRect(0, 0, 1, 1);
      };
      function luminance() {
        const pixel = ctx.getImageData(0, 0, 1, 1).data;
        return [0.2126, 0.7152, 0.0722].reduce((sum, weight, index) => {
          const v = pixel[index] / 255;
          return sum + weight * (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
        }, 0);
      }
      function ground(node) {
        ctx.clearRect(0, 0, 1, 1);
        paint("Canvas");
        const layers = [];
        for (let at = node; at; at = at.parentElement)
          layers.unshift(getComputedStyle(at).backgroundColor);
        for (const layer of layers) paint(layer);
      }
      ground(other);
      const idle = luminance();
      function contrast(color) {
        ground(other);
        paint(color);
        const active = luminance();
        return (Math.max(idle, active) + 0.05) / (Math.min(idle, active) + 0.05);
      }
      const marker = host.querySelector("[data-motion]") ?? host;
      for (const node of [host, marker]) {
        const style = getComputedStyle(node);
        if (
          style.visibility !== "visible" ||
          style.opacity !== "1" ||
          !node.getClientRects().length
        ) {
          throw new Error("The contrast indicator must be rendered at rest");
        }
      }
      const strokes = [
        ["borderTopStyle", "borderTopWidth", "borderTopColor"],
        ["borderRightStyle", "borderRightWidth", "borderRightColor"],
        ["borderBottomStyle", "borderBottomWidth", "borderBottomColor"],
        ["borderLeftStyle", "borderLeftWidth", "borderLeftColor"],
        ["outlineStyle", "outlineWidth", "outlineColor"],
      ];
      const styles = [getComputedStyle(host), getComputedStyle(marker)];
      const stroke = Math.max(
        1,
        ...styles.flatMap((style) =>
          strokes
            .filter(
              ([kind, width]) =>
                !["hidden", "none"].includes(style[kind]) && parseFloat(style[width]) > 0,
            )
            .map(([, , color]) => contrast(style[color])),
        ),
      );
      const fills = styles.map((style) => ({
        contrast: contrast(style.backgroundColor),
        exact: style.printColorAdjust === "exact",
      }));
      return {
        ratio: Math.max(stroke, ...fills.map((fill) => fill.contrast)),
        exact: fills.some((fill) => fill.exact && fill.contrast >= 3),
        stroke,
      };
    }, reference);
    assert.ok(ratio >= 3, `highlight contrast ${ratio.toFixed(2)}:1 is below 3:1`);
    if (print && stroke < 3) assert.ok(exact, "printed fills must use print-color-adjust: exact");
    return ratio;
  } finally {
    await reference.dispose();
  }
}

async function evidencePrint(page, capture) {
  const search = page.getByRole("searchbox", { name: "Search evidence" });
  await search.fill("");
  await search.evaluate((input) => {
    input.addEventListener(
      "input",
      () => {
        window.__s13PrintStart = performance.now();
      },
      { once: true },
    );
  });
  await search.fill(query);
  const visibleSweep = await page.waitForFunction(
    () =>
      [...document.querySelectorAll("#main mark [data-motion], #main mark[data-motion]")].some(
        (node) => {
          const right = parseFloat(getComputedStyle(node).clipPath.split(" ")[1]);
          return right > 0 && right < 100;
        },
      ),
    undefined,
    { timeout: 1500 },
  );
  await visibleSweep.dispose();
  await page.emulateMedia({ media: "print" });
  try {
    const { elapsed, drawn } = await page.evaluate(() => ({
      elapsed: performance.now() - window.__s13PrintStart,
      drawn: [...document.querySelectorAll("#main mark")].map((mark) => {
        const element = mark.matches("[data-motion]") ? mark : mark.querySelector("[data-motion]");
        const { opacity, transform, clipPath } = getComputedStyle(element);
        return [opacity, transform, clipPath, element.getClientRects().length > 0];
      }),
    }));
    assert.ok(elapsed < envelopeMs, "print media must be set during the search sweep");
    assert.ok(
      drawn.length > 0 &&
        drawn.every(
          ([opacity, transform, clip, rendered]) =>
            opacity === "1" && transform === "none" && clip === "none" && rendered,
        ),
      "mid-sweep print must show all search marks, fully drawn",
    );
    await page.screenshot({ path: capture("evidence-print-mid-sweep") });
  } finally {
    await page.emulateMedia({ media: "screen" });
  }
}

async function checkPrintAndForcedColors(page, capture) {
  for (const [label, media] of [
    ["print", { media: "print", forcedColors: "none" }],
    ["forced-colors", { media: "screen", forcedColors: "active" }],
  ]) {
    await page.emulateMedia(media);
    const mark = page.locator("#main mark").first();
    await checkContrast(mark, mark.locator("xpath=.."), label === "print");
    await page.screenshot({ path: capture(`evidence-${label}`) });
    await page.getByRole("button", { name: /open command palette/u }).click();
    const dialog = page.getByRole("dialog", { name: "Command palette" });
    await page.mouse.move(1, 1);
    await dialog.getByRole("combobox").press("ArrowDown");
    await dialog.evaluate((node) =>
      window.__motionProbe.sample(node, undefined, { markedOnly: true }),
    );
    await checkContrast(
      dialog.getByRole("option", { selected: true }),
      dialog.getByRole("option", { selected: false }).first(),
      label === "print",
    );
    await page.screenshot({ path: capture(`palette-${label}`) });
    await page.keyboard.press("Escape");
  }
  await page.emulateMedia({ media: "screen", forcedColors: "none" });
}

// Call from the per-browser connected proof with its offline guard and published Northbridge run.
export async function checkMotionS13({ context, endpoint, run, artifacts, channel }) {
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
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
        await page.addInitScript(
          `if (!window.__motionProbe) (${installProbe})(${animationCounts}, ${motionState});`,
        );
        await page.addInitScript((theme) => localStorage.setItem("credit-os:theme", theme), theme);
        await page.goto(new URL(`/report/${encodeURIComponent(run)}#evidence`, endpoint).href);
        await page.locator(`html[data-theme="${theme}"]`).waitFor();
        await page.getByRole("link", { name: "Find a figure", exact: true }).click();
        const rail = await railProof(page, reduced);
        const palette = await paletteProof(page, reduced);
        await page.keyboard.press("Escape");
        const evidence = await evidenceProof(page, reduced);
        if (!reduced && theme === "light" && width === 1440) {
          const capture = (name) => path.join(artifacts, `${channel}-s13-${name}.png`);
          await evidencePrint(page, capture);
          await checkPrintAndForcedColors(page, capture);
        }
        const final = await page.evaluate(() =>
          window.__motionProbe.sample(document.body, undefined, { markedOnly: true }),
        );
        assert.ok(final.settled && !final.overflow);
        assert.deepEqual(final.atRest, [], "all rendered motion elements must finish at rest");
        const { csp, styleElementsAdded } = await page.evaluate(
          () => window.__motionProbe.diagnostics,
        );
        assert.deepEqual(csp, []);
        assert.equal(styleElementsAdded, 0);
        readings.push({
          theme,
          width,
          reduced,
          frames: { rail, palette, evidence },
          csp,
          styleElementsAdded,
        });
      } finally {
        await page.close();
      }
    }
  }
  return readings;
}
