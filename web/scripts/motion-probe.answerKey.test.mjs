import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { copyFile, mkdir, mkdtemp, rm, symlink } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import { JSDOM } from "jsdom";
import {
  animationCounts,
  installProbe,
  measure,
  motionState,
  reducedState,
  sceneChecks,
} from "./motion-probe.mjs";

const web = path.resolve(import.meta.dirname, "..");
const initializer = `(${installProbe})(${animationCounts}, ${motionState}, { firstPaint: true });`;

// Feed actual DOM changes through the sampler. A controlled frame clock makes the delayed
// commit, removal, and refresh-rate cases reproducible without a scheduler race in the key.
function framePage(t, markup, milliseconds = 16) {
  const { window } = new JSDOM("", { runScripts: "outside-only" });
  const observers = new Set();
  window.MutationObserver = class extends window.MutationObserver {
    observe(target, options) {
      if (target === window.document) observers.add(this);
      super.observe(target, options);
    }
    disconnect() {
      observers.delete(this);
      super.disconnect();
    }
  };
  t.after(() => {
    for (const observer of observers) observer.disconnect();
    window.close();
  });
  let elapsed = 0;
  let callbacks = [];
  window.document.getAnimations = () => [];
  Object.defineProperty(window.performance, "now", { value: () => elapsed });
  window.requestAnimationFrame = (callback) => {
    if (!callbacks.length)
      window.setTimeout(() => {
        const current = callbacks;
        callbacks = [];
        elapsed += milliseconds;
        for (const run of current) run(elapsed);
      }, 4);
    callbacks.push(callback);
  };
  window.document.head.innerHTML =
    "<style>* { opacity: 1; transform: none; clip-path: none }</style>";
  const mount = () => {
    window.document.body.innerHTML = markup;
  };
  const afterFrames = (count, change) => {
    if (count === 0) change();
    else window.requestAnimationFrame(() => afterFrames(count - 1, change));
  };
  return { window, mount, afterFrames, observers };
}

function scene(name, children) {
  return `<section data-scene="${name}" data-scene-state="idle"><button data-trigger>Run</button>${children}</section>`;
}

async function sample(t, name, children, trigger, milliseconds) {
  const { window, mount, afterFrames } = framePage(
    t,
    `<main data-motion-probe-page>${scene(name, "")}</main>`,
    milliseconds,
  );
  window.eval(initializer);
  mount();
  const root = window.document.querySelector("section");
  await window.__motionProbe.firstPaint;
  root.insertAdjacentHTML("beforeend", children);
  root.querySelector("button").onclick = () => {
    if (name === "static") root.dataset.sceneState = "committed";
    trigger(root, afterFrames);
  };
  return structuredClone(await window.__motionProbe.run(name));
}

// Exercise measurement and serialization through the existing Page boundary. The adapter
// forwards evaluations into the DOM fixture and supplies the timing of the media round trip.
async function report(t, markup, connect, { reduced = false, print } = {}) {
  const { window, mount, afterFrames } = framePage(
    t,
    `<main data-motion-probe-page><p data-motion data-sample="mount">Ready</p>${markup}</main>`,
  );
  let init;
  const page = {
    addInitScript(script) {
      init = script;
    },
    goto() {
      window.eval(init);
      mount();
      connect(window.document, afterFrames);
    },
    on() {},
    locator: (selector) => ({
      waitFor() {
        assert.ok(window.document.querySelector(selector));
      },
    }),
    evaluate(callback, argument) {
      return window.eval(`(${callback})(${JSON.stringify(argument)})`);
    },
    emulateMedia({ media }) {
      assert.equal(media, "print");
      print(window.document);
    },
    close() {},
  };
  return JSON.parse(
    JSON.stringify(
      await measure({ newPage: () => page }, "file:///fixture.html", reduced, Boolean(print)),
    ),
  );
}

const part = (samples, name) => samples.find((item) => item.name === name);
const exitMarkup =
  '<div data-motion data-sample="outgoing"><span data-sample="inside">Text stays</span></div>';
const panelMarkup =
  '<div data-motion data-sample="panel" hidden="until-found"><p data-sample="child">Find me</p></div>';

test("1 D729 samples an asynchronously committed state as the first post-trigger frame", async (t) => {
  const trace = await sample(t, "exit", exitMarkup, (root, defer) => {
    defer(4, () => {
      root.querySelector("[data-sample=outgoing]").remove();
      root.insertAdjacentHTML("beforeend", '<p data-motion data-sample="incoming">Ready</p>');
      root.dataset.sceneState = "committed";
    });
  });
  assert.ok(part(trace.before, "outgoing"), "the original pre-trigger snapshot is retained");
  assert.equal(
    part(trace.first, "incoming")?.values.opacity,
    "1",
    "first sample preceded the committed state",
  );
  assert.equal(reducedState(trace), "still");
});

