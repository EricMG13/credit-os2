import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import { ENVELOPE } from "../src/motion/tokens.ts";
import { animationCounts, installProbe, motionState, reducedState } from "./motion-probe.mjs";

const envelopeMs = ENVELOPE.duration * 1000;
const paletteRoot = ".cs-dialog";
const railRoot = ".cs-rail";
const evidenceRoot = "#main";
const query = "net leverage";
const { PNG } = createRequire(import.meta.resolve("playwright"))("playwright-core/lib/utilsBundle");

async function parkPointerClear(page) {
  const viewport = page.viewportSize();
  assert.ok(viewport, "S13 needs a fixed viewport for pointer parking");
  await page.mouse.move(viewport.width - 2, 2);
}

async function waitForRailCollapse(page) {
  const collapsed = await page.waitForFunction(
    () => {
      const content = document.querySelector(".cs-rail-content");
      return (
        content?.parentElement?.dataset.expanded === "false" &&
        Math.abs(
          content.getBoundingClientRect().width -
            parseFloat(getComputedStyle(content).getPropertyValue("--cs-rail-narrow")),
        ) <= 0.5 &&
        !content
          .getAnimations()
          .some(
            (animation) =>
              animation instanceof CSSTransition &&
              (animation.pending || animation.playState === "running"),
          )
      );
    },
    undefined,
    { timeout: 1500 },
  );
  await collapsed.dispose();
}

// Start before Playwright sends the input. Begin the probe on the first frame that sees the
// committed selection or result. Frame zero is allowed to show the intended instant change.
// Frames are timed in page time, not wall time, so a slow runner cannot fail a correct page:
// performance.now (Motion's clock) is stopped and moves 1/60 s per sampled frame. CSS and WAAPI
// animations ignore that clock, so they are held and moved by the same step.
export async function arm(page, selector, scene) {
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
      const stepMs = 1000 / 60;
      const armedAt = performance.now();
      let steps = 0;
      const pageNow = () => armedAt + steps * stepMs;
      const held = new Map();
      const nativeAnimate = Element.prototype.animate;
      const startTimeDesc = Object.getOwnPropertyDescriptor(Animation.prototype, "startTime");
      let done = false;
      let released = false;
      const holdAnimation = (animation) => {
        if (held.has(animation)) return;
        const endTime = animation.effect?.getComputedTiming().endTime;
        if (!animation.effect || !Number.isFinite(endTime)) return;
        held.set(animation, steps);
        animation.pause();
        animation.currentTime = 0;
        if (startTimeDesc?.configurable !== false && startTimeDesc?.get && startTimeDesc?.set) {
          Object.defineProperty(animation, "startTime", {
            configurable: true,
            get() {
              return startTimeDesc.get.call(this);
            },
            set(value) {
              if (released || !held.has(this)) {
                startTimeDesc.set.call(this, value);
                return;
              }
              // Keep Motion's NativeAnimationExtended from unpausing onto live document.timeline.
              this.pause();
              const elapsed = (steps - held.get(this)) * stepMs;
              if (Number.isFinite(elapsed)) this.currentTime = elapsed;
            },
          });
        }
        const nativePlay = animation.play;
        animation.play = function () {
          if (released || !held.has(this)) return nativePlay.call(this);
          this.pause();
          const elapsed = (steps - held.get(this)) * stepMs;
          if (Number.isFinite(elapsed)) this.currentTime = elapsed;
          return undefined;
        };
        queueMicrotask(() => {
          if (released || !held.has(animation)) return;
          if (animation.playState === "running" || animation.pending) {
            animation.pause();
            animation.currentTime = (steps - held.get(animation)) * stepMs;
          }
        });
      };
      const release = () => {
        if (released) return;
        released = true;
        Element.prototype.animate = nativeAnimate;
        for (const animation of held.keys()) {
          delete animation.startTime;
          delete animation.play;
          if (animation.playState === "paused") animation.play();
        }
      };
      const before = selected();
      const baseline = sampleFrame(armedAt, before);
      // An animation started while a frame is late would otherwise run on in real time until the
      // next sample. Hold each one the moment it is created.
      Element.prototype.animate = function (...args) {
        const animation = nativeAnimate.apply(this, args);
        holdAnimation(animation);
        return animation;
      };
      performance.now = pageNow;
      window.__s13Release = release;
      const advance = () => {
        steps += 1;
        for (const animation of document.getAnimations()) {
          if (!animation.effect) continue;
          const endTime = animation.effect.getComputedTiming().endTime;
          if (!Number.isFinite(endTime)) continue;
          if (!held.has(animation)) {
            if (!animation.pending && animation.playState !== "running") continue;
            held.set(animation, steps);
          }
          const elapsed = (steps - held.get(animation)) * stepMs;
          if (elapsed >= endTime) animation.finish();
          else {
            animation.pause();
            animation.currentTime = elapsed;
          }
        }
      };
      const frames = [];
      let probe;
      let probeResolved = false;
      let probeSample;
      window.__s13Frames = new Promise((resolve, reject) => {
        const fail = (error) => {
          if (done) return;
          done = true;
          release();
          reject(error);
        };
        window.__s13Abort = () => {
          if (done) return;
          done = true;
          release();
          resolve(null);
        };
        const tick = () => {
          setTimeout(() => {
            if (done) return;
            try {
              advance();
              const state = selected();
              if (frames.length || state !== before) {
                frames.push(sampleFrame(pageNow(), state));
                probe ??= window.__motionProbe
                  .sample(root, undefined, { markedOnly: true })
                  .then((sample) => {
                    probeSample = sample;
                    probeResolved = true;
                  }, fail);
              }
              if (frames.length >= 32 && window.__s13InputDone && probeResolved) {
                done = true;
                release();
                resolve({ baseline, frames, sample: probeSample });
              } else if (frames.length < 120 && pageNow() - armedAt < 2500) {
                requestAnimationFrame(tick);
              } else {
                fail(new Error(`S13 ${scene} did not settle within 120 frames / 2500 ms`));
              }
            } catch (error) {
              fail(error);
            }
          }, 0);
        };
        requestAnimationFrame(tick);
      });
    },
    { selector, scene },
  );
}

