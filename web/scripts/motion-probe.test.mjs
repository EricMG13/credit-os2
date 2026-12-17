import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import { JSDOM } from "jsdom";
import {
  animationCounts,
  firstPaintIssues,
  installProbe,
  measure,
  motionState,
  reducedState,
  sceneChecks,
  withDisclosurePrint,
  withTransformPrint,
} from "./motion-probe.mjs";

const animationRoot = JSDOM.fragment("<section></section>").firstElementChild;
const transformTarget = { selector: '[aria-current="page"] [data-motion]', springMs: 500 };
const identity = "matrix(1, 0, 0, 1, 0, 0)";

function disclosurePrintFixture(heightAt, screenError) {
  return printFixture({ heightAt, screenError });
}

function printFixture({ heightAt, transformAt, onPrint, screenError, afterSpace }) {
  const startedAt = 1000;
  let wall = startedAt;
  let listener;
  let focused;
  let frame;
  let task;
  let handles = 0;
  const modes = [];
  const frames = [];
  const performance = Object.create({
    now() {
      assert.equal(this, performance, "the native clock keeps its receiver");
      return wall;
    },
  });
  const document = JSDOM.fragment(
    '<button aria-controls="panel"><span data-motion></span></button><div id="panel" data-motion></div>',
  );
  const button = document.firstElementChild;
  Object.defineProperty(document, "activeElement", { get: () => focused });
  const panel = document.getElementById("panel");
  // JSDOM has no layout. Derive the sampled screen box from each actual inline write.
  panel.getBoundingClientRect = () => ({ height: Number.parseFloat(panel.style.height) });
  const paintPanel = () => {
    if (heightAt) {
      panel.style.height = `${heightAt(performance.now() - startedAt, wall - startedAt)}px`;
    }
  };
  const marker = button.firstElementChild;
  if (transformAt) marker.style.transform = transformAt(0);
  const paintMarker = () => {
    if (transformAt) marker.style.transform = transformAt(performance.now() - startedAt);
  };
  const getComputedStyle = (node) => {
    assert.equal(node, marker);
    return { transform: modes.at(-1) === "print" ? "none" : node.style.transform };
  };
  const inputListeners = {
    addEventListener(type, start, capture) {
      assert.equal(capture, true);
      assert.equal(listener, undefined);
      assert.equal(this, type === "keydown" ? window : button);
      listener = { type, start, target: this };
    },
    removeEventListener(type, start, capture) {
      assert.equal(capture, true);
      assert.deepEqual(listener, { type, start, target: this });
      listener = undefined;
    },
  };
  const window = { ...inputListeners };
  Object.assign(button, inputListeners);
  function dispatch(type, event) {
    if (listener?.type === type) listener.start({ target: button, ...event });
  }
  const sandbox = {
    document,
    window,
    DOMMatrixReadOnly: function FixtureMatrix(value) {
      assert.match(value, /^matrix\(1, 0, 0, 1, \d+, 0\)$/u);
      return { isIdentity: value === identity };
    },
    getComputedStyle,
    performance,
    requestAnimationFrame: (next) => (frame = next),
    cancelAnimationFrame(pendingFrame) {
      if (frame === pendingFrame) frame = undefined;
    },
    setTimeout: (next) => (task = next),
    clearTimeout(pendingTask) {
      if (task === pendingTask) task = undefined;
    },
  };
  const page = {
    isClosed: () => false,
    emulateMedia: async ({ media }) => {
      modes.push(media);
      wall += 500;
      paintMarker();
      if (media === "print") {
        paintPanel();
        onPrint?.(panel);
      }
      if (media === "screen" && screenError) throw screenError;
    },
    waitForFunction: (read, hold) => {
      handles += 1;
      return { jsonValue: () => read(hold.sample), dispose: () => (handles -= 1) };
    },
  };
  function runFrame() {
    const run = frame;
    frame = undefined;
    run();
  }
  function paintFrames() {
    // One delayed frame, then 250 Hz native frames through the sampling deadline.
    const firstIntervals = [0, 24];
    const frameLimit = transformAt ? 125 : 60;
    for (let tick = 0; frame && tick < frameLimit; tick++) {
      wall += firstIntervals[tick] ?? 4;
      runFrame();
      const before = performance.now();
      paintMarker();
      paintPanel();
      const height = heightAt && panel.getBoundingClientRect().height;
      const inlineHeight = panel.style.height;
      const transform = transformAt && getComputedStyle(marker).transform;
      const read = task;
      task = undefined;
      read();
      frames.push({ wall, height, inlineHeight, transform, before, after: performance.now() });
    }
  }
  const trigger = {
    page: () => page,
    evaluateHandle: (setup, args) => {
      const sample = runInNewContext(`(${setup})(button, args)`, { ...sandbox, button, args });
      handles += 1;
      return { sample, evaluate: (read) => read(sample), dispose: () => (handles -= 1) };
    },
    click: () => {
      dispatch("click", { isTrusted: false });
      assert.equal(Object.hasOwn(performance, "now"), false);
      dispatch("click", { isTrusted: true });
      button.setAttribute("aria-current", "page");
      paintFrames();
    },
    press(key) {
      assert.equal(key, "Space");
      const space = { key: " ", isTrusted: true };
      for (const [type, event, activeElement = button] of [
        ["keyup", space],
        ["keydown", { ...space, isTrusted: false }],
        ["keydown", { ...space, key: "Enter" }],
        ["keydown", { ...space, target: marker }],
        ["keydown", { ...space, repeat: true }],
        ["keydown", space, null],
      ]) {
        focused = activeElement;
        dispatch(type, event);
        assert.equal(Object.hasOwn(performance, "now"), false);
        assert.equal(frame, undefined);
      }
      focused = button;
      dispatch("keydown", space);
      // React Aria's press-start handler toggles the panel on keydown, before keyup.
      assert.equal(Object.hasOwn(performance, "now"), true);
      assert.ok(frame);
      afterSpace?.(runFrame);
      paintFrames();
    },
  };
  return {
    trigger,
    panel,
    frames,
    modes,
    performance,
    inlineTransform: () => marker.style.transform,
    computedTransform: () => getComputedStyle(marker).transform,
    paintMarker,
    pendingHandles: () => handles,
    nativeNow: () => wall,
    pending: () => [listener, frame, task],
  };
}