test("2 D749 the incoming fade cannot stand in for an outgoing fade", async (t) => {
  const trace = await sample(t, "exit", exitMarkup, (root, defer) => {
    const outgoing = root.querySelector("[data-sample=outgoing]");
    outgoing.style.opacity = "0";
    const incoming = root.appendChild(root.ownerDocument.createElement("p"));
    incoming.dataset.sample = "incoming";
    incoming.dataset.motion = "";
    incoming.style.opacity = "0.2";
    root.dataset.sceneState = "committed";
    defer(4, () => {
      outgoing.remove();
      incoming.style.opacity = "0.6";
    });
    defer(8, () => {
      incoming.style.opacity = "1";
    });
  });
  assert.ok(trace.afterFirst.changed.incoming.includes("opacity"));
  assert.match(sceneChecks("exit", trace, false).join("\n"), /outgoing/i);
});

test("3 invoking the CLI through a symlink reaches argument validation", async (t) => {
  const temp = await mkdtemp(path.join(tmpdir(), "motion-entry-key-"));
  t.after(() => rm(temp, { recursive: true, force: true }));
  const entry = path.join(temp, "motion.mjs");
  await symlink(path.join(web, "scripts/motion-probe.mjs"), entry);
  const child = spawnSync(process.execPath, [entry, "--reduce", "--print"], {
    encoding: "utf8",
    timeout: 10_000,
  });
  if (child.error) throw child.error;
  assert.equal(
    child.status,
    1,
    "the symlinked CLI silently returned without handling its arguments",
  );
  assert.match(JSON.parse(child.stdout).error, /--print and --reduce separately/);
});

test("4 a finished fill-forwards WAAPI record no longer counts as timed animation", () => {
  const root = JSDOM.fragment("<div></div>").firstElementChild;
  const effect = { target: root, getComputedTiming: () => ({ duration: 50, activeDuration: 50 }) };
  // WAAPI retains the effect and duration after the play state becomes finished.
  assert.equal(animationCounts([{ playState: "running", effect }], root).animationCount, 1);
  assert.equal(animationCounts([{ playState: "finished", effect }], root).animationCount, 0);
});

test("5 removing a descendant of an opacity-zero exit is still under D724", async (t) => {
  const trace = await sample(t, "exit", exitMarkup, (root, defer) => {
    const card = root.querySelector("[data-motion]");
    card.style.opacity = "0";
    root.dataset.sceneState = "committed";
    defer(4, () => card.remove());
  });
  assert.equal(part(trace.first, "inside").values.opacity, "1");
  assert.ok(
    trace.afterFirst.membership.some(
      ({ name, change }) => name === "inside" && change === "removed",
    ),
  );
  assert.equal(reducedState(trace), "still");
});

test("6 print accepts an exit that finishes during the media round trip", async (t) => {
  const result = await report(
    t,
    scene("exit", exitMarkup),
    (doc) => {
      doc.querySelector("button").onclick = () => {
        const outgoing = doc.querySelector("[data-sample=outgoing]");
        outgoing.dataset.motion = "leaving";
        outgoing.closest("section").dataset.sceneState = "committed";
        outgoing.insertAdjacentHTML(
          "afterend",
          `<p data-motion data-sample="incoming" style="opacity: .4; transform: translateX(3px); clip-path: inset(0 20% 0 0)">Incoming</p>
        <span data-motion="mark" style="opacity: .4"></span>`,
        );
      };
    },
    {
      print(doc) {
        // This is the already-emulated print state, with the leaving node now unmounted.
        doc.querySelector('[data-motion="leaving"]').remove();
        doc.querySelector('[data-motion="mark"]').style.display = "none";
        doc.querySelector("[data-sample=incoming]").removeAttribute("style");
      },
    },
  );
  assert.ok(result.print.before.some(({ motion }) => motion === "leaving"));
  assert.deepEqual(result.print.issues, []);
});

test("7 reduced JSON reports still for a passing D724 scene with an instant change", async (t) => {
  const result = await report(
    t,
    scene("bar", '<div data-motion data-sample="bar" style="left: 16px; width: 52px"></div>'),
    (doc) => {
      doc.querySelector("button").onclick = () => {
        const bar = doc.querySelector("[data-motion][data-sample=bar]");
        bar.style.left = "100px";
        bar.style.width = "132px";
        bar.closest("section").dataset.sceneState = "committed";
      };
    },
    { reduced: true },
  );
  assert.deepEqual(result.firstPaint.state, "still");
  assert.deepEqual(result.scenes.bar.issues, []);
  assert.equal(result.scenes.bar.state, "still");
});