export function settleLimit(frames, start = 0, end = 0) {
  const intervals = (slice) => slice.slice(1).map(({ time }, index) => time - slice[index].time);
  const activeGap =
    end > start
      ? Math.max(...intervals(frames.slice(start, end + 1)))
      : (intervals(frames).sort((a, b) => a - b)[Math.floor((frames.length - 1) / 2)] ?? 0);
  return (Math.round(envelopeMs * 10) + Math.round(activeGap * 20)) / 10;
}

export async function measured(page, selector, scene, reduced, action, { multiStep = false } = {}) {
  await page.evaluate(() => {
    window.__s13InputDone = false;
  });
  let result;
  try {
    await arm(page, selector, scene);
    try {
      await action();
    } finally {
      if (!page.isClosed()) {
        await page.evaluate(() => {
          window.__s13InputDone = true;
        });
      }
    }
    result = await page.evaluate(() => window.__s13Frames);
  } finally {
    if (!page.isClosed()) {
      await page.evaluate(() => {
        window.__s13Abort?.();
        window.__s13Release?.();
        delete window.__s13Abort;
        delete window.__s13Release;
        delete window.__s13Frames;
        // Drop the stopped clock so the own property stops shadowing Performance.prototype.now.
        delete performance.now;
      });
    }
  }
  assert.ok(result?.sample?.settled && !result.sample.overflow, `${scene} probe must settle`);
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
    frames[settled].time - frames[committed].time <= settleLimit(frames, committed, settled),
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

async function checkPaletteShift(dialog, box) {
  const before = await dialog.evaluate((node) => {
    const input = node.querySelector('[role="combobox"]');
    const [coverage, library] = node.querySelectorAll('[role="option"]');
    const read = () => {
      // The combobox's DOM ids are positional. The keyed Library link must stay selected.
      const active = document.getElementById(input.getAttribute("aria-activedescendant"));
      const marker = library.querySelector(":scope > [data-motion]");
      if (active !== library || library.getAttribute("aria-selected") !== "true" || !marker)
        return null;
      const option = library.getBoundingClientRect();
      const rect = marker.getBoundingClientRect();
      const { opacity, transform } = getComputedStyle(marker);
      return {
        optionTop: option.top,
        markerTop: rect.top,
        dx: rect.left + (rect.width - option.width) / 2 - option.left,
        dy: rect.top + (rect.height - option.height) / 2 - option.top,
        opacity,
        atRest: transform === "none" || new DOMMatrixReadOnly(transform).isIdentity,
      };
    };
    if (coverage?.getAttribute("href") !== "/coverage" || library?.getAttribute("href") !== "/")
      throw new Error("S13 palette shift needs Coverage directly above Library");
    const baseline = read();
    const frames = [];
    let ticks = 0;
    window.__s13PaletteShift = new Promise((resolve) => {
      const tick = () => {
        // Arm before fill so the first frame with Coverage filtered out cannot be missed.
        if (frames.length || (input.value === "library" && !node.contains(coverage)))
          frames.push(read());
        // The give-up bound counts frames (150 is 2500 ms at 60 Hz), not wall time, so a slow
        // runner that still draws every frame cannot fail the proof.
        ticks += 1;
        if (frames.length === 30 || ticks >= 150) resolve(frames);
        else requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
    return baseline;
  });
  await box.fill("library");
  const frames = await box.page().evaluate(() => window.__s13PaletteShift);
  assert.equal(frames.length, 30, "palette filter must deliver 30 consecutive frames");
  for (const [index, frame] of [before, ...frames].entries()) {
    const label = index ? `palette filter frame ${index}` : "palette before filtering";
    assert.ok(frame, `${label}: Library must stay active`);
    assert.ok(frame.atRest && frame.opacity === "1", `${label}: marker must stay at rest`);
    const maxMarkerDetachPx = Math.max(Math.abs(frame.dx), Math.abs(frame.dy));
    assert.ok(maxMarkerDetachPx <= 1, `${label}: marker detached by ${maxMarkerDetachPx}px`);
    if (index) {
      assert.ok(before.optionTop - frame.optionTop >= 20, `${label}: Library must move up 20px`);
      assert.ok(
        Math.abs(frame.markerTop - before.markerTop - (frame.optionTop - before.optionTop)) <= 1,
        `${label}: marker must move with Library`,
      );
    }
  }
  await box.fill("");
  return frames.length;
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
  await parkPointerClear(page);
  if (hoverIndex === 0) {
    const library = await run(() => box.press("ArrowDown"));
    checkHighlight(library, "palette select Library", reduced, true, ids[1]);
  }
  counts.push(await checkPaletteShift(dialog, box));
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
  await parkPointerClear(page);
  await waitForRailCollapse(page);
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
  await parkPointerClear(page);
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
  await coverage.hover();
  const marker = rail.locator("[data-motion]");
  assert.equal(await coverage.locator(":scope > [data-motion]").count(), 1, "hover owns marker");
  const blank = await overlay.evaluate((content) => {
    const { left, width } = content.getBoundingClientRect();
    const listBottom = content.querySelector("ul.cs-rail-list").getBoundingClientRect().bottom;
    const footerTop = content.querySelector(".cs-rail-footer").getBoundingClientRect().top;
    const x = left + width / 2;
    const y = (listBottom + footerTop) / 2;
    const target = document.elementFromPoint(x, y);
    if (listBottom >= footerTop || !content.contains(target) || target.closest("[data-rail-key]"))
      throw new Error("S13 rail proof needs blank space between the list and footer");
    return { x, y };
  });
  await page.mouse.move(blank.x, blank.y);
  assert.ok(await library.evaluate((node) => document.activeElement === node));
  assert.equal(await library.locator(":scope > [data-motion]").count(), 1, "focus reclaims marker");
  assert.equal(await marker.count(), 1, "the rail has one marker on blank hover");
  assert.equal(await rail.getAttribute("data-expanded"), "true");
  await main.focus();
  await marker.waitFor({ state: "detached", timeout: 1500 });
  assert.equal(await marker.count(), 0, "no rail marker after blur on blank hover");
  assert.equal(await rail.getAttribute("data-expanded"), "true", "pointer is still in the rail");
  await parkPointerClear(page);
  await waitForRailCollapse(page);
  return counts;
}

export function clippedRight(clip) {
  if (clip === "none" || /^inset\(0(?:px|%)?(?: 0(?:px|%)?){0,3}\)$/u.test(clip)) return 0;
  const percent = /^inset\(0(?:px)? ([\d.]+(?:e[+-]?\d+)?)% 0(?:px)? 0(?:px)?\)/iu.exec(clip)?.[1];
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
      frames[completed].time - frames[0].time <= settleLimit(frames, 0, completed),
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

async function waitForMediaSettle(page, selector) {
  const settled = await page.waitForFunction(
    (selector) => {
      const root = document.querySelector(selector);
      if (!root) return false;
      const rail = document.querySelector(".cs-rail-content");
      return !document.getAnimations().some((animation) => {
        if (
          !(animation instanceof CSSTransition || animation instanceof CSSAnimation) ||
          (!animation.pending && animation.playState !== "running")
        )
          return false;
        const target = animation.effect?.target;
        return (
          target instanceof Element &&
          (target === rail || root.contains(target) || target.contains(root))
        );
      });
    },
    selector,
    { timeout: 1500 },
  );
  await settled.dispose();
}

async function ensureVisibleMark(page) {
  const selector = "#main mark";
  const mark = page.locator(selector).first();
  await mark.evaluate((node) => node.scrollIntoView({ block: "center", inline: "nearest" }));
  await waitForMediaSettle(page, selector);
  await waitForRailCollapse(page);
  const { markBox, railRight, viewport, unobstructed } = await mark.evaluate((node) => {
    const box = node.getBoundingClientRect();
    const center = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
    return {
      markBox: box.toJSON(),
      railRight: document.querySelector(".cs-rail-content").getBoundingClientRect().right,
      viewport: { width: innerWidth, height: innerHeight },
      unobstructed: node.contains(center),
    };
  });
  assert.ok(
    markBox.width > 0 &&
      markBox.height > 0 &&
      markBox.left >= railRight &&
      markBox.right <= viewport.width &&
      markBox.top >= 0 &&
      markBox.bottom <= viewport.height,
    "the Evidence mark must fit in the viewport to the right of the collapsed rail",
  );
  assert.ok(unobstructed, "the Evidence mark center must be unobstructed");
  return mark;
}

function pixelLuminance(image, x, y) {
  assert.ok(x >= 0 && x < image.width && y >= 0 && y < image.height, "pixel outside screenshot");
  const offset = 4 * (y * image.width + x);
  const linear = (byte) => {
    const value = byte / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  };
  return (
    0.2126 * linear(image.data[offset]) +
    0.7152 * linear(image.data[offset + 1]) +
    0.0722 * linear(image.data[offset + 2])
  );
}

function contrast(a, b) {
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

function closestLuminance(value, band) {
  return band.reduce((closest, pixel) =>
    Math.abs(value - pixel) < Math.abs(value - closest) ? pixel : closest,
  );
}

function bottomEdge(box) {
  return Math.ceil(box.y + box.height - 1e-3) - 1;
}

function edgeBand(image, x, bottom) {
  return [pixelLuminance(image, x, bottom), pixelLuminance(image, x, bottom - 1)];
}

function middleSpanContrast(box, atColumn) {
  // Compare the flat middle half, away from the rounded corners.
  const left = Math.ceil(box.x + 0.25 * box.width);
  const right = Math.floor(box.x + 0.75 * box.width);
  assert.ok(right > left, "contrast requires a nonempty middle span");
  let minimum = Infinity;
  for (let x = left; x < right; x++) {
    const fraction = (x + 0.5 - box.x) / box.width;
    minimum = Math.min(minimum, atColumn(x, fraction));
  }
  return minimum;
}

function selectionContrast(image, selected, unselected) {
  const bottom = bottomEdge(selected);
  return middleSpanContrast(selected, (x, fraction) => {
    const interior = pixelLuminance(image, x, bottom - 3);
    const [first, second] = edgeBand(image, x, bottom);
    const peak = contrast(first, interior) >= contrast(second, interior) ? first : second;
    const otherX = Math.floor(unselected.x + unselected.width * fraction);
    const inactiveBand = edgeBand(image, otherX, bottomEdge(unselected));
    // Fractional box heights can move the inactive stroke into either band row.
    return contrast(peak, closestLuminance(peak, inactiveBand));
  });
}

function evidenceContrast(image, markBox, liBox) {
  const midY = Math.floor(markBox.y + markBox.height / 2);
  const groundX = Math.ceil(liBox.x);
  const ground = Array.from({ length: 7 }, (_, i) => pixelLuminance(image, groundX + 4 + i, midY));
  return middleSpanContrast(markBox, (x) =>
    Math.max(
      ...edgeBand(image, x, bottomEdge(markBox)).map((pixel) =>
        contrast(pixel, closestLuminance(pixel, ground)),
      ),
    ),
  );
}

async function captureEvidenceContrast(page, capture, label, mark) {
  const [markBox, liBox] = await Promise.all([
    mark.boundingBox(),
    mark.locator("xpath=ancestor::li[1]").boundingBox(),
  ]);
  assert.ok(markBox && liBox, "the Evidence mark and its result row need visible boxes");
  const image = PNG.sync.read(
    await page.screenshot({ path: capture(`evidence-${label}`), scale: "css" }),
  );
  const ratio = evidenceContrast(image, markBox, liBox);
  assert.ok(ratio >= 3, `Evidence ${label}: mark contrast ${ratio.toFixed(2)}:1 < 3:1`);
  if (label === "print") {
    assert.ok(
      await mark.evaluate((host) =>
        [host, ...host.querySelectorAll("[data-motion]")].every((node) => {
          const style = getComputedStyle(node);
          const transparent =
            style.backgroundColor === "transparent" ||
            /(?:^rgba\(.*,\s*|\/\s*)0(?:\.0+)?%?\)$/u.test(style.backgroundColor);
          return transparent || style.printColorAdjust === "exact";
        }),
      ),
      "printed mark fills must use print-color-adjust: exact",
    );
  }
}

async function captureSelectionContrast(page, filename, selected, unselected) {
  assert.equal(await selected.locator(":scope > [data-motion]").count(), 1);
  assert.equal(await unselected.locator(":scope > [data-motion]").count(), 0);
  const [selectedBox, unselectedBox] = await Promise.all([
    selected.boundingBox(),
    unselected.boundingBox(),
  ]);
  assert.ok(selectedBox && unselectedBox, `${filename}: expected both item boxes`);
  const image = PNG.sync.read(await page.screenshot({ path: filename, scale: "css" }));
  const ratio = selectionContrast(image, selectedBox, unselectedBox);
  assert.ok(ratio >= 3, `${filename}: selection stroke contrast ${ratio.toFixed(2)}:1 < 3:1`);
}

async function evidencePrint(page, capture) {
  const search = page.getByRole("searchbox", { name: "Search evidence" });
  await search.fill("");
  await parkPointerClear(page);
  await waitForRailCollapse(page);
  // Hold the sweep half way, so print media is set during it on any runner. Each run starts with
  // no recorded sweeps, the hold loop is bounded and is cancelled when the scene ends.
  const maxHoldFrames = 180;
  await search.evaluate(
    (input, { halfMs, maxFrames }) => {
      window.__s13Sweeps = [];
      const token = { cancelled: false };
      window.__s13Hold = token;
      input.addEventListener(
        "input",
        () => {
          let frames = 0;
          const hold = () =>
            requestAnimationFrame(() =>
              setTimeout(() => {
                if (token.cancelled || (frames += 1) > maxFrames) return;
                const sweeps = document
                  .getAnimations()
                  .filter((animation) => animation.effect?.target?.closest("#main mark"));
                if (!sweeps.length) return hold();
                for (const sweep of sweeps) {
                  sweep.pause();
                  sweep.currentTime = halfMs;
                }
                window.__s13Sweeps = sweeps;
              }, 0),
            );
          hold();
        },
        { once: true },
      );
    },
    { halfMs: envelopeMs / 2, maxFrames: maxHoldFrames },
  );
  try {
    await search.fill(query);
    await page.waitForFunction(() => window.__s13Sweeps?.length > 0, undefined, { timeout: 3000 });
    const visibleSweep = await page.waitForFunction(
      () =>
        [...document.querySelectorAll("#main mark [data-motion], #main mark[data-motion]")].some(
          (node) => {
            const clip = getComputedStyle(node).clipPath;
            if (!clip || clip === "none") return false;
            const pattern =
              /^inset\(0(?:px|%)? ([\d.]+(?:e[+-]?\d+)?)% 0(?:px|%)? 0(?:px|%)?\)/iu;
            const match = pattern.exec(clip);
            if (!match) return false;
            const right = Number(match[1]);
            return Number.isFinite(right) && right > 0 && right < 100;
          },
        ),
      undefined,
      { timeout: 1500 },
    );
    await visibleSweep.dispose();
    await page.emulateMedia({ media: "print" });
    const { held, drawn } = await page.evaluate(() => ({
      held: window.__s13Sweeps.every((sweep) => sweep.playState === "paused"),
      drawn: [...document.querySelectorAll("#main mark")].map((mark) => {
        const element = mark.matches("[data-motion]") ? mark : mark.querySelector("[data-motion]");
        const { opacity, transform, clipPath } = getComputedStyle(element);
        return [opacity, transform, clipPath, element.getClientRects().length > 0];
      }),
    }));
    assert.ok(held, "print media must be set during the search sweep");
    assert.ok(
      drawn.length > 0 &&
        drawn.every(
          ([opacity, transform, clip, rendered]) =>
            opacity === "1" && transform === "none" && clip === "none" && rendered,
        ),
      "mid-sweep print must show all search marks, fully drawn",
    );
    await ensureVisibleMark(page);
    await page.screenshot({ path: capture("evidence-print-mid-sweep"), scale: "css" });
  } finally {
    await page.emulateMedia({ media: "screen" });
    await page.evaluate(() => {
      if (window.__s13Hold) window.__s13Hold.cancelled = true;
      window.__s13Sweeps?.forEach((sweep) => sweep.play());
      window.__s13Sweeps = [];
    });
  }
}

export async function waitForPaletteMediaAtRest(page, timeout = 6000) {
  await page.evaluate(async (timeoutMs) => {
    const nextPostRaf = () =>
      new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));
    const isAtRest = () => {
      const dialog = document.querySelector(".cs-dialog");
      if (!dialog) return false;
      const selected = dialog.querySelector('[role="option"][aria-selected="true"]');
      if (!selected?.querySelector("[data-motion]")) return false;
      const motions = [...dialog.querySelectorAll("[data-motion]")];
      const rendered = motions.filter((node) => {
        const style = getComputedStyle(node);
        return (
          style.visibility !== "hidden" &&
          style.visibility !== "collapse" &&
          style.display !== "contents" &&
          node.getClientRects().length > 0
        );
      });
      if (
        !rendered.every((node) => {
          const { opacity, transform } = getComputedStyle(node);
          return (
            opacity === "1" && (transform === "none" || new DOMMatrixReadOnly(transform).isIdentity)
          );
        })
      )
        return false;
      return !document.getAnimations().some((animation) => {
        if (!animation.pending && animation.playState !== "running") return false;
        const target = animation.effect?.target;
        return (
          target instanceof Element &&
          dialog.contains(target) &&
          (target === dialog || target.hasAttribute("data-motion"))
        );
      });
    };
    const deadline = performance.now() + timeoutMs;
    const maxFrames = 500;
    let consecutive = 0;
    let frames = 0;
    while (performance.now() < deadline && frames < maxFrames) {
      await nextPostRaf();
      frames += 1;
      consecutive = isAtRest() ? consecutive + 1 : 0;
      if (consecutive >= 2) return;
    }
    throw new Error(`Palette highlight did not settle within ${timeoutMs} ms`);
  }, timeout);
}

async function checkPrintAndForcedColors(page, capture) {
  const rail = page.getByRole("navigation", { name: "Areas" });
  const coverage = rail.getByRole("link", { name: "Coverage", exact: true });
  const runs = rail.getByRole("link", { name: "Runs", exact: true });
  for (const [label, media] of [
    ["print", { media: "print", forcedColors: "none" }],
    ["forced-colors", { media: "screen", forcedColors: "active" }],
  ]) {
    await parkPointerClear(page);
    await page.emulateMedia(media);
    const mark = await ensureVisibleMark(page);
    await captureEvidenceContrast(page, capture, label, mark);

    await coverage.hover();
    await waitForMediaSettle(page, railRoot);
    await captureSelectionContrast(page, capture(`rail-${label}`), coverage, runs);
    await parkPointerClear(page);
    await waitForRailCollapse(page);

    await page.getByRole("button", { name: /open command palette/u }).click();
    const dialog = page.getByRole("dialog", { name: "Command palette" });
    await parkPointerClear(page);
    await dialog.getByRole("combobox").press("ArrowDown");
    await waitForPaletteMediaAtRest(page);
    await waitForMediaSettle(page, paletteRoot);
    await captureSelectionContrast(
      page,
      capture(`palette-${label}`),
      dialog.getByRole("option", { selected: true }),
      dialog.getByRole("option", { selected: false }).first(),
    );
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
        await page.evaluate(() => document.fonts.ready);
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