test("disclosure print holds through 500 ms of driver latency and releases on read failure", async () => {
  const fixture = disclosurePrintFixture((elapsed) => Math.min(100, elapsed));
  const { trigger, panel, frames, modes, performance, nativeNow, pending } = fixture;
  const readError = new Error("print read failed");
  let heldAt;
  await assert.rejects(
    withDisclosurePrint(trigger, { fullHeight: 100, open: true }, (elapsed) => {
      const [previous, held] = frames.slice(-2);
      assert.ok(previous.height > 0.5 && held.height > previous.height && held.height < 99.5);
      heldAt = performance.now();
      assert.equal(heldAt, held.before);
      assert.equal(elapsed, heldAt - 1000);
      assert.equal(panel.getBoundingClientRect().height, held.height);
      assert.equal(nativeNow(), held.wall + 500);
      throw readError;
    }),
    (error) => error === readError,
  );
  assert.equal(frames[2].wall - frames[1].wall, 4);
  let previousWall = 1000;
  for (const { wall, before, after } of frames) {
    assert.ok(after >= before && after <= wall, "the sampled clock cannot outrun native time");
    assert.ok(after - before <= wall - previousWall, "each tick is capped by native elapsed time");
    previousWall = wall;
  }
  assert.deepEqual(modes, ["print", "screen"]);
  assert.equal(Object.hasOwn(performance, "now"), false);
  assert.equal(performance.now(), frames.at(-1).wall + 1000);
  assert.ok(performance.now() >= heldAt && performance.now() === nativeNow());
  assert.deepEqual(pending(), [undefined, undefined, undefined]);
});

for (const loseHeight of [false, true]) {
  test(`Space disclosure print ${loseHeight ? "rejects" : "reads"} the height after driver latency`, async () => {
    const readError = new Error("print read failed");
    const fixture = printFixture({
      heightAt: (elapsed) => Math.min(100, Math.floor(elapsed * 2) / 2),
      onPrint(panel) {
        assert.equal(nativeNow(), frames.at(-1).wall + 500);
        assert.equal(panel.style.height, "20.5px");
        if (loseHeight) panel.style.height = "21px";
      },
    });
    const { trigger, panel, frames, modes, performance, nativeNow, pending, pendingHandles } =
      fixture;
    trigger.click = () => assert.fail("Space must work without a click");
    const reading = withDisclosurePrint(
      trigger,
      { fullHeight: 100, open: true, space: true },
      (elapsed) => {
        assert.equal(
          loseHeight,
          false,
          "a different inline height must reject before reading print",
        );
        assert.equal(elapsed, frames.at(-1).before - 1000);
        assert.equal(panel.style.height, "20.5px");
        throw readError;
      },
    );
    await assert.rejects(
      reading,
      loseHeight
        ? /Print lost the held disclosure panel or inline height/u
        : (error) => error === readError,
    );
    assert.deepEqual(
      frames.map(({ inlineHeight }) => inlineHeight),
      ["0px", "0px", "16.5px", "20.5px"],
    );
    assert.ok(frames.at(-1).wall - 1000 < 200);
    assert.deepEqual(modes, ["print", "screen"]);
    assert.equal(Object.hasOwn(performance, "now"), false);
    assert.equal(performance.now(), nativeNow());
    assert.deepEqual(pending(), [undefined, undefined, undefined]);
    assert.equal(pendingHandles(), 0);
  });
}

for (const pendingWork of ["frame", "task"]) {
  test(`Space disclosure print cancels a pending ${pendingWork} when input fails`, async () => {
    const inputError = new Error("input failed after keydown");
    const { trigger, modes, performance, nativeNow, pending, pendingHandles } = printFixture({
      afterSpace(runFrame) {
        if (pendingWork === "task") runFrame();
        throw inputError;
      },
    });
    await assert.rejects(
      withDisclosurePrint(trigger, { fullHeight: 100, open: true, space: true }, () =>
        assert.fail("Unexpected print reading"),
      ),
      (error) => error === inputError,
    );
    assert.deepEqual(modes, []);
    assert.equal(Object.hasOwn(performance, "now"), false);
    assert.equal(performance.now(), nativeNow());
    assert.deepEqual(pending(), [undefined, undefined, undefined]);
    assert.equal(pendingHandles(), 0);
  });
}