test("8 four held frames then an endpoint jump are not bar interpolation", async (t) => {
  const trace = await sample(
    t,
    "bar",
    '<div data-motion data-sample="bar" style="left: 16px; width: 52px"></div>',
    (root, defer) => {
      root.dataset.sceneState = "committed";
      defer(5, () => {
        Object.assign(root.querySelector("[data-sample=bar]").style, {
          left: "100px",
          width: "132px",
        });
      });
    },
  );
  const issues = sceneChecks("bar", trace, false).join("\n");
  assert.match(issues, /intermediate[^\n]*(left|width)|(left|width)[^\n]*intermediate/i);
  assert.match(issues, /\bleft\b/);
  assert.match(issues, /\bwidth\b/);
});

test("9 --heat: 84 alone cannot certify the independently specified 84% fill", async (t) => {
  const trace = await sample(
    t,
    "heat",
    '<div data-motion data-sample="heat tile" style="--heat: 16; background-color: rgb(219, 231, 252)"></div>',
    (root, defer) => {
      const tile = root.querySelector("[data-motion]");
      const fill = (heat, color) => {
        tile.style.setProperty("--heat", heat);
        tile.style.backgroundColor = color;
      };
      fill("20", "rgb(214, 227, 251)");
      root.dataset.sceneState = "committed";
      defer(4, () => fill("45", "rgb(183, 205, 246)"));
      defer(8, () => fill("84", "rgb(149, 180, 240)"));
    },
  );
  assert.match(sceneChecks("heat", trace, false).join("\n"), /fill.*84|84.*fill/i);
  // Same reference as a browser's sRGB interpolation of #739cea at 84% over #eff5ff.
  part(trace.last, "heat tile").values.fill = "color(srgb 0.528784 0.667608 0.930824)";
  assert.deepEqual(sceneChecks("heat", trace, false), []);
});

test("10 a high-refresh spring may take more than 120 frames within the time cap", async (t) => {
  const trace = await sample(
    t,
    "layout",
    '<div data-motion data-sample="tile"></div>',
    (root, defer) => {
      const tile = root.querySelector("[data-motion]");
      const move = (remaining) => {
        tile.style.opacity = remaining ? String(1 - remaining / 200) : "1";
        if (remaining) defer(1, () => move(remaining - 1));
      };
      root.dataset.sceneState = "committed";
      move(130);
    },
    8,
  );
  assert.equal(
    trace.settled,
    true,
    `stopped after ${trace.frames} frames before the spring settled`,
  );
  assert.ok(trace.frames > 120);
});

test("11 the Disclosure probe exercises the close and detects a broken hidden state", async (t) => {
  let clicks = 0;
  const result = await report(t, scene("disclosure", panelMarkup), (doc, defer) => {
    doc.querySelector("button").onclick = () => {
      const panel = doc.querySelector("[data-sample=panel]");
      clicks += 1;
      panel.closest("section").dataset.sceneState = clicks === 1 ? "open" : "closed";
      if (clicks === 1) {
        panel.removeAttribute("hidden");
        panel.style.opacity = "0.2";
        defer(4, () => {
          panel.style.opacity = "0.6";
        });
        defer(8, () => {
          panel.style.opacity = "1";
        });
      } else panel.setAttribute("hidden", "");
    };
  });
  assert.equal(clicks, 2, "the Disclosure was only opened");
  const issues = Object.entries(result.scenes)
    .filter(([name]) => name.includes("disclosure"))
    .flatMap(([, result]) => result.issues);
  assert.match(issues.join("\n"), /until.found/i);
});

test("12 the 500-element measurement limit reports overflow", async (t) => {
  const trace = await sample(t, "static", "<span></span>".repeat(499), () => {});
  assert.ok(trace.first.length <= 500);
  assert.match(sceneChecks("static", trace, false).join("\n"), /500|sampl.*(cap|limit|truncat)/i);
});

test("13 a marked Disclosure wrapper does not cover its unmarked animating child", async (t) => {
  const trace = await sample(t, "disclosure", panelMarkup, (root, defer) => {
    root.querySelector("[hidden]").removeAttribute("hidden");
    root.dataset.sceneState = "open";
    const child = root.querySelector("p");
    child.style.opacity = "0.2";
    defer(4, () => {
      child.style.opacity = "0.6";
    });
    defer(8, () => {
      child.style.opacity = "1";
    });
  });
  const issues = sceneChecks("disclosure", trace, false).join("\n");
  assert.match(issues, /panel.*opacity|opacity.*panel/i);
  assert.match(issues, /unmarked|without.*data-motion|missing.*data-motion/i);
});