for (const [label, changePanel] of [
  ["reads the held panel", undefined],
  ["rejects a panel that settles open", (panel) => (panel.style.height = "auto")],
  ["rejects a panel that settles closed", (panel) => (panel.style.height = "0px")],
  ["rejects a same-ID replacement", (panel) => panel.replaceWith(panel.cloneNode())],
  ["rejects a missing panel", (panel) => panel.remove()],
  ["rejects a different intermediate height", (panel) => (panel.style.height = "21px")],
]) {
  test(`disclosure print ${label} after 500 ms of emulation latency`, async () => {
    const fixture = printFixture({
      heightAt: (elapsed) => Math.min(100, Math.floor(elapsed * 2) / 2),
      onPrint(panel) {
        assert.equal(nativeNow(), frames.at(-1).wall + 500);
        assert.equal(performance.now(), frames.at(-1).before);
        assert.equal(panel.style.height, "20.5px");
        // Print CSS exposes the full box independently of Motion's inline height.
        panel.getBoundingClientRect = () => ({ height: 100 });
        changePanel?.(panel);
      },
    });
    const { trigger, panel, frames, modes, performance, nativeNow, pending, pendingHandles } =
      fixture;
    let reads = 0;
    const reading = withDisclosurePrint(trigger, { fullHeight: 100, open: true }, () => {
      reads++;
      return { height: panel.getBoundingClientRect().height, inlineHeight: panel.style.height };
    });
    if (changePanel) {
      await assert.rejects(reading, /Print lost the held disclosure panel or inline height/u);
    } else {
      assert.deepEqual(await reading, { height: 100, inlineHeight: "20.5px" });
    }
    assert.equal(reads, changePanel ? 0 : 1);
    assert.deepEqual(
      frames.map(({ inlineHeight }) => inlineHeight),
      ["0px", "0px", "16.5px", "20.5px"],
    );
    assert.deepEqual(modes, ["print", "screen"]);
    assert.equal(Object.hasOwn(performance, "now"), false);
    assert.equal(performance.now(), frames.at(-1).wall + 1000);
    assert.deepEqual(pending(), [undefined, undefined, undefined]);
    assert.equal(pendingHandles(), 0);
  });
}

test("disclosure print releases a closing panel if screen media restoration rejects", async () => {
  const screenError = new Error("screen media restoration failed");
  const fixture = disclosurePrintFixture((elapsed) => Math.max(0, 100 - elapsed), screenError);
  const { trigger, frames, modes, performance, nativeNow, pending } = fixture;
  let heldAt;
  await assert.rejects(
    withDisclosurePrint(trigger, { fullHeight: 100, open: false }, () => {
      const [previous, held] = frames.slice(-2);
      assert.ok(held.height > 0.5 && held.height < previous.height && previous.height < 99.5);
      heldAt = performance.now();
    }),
    (error) => error === screenError,
  );
  assert.deepEqual(modes, ["print", "screen"]);
  assert.equal(Object.hasOwn(performance, "now"), false);
  assert.ok(performance.now() >= heldAt && performance.now() === nativeNow());
  assert.deepEqual(pending(), [undefined, undefined, undefined]);
});

test("disclosure print rejects a jump from 0 to 40 that holds through the deadline", async () => {
  const { trigger, frames, modes } = disclosurePrintFixture((_, elapsed) => (elapsed > 0 ? 40 : 0));
  await assert.rejects(
    withDisclosurePrint(trigger, { fullHeight: 100, open: true }, () =>
      assert.fail("Unexpected print reading"),
    ),
    { actual: "missed", message: /Print did not catch two consecutive intermediate heights/u },
  );
  assert.deepEqual(
    frames.slice(0, 2).map(({ height }) => height),
    [0, 40],
  );
  assert.ok(frames.slice(1).every(({ height }) => height === 40));
  assert.equal(frames.at(-1).wall, 1200);
  assert.deepEqual(modes, []);
});

test("still, wrong-way and interrupted height samples cannot start a print reading", async () => {
  const heightSamples = [
    () => 40,
    (_, elapsed) => Math.max(0, 100 - elapsed),
    (_, elapsed) => (elapsed === 24 ? 40 : elapsed === 32 ? 60 : 0),
  ];
  for (const heightAt of heightSamples) {
    const { trigger, modes } = disclosurePrintFixture(heightAt);
    await assert.rejects(
      withDisclosurePrint(trigger, { fullHeight: 100, open: true }, () =>
        assert.fail("Unexpected print reading"),
      ),
      { actual: "missed", message: /Print did not catch two consecutive intermediate heights/u },
    );
    assert.deepEqual(modes, []);
  }
});

test("transform print retains the second moving matrix through 500 ms of driver latency", async () => {
  const transformAt = (elapsed) =>
    elapsed === 0 || elapsed >= 500
      ? identity
      : `matrix(1, 0, 0, 1, ${500 - Math.floor(elapsed)}, 0)`;
  const fixture = printFixture({ transformAt });
  const { trigger, frames, modes, performance, nativeNow } = fixture;
  assert.equal(fixture.computedTransform(), identity);
  const printed = await withTransformPrint(trigger, transformTarget, () => {
    assert.equal(nativeNow(), frames.at(-1).wall + 500);
    assert.equal(
      transformAt(nativeNow() - 1000),
      identity,
      "the spring would otherwise be at rest",
    );
    assert.equal(fixture.computedTransform(), "none", "print CSS suppresses the live transform");
    return fixture.inlineTransform();
  });
  const first = "matrix(1, 0, 0, 1, 484, 0)";
  const second = "matrix(1, 0, 0, 1, 480, 0)";
  const transforms = frames.map(({ transform }) => transform);
  assert.deepEqual(transforms, [identity, identity, first, second]);
  assert.equal(printed, second);
  assert.deepEqual(modes, ["print", "screen"]);
  assert.equal(Object.hasOwn(performance, "now"), false);
  assert.equal(performance.now(), frames.at(-1).wall + 1000);
  assert.equal(performance.now(), nativeNow());
  fixture.paintMarker();
  assert.equal(fixture.computedTransform(), identity);
  assert.deepEqual(fixture.pending(), [undefined, undefined, undefined]);
  assert.equal(fixture.pendingHandles(), 0);
});

test("a permanently displaced marker cannot authorize print", async () => {
  const resting = "matrix(1, 0, 0, 1, 12, 0)";
  const fixture = printFixture({ transformAt: () => resting });
  const { trigger, frames, modes, performance, nativeNow } = fixture;
  assert.equal(fixture.computedTransform(), resting);
  await assert.rejects(
    withTransformPrint(trigger, transformTarget, () => assert.fail("Unexpected print reading")),
    { actual: "missed", message: /Print did not catch two consecutive moving marker transforms/u },
  );
  assert.ok(frames.every(({ transform }) => transform === resting));
  assert.equal(frames.at(-1).wall, 1500);
  assert.deepEqual(modes, []);
  assert.equal(Object.hasOwn(performance, "now"), false);
  assert.equal(performance.now(), nativeNow());
  assert.deepEqual(fixture.pending(), [undefined, undefined, undefined]);
  assert.equal(fixture.pendingHandles(), 0);
});