test("14 SVG samples preserve both CSS dimensions and the geometry attributes", async (t) => {
  const trace = await sample(
    t,
    "static",
    '<svg><rect data-sample="rect" width="3" height="4" style="width: 20px; height: 30px"/></svg>',
    () => {},
  );
  const { width, height, attrWidth, attrHeight } = part(trace.first, "rect").values;
  assert.deepEqual(
    { width, height, attrWidth, attrHeight },
    { width: "20px", height: "30px", attrWidth: "3", attrHeight: "4" },
  );
});

test("14 a fourth stagger item must start with the third and finish in the envelope", async (t) => {
  const cards = [1, 2, 3, 4]
    .map((i) => `<p data-motion data-sample="step-${i}">Item ${i}</p>`)
    .join("");
  const trace = await sample(t, "stagger", cards, (root, defer) => {
    root.dataset.sceneState = "committed";
    for (const [index, card] of Array.from(root.querySelectorAll("p")).entries()) {
      card.style.opacity = "0";
      const start = [1, 3, 5, 9][index];
      defer(start, () => {
        card.style.opacity = "0.5";
      });
      defer(start + 5, () => {
        card.style.opacity = "1";
      });
    }
  });
  assert.match(
    sceneChecks("stagger", trace, false).join("\n"),
    /stagger.*start|start.*stagger|envelope/i,
  );
});

test("14 connected proof can sample a root without mounting a probe scene", async (t) => {
  const { window, mount } = framePage(t, '<div id="report" data-motion>Report</div>');
  window.eval(`(${installProbe})(${animationCounts}, ${motionState});`);
  mount();
  const probe = window.__motionProbe;
  assert.equal(typeof probe.sample, "function", "no generic root sampler is exposed");
  const trace = await probe.sample(window.document.getElementById("report"));
  assert.equal(trace.state, "still");
  assert.equal(trace.last.length, 1);
});

test("14 no first-paint observer keeps watching non-matrix DOM mutations", async (t) => {
  const { window, mount, observers } = framePage(t, '<div id="report">Report</div>');
  window.eval(`(${installProbe})(${animationCounts}, ${motionState});`);
  mount();
  await new Promise(setImmediate);
  assert.ok(
    observers.size <= 1,
    "the matrix first-paint observer is still attached alongside CSP diagnostics",
  );
});

test("14 the Vite probe config requires an explicit output directory", async (t) => {
  const { default: config } = await import("./motion-probe.vite.config.mjs");
  const saved = process.env.MOTION_PROBE_OUT;
  const temp = process.env.TMPDIR;
  delete process.env.MOTION_PROBE_OUT;
  // Give the baseline a fallback outside the repository so its path guard cannot mask this case.
  process.env.TMPDIR = path.dirname(path.dirname(web));
  t.after(() => {
    if (saved !== undefined) process.env.MOTION_PROBE_OUT = saved;
    if (temp === undefined) delete process.env.TMPDIR;
    else process.env.TMPDIR = temp;
  });
  assert.throws(
    () => config({ mode: "offline" }),
    /MOTION_PROBE_OUT.*(required|set)|(?:set|required).*MOTION_PROBE_OUT/i,
  );
});

test("14 the Vite probe config rejects an outside alias to inside its repository", async (t) => {
  const temp = await mkdtemp(path.join(tmpdir(), "motion-config-key-"));
  t.after(() => rm(temp, { recursive: true, force: true }));
  const fixtureWeb = path.join(temp, "repo/web");
  await mkdir(path.join(fixtureWeb, "scripts"), { recursive: true });
  await symlink(path.join(web, "node_modules"), path.join(fixtureWeb, "node_modules"), "junction");
  const filename = "scripts/motion-probe.vite.config.mjs";
  await copyFile(path.join(web, filename), path.join(fixtureWeb, filename));
  const alias = path.join(temp, "alias");
  await symlink(fixtureWeb, alias, "junction");
  const saved = process.env.MOTION_PROBE_OUT;
  process.env.MOTION_PROBE_OUT = alias;
  t.after(() => {
    if (saved === undefined) delete process.env.MOTION_PROBE_OUT;
    else process.env.MOTION_PROBE_OUT = saved;
  });
  const { default: config } = await import(pathToFileURL(path.join(fixtureWeb, filename)).href);
  assert.throws(() => config({ mode: "offline" }), /outside.*repo/i);
});