test("the connected proof samples Start after its form is ready and before leaving it", async () => {
  const source = await readFile(new URL("./connected-proof.mjs", import.meta.url), "utf8");
  const route = source.match(/async function checkStartRoute\([^\n]*\) \{([\s\S]*?)\n\}/u)?.[1];
  assert.ok(route, "the Start route check is present");
  const ready = route.indexOf('getByLabel("Issuer name", { exact: true }).waitFor()');
  const sample = route.indexOf("await checkMotionProof(page)");
  const leave = route.indexOf("await page.goto(endpoint)");
  assert.ok(
    ready >= 0 && ready < sample && sample < leave,
    "the probe must run on the ready Start route",
  );
  assert.match(route, /return startMotion;/u);
  assert.match(source, /const startMotion = await checkStartRoute\(/u);
  assert.match(source, /motion: \{ start: startMotion,/u);
});

function animation(target, duration, activeDuration = duration) {
  return {
    playState: "running",
    effect: { target, getComputedTiming: () => ({ duration, activeDuration }) },
  };
}

test("an instant animation is still unless a real style mutation occurred", () => {
  const counts = animationCounts([animation(animationRoot, 0)], animationRoot);
  assert.equal(motionState({ changed: {}, styleMutations: 1, ...counts }), "moved");
  assert.deepEqual(counts, { animationCount: 0, instantAnimations: 1 });
  assert.equal(motionState({ changed: {}, styleMutations: 0, ...counts }), "still");
});

test("positive duration or active duration counts as motion", () => {
  const counts = animationCounts(
    [animation(animationRoot, 150), animation(animationRoot, 0, 80), animation(animationRoot, 0)],
    animationRoot,
  );
  assert.deepEqual(counts, { animationCount: 2, instantAnimations: 1 });
  assert.equal(motionState({ changed: {}, styleMutations: 0, ...counts }), "moved");
});

test("counts only animations targeting the sampled root or its descendants", () => {
  const { children } = JSDOM.fragment("<section><span></span></section><aside></aside>");
  const [root, outside] = children;
  const counts = animationCounts(
    [
      animation(root.firstElementChild, 150),
      animation(root, 0),
      animation(outside, 150),
      animation(outside, 0),
    ],
    root,
  );
  assert.deepEqual(counts, { animationCount: 1, instantAnimations: 1 });
});

test("a sampled change counts as motion without an animation", () => {
  const counts = animationCounts([], animationRoot);
  assert.equal(
    motionState({ changed: { card: ["opacity"] }, styleMutations: 1, ...counts }),
    "moved",
  );
  assert.equal(motionState({ changed: {}, styleMutations: 0, ...counts }), "still");
});

async function probe(t, markup, trigger) {
  const { window } = new JSDOM("", { runScripts: "outside-only" });
  t.after(() => window.close());
  window.requestAnimationFrame = (callback) =>
    window.setTimeout(() => callback(window.performance.now()), 0);
  window.document.getAnimations = () => [];
  window.eval(`(${installProbe})(${animationCounts}, ${motionState}, { firstPaint: true });`);
  window.document.body.innerHTML = `
    <style>* { opacity: 1; transform: none }</style>
    <main data-motion-probe-page>
      <section data-scene="fixture" data-sample="root" data-scene-state="idle">
        <button data-trigger>Run</button>${markup}
      </section>
    </main>`;
  const root = window.document.querySelector("[data-scene]");
  function afterFrames(count, update) {
    if (count === 0) update();
    else window.requestAnimationFrame(() => afterFrames(count - 1, update));
  }
  root.querySelector("button").addEventListener("click", () => {
    trigger(root, afterFrames);
    root.dataset.sceneState = "committed";
  });
  await window.__motionProbe.firstPaint;
  return structuredClone(await window.__motionProbe.run("fixture"));
}

test("samples the root and unmarked descendants in tree order up to 500 elements", async (t) => {
  const markup = Array.from(
    { length: 502 },
    (_, i) => `<span data-sample="item-${i}"></span>`,
  ).join("");
  const result = await probe(t, markup, () => {});
  assert.equal(result.first.length, 500);
  assert.equal(result.first[0].name, "root");
  assert.equal(result.first.at(-1).name, "item-497");
});

test("samples all required SVG attributes and finds a fixed-bounds path morph", async (t) => {
  const result = await probe(
    t,
    '<svg><path data-motion data-sample="curve" d="M0,0 L10,10"/><rect data-sample="box" x="1" y="2" width="3" height="4"/></svg>',
    (root) => root.querySelector("path").setAttribute("d", "M0,0 L10,0 L10,10"),
  );
  const curve = result.first.find(({ name }) => name === "curve");
  assert.equal(curve.values.d, "M0,0 L10,0 L10,10");
  assert.ok(result.changed.curve.includes("d"));
  const { x, y, attrWidth, attrHeight } = result.first.find(({ name }) => name === "box").values;
  assert.deepEqual(
    { x, y, attrWidth, attrHeight },
    { x: "1", y: "2", attrWidth: "3", attrHeight: "4" },
  );
  assert.equal(result.svgMutations, 1);
});

test("compares the very first post-trigger frame with the pre-trigger frame", async (t) => {
  const result = await probe(t, '<p data-motion data-sample="card">Card</p>', (root) => {
    root.querySelector("p").style.opacity = "0.5";
  });
  assert.equal(result.state, "moved");
  assert.deepEqual(result.changed.card, ["opacity"]);
  assert.deepEqual(result.afterFirst.changed, {});
});

test("reports rendered arrivals, removal and visibility changes separately", async (t) => {
  const result = await probe(
    t,
    '<p data-motion data-sample="gone"></p><p data-motion data-sample="hidden"></p><p data-motion data-sample="shown" style="display: none"></p>',
    (root) => {
      root.querySelector('[data-sample="gone"]').remove();
      root.querySelector('[data-sample="hidden"]').style.display = "none";
      root.querySelector('[data-sample="shown"]').style.display = "block";
      root.insertAdjacentHTML("beforeend", '<p data-motion data-sample="new"></p>');
    },
  );
  assert.deepEqual(
    Object.fromEntries(result.membership.map(({ name, change }) => [name, change])),
    { gone: "removed", hidden: "hidden", shown: "shown", new: "added" },
  );
  assert.deepEqual(result.changed, {});
});

test("a real style write counts even when sampled properties do not change", async (t) => {
  const result = await probe(t, "", (root) => {
    root.style.setProperty("--unmeasured", "value");
  });
  assert.equal(result.styleMutations, 1);
  assert.equal(result.state, "moved");
});

test("style mutation count filters no-ops and nodes removed by the next frame", async (t) => {
  const result = await probe(t, '<p data-motion style="opacity: 1"></p><aside></aside>', (root) => {
    const card = root.querySelector("p");
    const style = card.getAttribute("style");
    card.setAttribute("style", style);
    card.setAttribute("style", "opacity: .4");
    card.setAttribute("style", style);
    card.setAttribute("style", style);
    const removed = root.querySelector("aside");
    removed.setAttribute("style", "opacity: .2");
    removed.remove();
  });
  assert.equal(result.styleMutations, 2);
});

test("rendered checks allow CSS to override hidden and respect visibility and content skipping", async (t) => {
  const result = await probe(
    t,
    `<div data-motion data-sample="override" hidden style="display: block; opacity: .5"></div>
     <div data-motion data-sample="invisible" style="visibility: hidden"></div>
     <div data-motion data-sample="box" style="content-visibility: hidden; opacity: .5">
       <p data-motion data-sample="skipped"></p>
     </div>
     <div data-motion data-sample="collapsed" style="content-visibility: hidden"></div>`,
    (root) => {
      const box = root.querySelector('[data-sample="box"]');
      box.getBoundingClientRect = () => new box.ownerDocument.defaultView.DOMRect(0, 0, 10, 10);
    },
  );
  assert.deepEqual(Object.fromEntries(result.first.map(({ name, rendered }) => [name, rendered])), {
    root: true,
    button: true,
    override: true,
    invisible: false,
    box: true,
    skipped: false,
    collapsed: false,
  });
  assert.deepEqual(
    result.atRest.map(({ name }) => name),
    ["override", "box"],
  );
});

function staggerResult(opacities) {
  const names = ["step-1", "step-2", "step-3", "step-4"];
  return {
    csp: [],
    styleElementsAdded: 0,
    state: "moved",
    changed: Object.fromEntries(names.map((name) => [name, ["opacity"]])),
    settled: true,
    atRest: [],
    last: names.map((name) => ({ name, rendered: true, values: { opacity: "1" } })),
    opacityFrames: opacities.map(([time, ...values]) => ({
      time,
      opacities: [...values, values[2]],
    })),
  };
}

const item = (id, name, opacity = "1", extra = {}) => ({
  id,
  name,
  rendered: true,
  values: { opacity, rect: "0,0,10,10", ...extra },
});
function fixture(overrides) {
  return {
    csp: [],
    styleElementsAdded: 0,
    state: "moved",
    settled: true,
    atRest: [],
    changed: {},
    membership: [],
    styleMutations: 0,
    svgMutations: 0,
    animationCount: 0,
    instantAnimations: 0,
    afterFirst: { changed: {}, membership: [], styleMutations: 0, svgMutations: 0 },
    ...overrides,
  };
}

test("a failed print diagnostics read preserves the screen results and reports both print errors", async () => {
  const mount = item(1, "mount");
  const firstPaint = fixture({
    last: [mount],
    afterFirst: { changed: { mount: ["opacity"] } },
  });
  const frame = [item(1, "static")];
  const scene = fixture({ state: "still", before: frame, last: frame, opacityFrames: [] });
  const screen = { csp: [], styleElementsAdded: 0 };
  let printStarted = false;
  const inPage = {
    firstPaint,
    run: () => scene,
    printStart() {
      printStarted = true;
      throw new Error("print check failed");
    },
    get diagnostics() {
      if (printStarted) throw new Error("diagnostics read failed");
      return screen;
    },
  };
  const page = {
    on() {},
    addInitScript() {},
    goto() {},
    locator: () => ({ waitFor() {} }),
    evaluate: (callback, argument) =>
      runInNewContext(`(${callback})(argument)`, { window: { __motionProbe: inPage }, argument }),
    close() {},
  };

  const result = await measure({ newPage: () => page }, "file:///probe.html", false, true);

  assert.equal(result.passed, false);
  assert.deepEqual(result.firstPaint, firstPaint);
  assert.deepEqual(result.scenes.static, { ...scene, issues: [] });
  assert.deepEqual(result.screen, screen);
  assert.deepEqual(result.print.issues, [
    "Error: print check failed",
    "print diagnostics unavailable: Error: diagnostics read failed",
  ]);
});

const tileAt = (x) => item(1, "tile", "1", { rect: `${x},0,10,10` });
const reducedLayout = (overrides) =>
  fixture({
    changed: { tile: ["rect"] },
    styleMutations: 4,
    before: [tileAt(0)],
    first: [tileAt(10)],
    last: [tileAt(10)],
    ...overrides,
  });
const exitFrames = {
  before: [item(7, "outgoing")],
  first: [item(7, "outgoing", "0"), item(8, "incoming"), item(9, "mark")],
  last: [item(8, "incoming"), item(9, "mark")],
};
const reducedExit = (overrides) =>
  fixture({
    ...exitFrames,
    changed: { outgoing: ["opacity"] },
    membership: [
      { id: 8, name: "incoming", change: "added" },
      { id: 9, name: "mark", change: "added" },
    ],
    styleMutations: 5,
    instantAnimations: 1,
    afterFirst: {
      changed: {},
      membership: [{ id: 7, name: "outgoing", change: "removed" }],
      styleMutations: 0,
      svgMutations: 0,
    },
    ...overrides,
  });

test("stagger rejects simultaneous starts even when all three items fade", () => {
  const result = staggerResult([
    [0, 0, 0, 0],
    [16, 0.4, 0.4, 0.4],
    [32, 1, 1, 1],
  ]);
  assert.ok(sceneChecks("stagger", result, false).some((issue) => /ordered/.test(issue)));
});

test("stagger allows one frame of sampling tolerance and rejects later completion", () => {
  const frames = [
    [0, 0, 0, 0],
    [16, 0.1, 0, 0],
    [32, 0.4, 0.1, 0],
    [48, 0.7, 0.4, 0.1],
    [64, 1, 0.7, 0.4],
  ];
  const inTime = staggerResult([...frames, [208, 1, 1, 1]]);
  const late = staggerResult([...frames, [224, 1, 1, 1]]);
  assert.deepEqual(sceneChecks("stagger", inTime, false), []);
  assert.ok(sceneChecks("stagger", late, false).some((issue) => /envelope/.test(issue)));
});

test("reduce: the trigger's writes and first-frame jump are the intended instant change (D724)", () => {
  assert.deepEqual(sceneChecks("layout", reducedLayout({}), true), []);
});

test("reduce: any change after the first post-trigger frame is movement (D724)", () => {
  const after = (patch) => ({
    changed: {},
    membership: [],
    styleMutations: 0,
    svgMutations: 0,
    ...patch,
  });
  for (const overrides of [
    { afterFirst: after({ changed: { tile: ["transform"] } }) },
    { afterFirst: after({ styleMutations: 1 }) },
    { afterFirst: after({ svgMutations: 1 }) },
    { afterFirst: after({ membership: [{ id: 2, name: "tile", change: "added" }] }) },
    { animationCount: 1 },
  ]) {
    const issues = sceneChecks("layout", reducedLayout(overrides), true);
    assert.ok(
      issues.some((issue) => /D724/.test(issue)),
      JSON.stringify(overrides),
    );
  }
});

test("reduce exit: the outgoing card may stay one frame at opacity 0, then leave (D724)", () => {
  assert.deepEqual(sceneChecks("exit", reducedExit({}), true), []);
  const visible = {
    ...exitFrames,
    first: [item(7, "outgoing", "1"), ...exitFrames.first.slice(1)],
  };
  const issues = sceneChecks("exit", reducedExit(visible), true);
  assert.ok(issues.some((issue) => /Outgoing card was visible on the first frame/.test(issue)));
  assert.ok(issues.some((issue) => /D724/.test(issue)));
  const stays = sceneChecks("exit", reducedExit({ last: exitFrames.first }), true);
  assert.ok(stays.some((issue) => /required exit state/.test(issue)));
  const late = {
    ...exitFrames,
    first: [item(7, "outgoing", "0"), item(8, "incoming", "0"), item(9, "mark")],
  };
  assert.ok(
    sceneChecks("exit", reducedExit(late), true).some((issue) =>
      /incoming was not opaque/.test(issue),
    ),
  );
});

test("static stays strict under reduce: any write is movement", () => {
  const still = fixture({
    state: "still",
    before: [item(1, "tile")],
    first: [item(1, "tile")],
    last: [item(1, "tile")],
  });
  assert.deepEqual(sceneChecks("static", still, true), []);
  assert.ok(
    sceneChecks("static", { ...still, styleMutations: 1 }, true).some((issue) =>
      /Expected still/.test(issue),
    ),
  );
});

test("default: a jump to the end state on the first frame is not movement (D724)", () => {
  const bar = item(4, "bar", "1", { left: "100px", width: "132px" });
  const jump = fixture({
    changed: { bar: ["left", "width", "rect"] },
    styleMutations: 2,
    before: [item(4, "bar")],
    first: [bar],
    last: [bar],
  });
  assert.ok(sceneChecks("bar", jump, false).some((issue) => /intermediate left/.test(issue)));
  const eased = {
    ...jump,
    before: [item(4, "bar", "1", { left: "16px", width: "52px" })],
    observed: { bar: { left: ["58px", "100px"], width: ["92px", "132px"] } },
  };
  assert.deepEqual(sceneChecks("bar", eased, false), []);
});

test("writes after the first post-trigger frame are counted apart from the instant change (D724)", async (t) => {
  const result = await probe(t, '<p data-motion data-sample="card"></p>', (root, afterFrames) => {
    const card = root.querySelector("p");
    card.style.opacity = "0.5";
    afterFrames(4, () => {
      card.style.opacity = "0.8";
    });
  });
  assert.equal(result.styleMutations, 2);
  assert.equal(result.afterFirst.styleMutations, 1);
  assert.deepEqual(result.afterFirst.changed.card, ["opacity"]);
});

test("layout from a marked child is not an unmarked element's own animation", async (t) => {
  const result = await probe(
    t,
    '<div data-motion data-sample="panel"></div><div data-sample="own"></div>',
    (root, afterFrames) => {
      const win = root.ownerDocument.defaultView;
      const getComputedStyle = win.getComputedStyle.bind(win);
      let layoutHeight = "0px";
      win.getComputedStyle = (element) => {
        const style = getComputedStyle(element);
        if (element === root) style.height = layoutHeight;
        return style;
      };
      afterFrames(4, () => {
        root.querySelector("[data-sample=panel]").style.height = "80px";
        layoutHeight = "80px";
        root.querySelector("[data-sample=own]").style.width = "100px";
      });
    },
  );
  const { afterFirst } = result;
  assert.ok(afterFirst.changed.root.includes("height"));
  assert.ok(afterFirst.changed.own.includes("width"));
  assert.deepEqual(afterFirst.unmarked, ["own"]);
});

// Run queued callbacks together, as in a browser rendering step: promise jobs run after each
// callback, but no task does. A timer per callback would let a task run between two of them.
// The clock is mocked, so machine load cannot change the order of frames and tasks.
function renderFrames(t, window) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let queue = [];
  let now = 0;
  let rendering = null;
  // Node runs a 0 ms timer after 1 ms. A task that comes due during a frame waits for its end.
  const later = window.setTimeout;
  window.setTimeout = (callback, delay = 0) =>
    later(() => (rendering ? rendering.then(callback) : callback()), Math.max(delay, 1));
  Object.defineProperty(window.performance, "now", { value: () => now });
  const render = async () => {
    now += 16;
    const callbacks = queue;
    queue = [];
    for (const frame of callbacks) {
      frame(now);
      await new Promise(process.nextTick);
    }
    rendering = null;
  };
  window.requestAnimationFrame = (callback) => {
    if (!queue.length) {
      later(() => {
        rendering = render();
      }, 5);
    }
    queue.push(callback);
  };
}

async function runBar(t, window) {
  let done = false;
  const settle = () => {
    done = true;
  };
  const run = window.__motionProbe.run("bar");
  run.then(settle, settle);
  // The probe's own time cap reads the fixture's clock, which stops if frames stop.
  for (let tick = 0; !done && tick < 1000; tick += 1) {
    t.mock.timers.tick(1);
    await new Promise(setImmediate);
  }
  assert.ok(done, "the probe did not settle within 1,000 ms of mocked time");
  return run;
}

test("D729 measures the first rendered frame after a commit between frames", async (t) => {
  const { window } = new JSDOM(
    "<style>* { opacity: 1; transform: none }</style>" +
      '<section data-scene="bar" data-scene-state="idle"><button data-trigger>Move</button>' +
      '<div data-motion data-sample="bar" style="width: 52px"></div></section>',
    { runScripts: "outside-only" },
  );
  t.after(() => window.close());
  window.document.getAnimations = () => [];
  renderFrames(t, window);
  window.eval(`(${installProbe})(${animationCounts}, ${motionState});`);
  const root = window.document.querySelector("section");
  const bar = root.querySelector("[data-sample=bar]");
  root.querySelector("button").onclick = () => {
    window.requestAnimationFrame(() => {
      window.setTimeout(() => {
        root.dataset.sceneState = "committed";
        window.requestAnimationFrame(() => {
          bar.style.width = "132px";
        });
      }, 0);
    });
    // The handler takes 2 ms, so the probe asks for the same frame later than the handler did.
    t.mock.timers.tick(2);
  };

  const result = await runBar(t, window);
  assert.equal(result.before.find(({ name }) => name === "bar").values.width, "52px");
  assert.equal(result.first.find(({ name }) => name === "bar").values.width, "132px");
  assert.equal(reducedState(result), "still");
});

test("D729 measures the frame that paints a commit made inside a rendering frame", async (t) => {
  const { window } = new JSDOM(
    "<style>* { opacity: 1; transform: none }</style>" +
      '<section data-scene="bar" data-scene-state="idle"><button data-trigger>Move</button>' +
      '<div data-motion data-sample="bar" style="width: 52px"></div></section>',
    { runScripts: "outside-only" },
  );
  t.after(() => window.close());
  window.document.getAnimations = () => [];
  renderFrames(t, window);
  window.eval(`(${installProbe})(${animationCounts}, ${motionState});`);
  const root = window.document.querySelector("section");
  const bar = root.querySelector("[data-sample=bar]");
  root.querySelector("button").onclick = () => {
    window.requestAnimationFrame(() => {
      root.dataset.sceneState = "committed";
      bar.style.width = "92px";
      window.requestAnimationFrame(() => {
        bar.style.width = "132px";
      });
    });
  };

  const result = await runBar(t, window);
  assert.equal(result.first.find(({ name }) => name === "bar").values.width, "92px");
  assert.equal(reducedState(result), "moved");
});

test("a Disclosure child changing its own width through classes is flagged", async (t) => {
  const result = await probe(
    t,
    `<style>.narrow { width: 20px } .wide { width: 60px }</style>
     <div data-motion data-sample="panel"><p class="narrow" data-sample="child"></p></div>`,
    (root, afterFrames) => {
      afterFrames(4, () => {
        root.querySelector("[data-sample=panel]").style.height = "100px";
        root.querySelector("[data-sample=child]").className = "wide";
      });
    },
  );
  assert.ok(result.afterFirst.changed.child.includes("width"));
  assert.ok(
    sceneChecks("disclosure", result, false).some((issue) =>
      issue.includes("Unmarked Disclosure elements changed: child"),
    ),
  );
});

async function settledPrint(t, shortEffect) {
  const { window } = new JSDOM(
    "<style>* { opacity: 1; transform: none; clip-path: none }</style>",
    { runScripts: "outside-only", pretendToBeVisual: true },
  );
  t.after(() => window.close());
  const effects = [];
  window.document.getAnimations = () => effects;
  let initialize;
  let finish;
  let mediaElapsed = 0;
  const now = window.performance.now.bind(window.performance);
  Object.defineProperty(window.performance, "now", { value: () => now() + mediaElapsed });
  const page = {
    addInitScript(script) {
      initialize = script;
    },
    goto() {
      window.eval(initialize);
      window.document.body.innerHTML = `
        <main data-motion-probe-page><p data-motion data-sample="mount">Ready</p>
          <section data-scene="exit" data-scene-state="off"><button data-trigger>Swap</button>
            <div data-motion data-sample="outgoing">Outgoing</div>
          </section>
        </main>`;
      const root = window.document.querySelector("section");
      root.querySelector("button").onclick = () => {
        root.dataset.sceneState = "on";
        const outgoing = root.querySelector("[data-sample=outgoing]");
        outgoing.dataset.motion = "leaving";
        root.insertAdjacentHTML(
          "beforeend",
          `
          <div data-motion data-sample="incoming" style="opacity: .4; transform: translateX(20px); clip-path: inset(0 20% 0 0)">Incoming</div>
          <span data-motion="mark" style="opacity: .4"></span>`,
        );
        const incoming = root.querySelector("[data-sample=incoming]");
        if (shortEffect) effects.push({ effect: { target: incoming }, playState: "running" });
        finish = () => {
          for (const effect of effects) effect.playState = "finished";
          outgoing.remove();
          incoming.removeAttribute("style");
          root.querySelector('[data-motion="mark"]').style.display = "none";
        };
      };
    },
    locator() {
      return { waitFor() {} };
    },
    evaluate(callback, argument) {
      return window.eval(`(${callback})(${JSON.stringify(argument)})`);
    },
    emulateMedia() {
      mediaElapsed += shortEffect ? 80 : 220;
      finish();
    },
    on() {},
    close() {},
  };

  const result = await measure({ newPage: () => page }, "file:///fixture.html", false, true);
  const opacity = (frame) => frame.find(({ name }) => name === "incoming").values.opacity;
  assert.equal(opacity(result.print.before), "0.4");
  assert.equal(opacity(result.print.after), "1");
  return result.print;
}

test("a print capture after the matrix fade has settled reports the missed window", async (t) => {
  const print = await settledPrint(t, false);
  assert.ok(print.issues.some((issue) => /mid-flight/.test(issue)));
});

test("print rejects a capture after the incoming Web Animation finished", async (t) => {
  const print = await settledPrint(t, true);
  assert.ok(print.elapsedMs < 200);
  assert.ok(print.issues.some((issue) => /mid-flight/.test(issue)));
});

test("a product print check reports when it evaluated zero marked elements", async (t) => {
  let print;
  await probe(t, "", (root) => {
    print = root.ownerDocument.defaultView.__motionProbe.printIssues(root);
  });
  assert.equal(print.printChecked, 0);
  assert.equal(print.issues.length, 0);
});

test("product sampling waits for marked elements to settle despite unrelated CSS animation", async (t) => {
  let sampling;
  await probe(
    t,
    '<div data-motion style="opacity: .4"></div><aside></aside>',
    (root, afterFrames) => {
      const win = root.ownerDocument.defaultView;
      const target = root.querySelector("[data-motion]");
      win.document.getAnimations = () => [animation(root.querySelector("aside"), Infinity)];
      sampling = win.__motionProbe.sample(root, undefined, { markedOnly: true });
      afterFrames(4, () => {
        target.style.opacity = "1";
        win.document.getAnimations = () => [];
      });
    },
  );
  const trace = await sampling;
  assert.equal(trace.before.length, 1);
  assert.equal(trace.before[0].values.opacity, "0.4");
  assert.equal(trace.animationCount, 0);
  assert.equal(trace.settled, true);
  assert.equal(trace.atRest.length, 0);
});

test("reduce first paint: frames equal the committed DOM; first-frame writes are not movement (H9)", () => {
  const mount = item(3, "mount");
  const painted = fixture({ styleMutations: 2, before: [mount], first: [mount], last: [mount] });
  assert.deepEqual(firstPaintIssues(painted, true), []);
  assert.equal(reducedState(painted), "still");
});

test("reduce first paint: a mount fade is caught even when the first frame is already opaque (H9)", () => {
  const mount = item(3, "mount");
  const fade = fixture({
    changed: { mount: ["opacity"] },
    styleMutations: 3,
    before: [item(3, "mount", "0")],
    first: [mount],
    last: [mount],
  });
  const issues = firstPaintIssues(fade, true);
  assert.ok(issues.some((issue) => /moved from first paint/.test(issue)));
  assert.ok(issues.some((issue) => /did not start at opacity 1/.test(issue)));
});

test("default first paint: the mount fade must show intermediate opacity and finish opaque", () => {
  const frames = {
    before: [item(3, "mount", "0")],
    first: [item(3, "mount", "0")],
    last: [item(3, "mount")],
  };
  const moved = {
    ...frames,
    changed: { mount: ["opacity"] },
    afterFirst: {
      changed: { mount: ["opacity"] },
      membership: [],
      styleMutations: 1,
      svgMutations: 0,
    },
  };
  const faded = fixture({ ...moved, observed: { mount: { opacity: ["0", "0.5", "1"] } } });
  assert.deepEqual(firstPaintIssues(faded, false), []);
  const jumped = fixture({ ...moved, observed: { mount: { opacity: ["0", "1"] } } });
  assert.ok(firstPaintIssues(jumped, false).some((issue) => /Default mount fade/.test(issue)));
});

test("stagger completion must hold after the envelope", () => {
  const result = staggerResult([
    [0, 0, 0, 0],
    [16, 0.1, 0, 0],
    [32, 0.4, 0.1, 0],
    [48, 0.7, 0.4, 0.1],
    [64, 1, 0.7, 0.4],
    [80, 1, 1, 1],
    [224, 1, 1, 0.9],
    [240, 1, 1, 1],
  ]);
  assert.ok(sceneChecks("stagger", result, false).some((issue) => /envelope/.test(issue)));
});
