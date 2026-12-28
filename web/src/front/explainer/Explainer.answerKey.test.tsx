// Answer key for the explainer's first half (plan rows KW3.1 to KW3.4, W3 only): the bar, the banner, the
// intro and the chapters "How information flows" and "How it uses AI". The words are the frozen
// keys/explainer-copy.json; the picture contract is in field/drawing.explainer.answerKey.test.ts; the
// recorder both use is field/glRecorder.ts (part of the key).
//
// INTERFACE (fixed here; the W3 writer implements it, and may not edit this file):
//   field/scenes/index.ts      export type SceneName = "symbol" | "pages" | "flow" | "lanes";
//                              export interface Picture { scene: SceneName; step: number }
//                              export function sceneDots(scene, width, height): Float32Array  (as symbolDots)
//   field/drawing.ts           Frame gains `hero?: number` (0..1, default 1: how much of the symbol pass is
//                              drawn over the dots; at 0 the symbol pass may be skipped); Drawing gains
//                              `setScene(scene: SceneName): void`.
//   field/DotField.tsx         gains an optional prop `picture?: Picture`; a change of it shows that scene
//                              (moving: setScene; still: redrawn on the 2D canvas; reduced motion: one frame,
//                              no frame loop).
//   explainer/Explainer.tsx    export function Explainer(props: { onSignIn(): void; onPicture(p: Picture): void })
//                              Root element: id="explainer". Holds the bar (a header with a home button named
//                              "Credit OS", a nav of the chapter buttons W3 has, "Information flow" and
//                              "How it uses AI" (W4 adds the other three), and a "Sign in" button; `inert`
//                              until the page has scrolled past 0.75 of the window's height), the intro and
//                              the two chapters.
//   explainer/Banner.tsx       export function Banner(): a button whose name starts "What is Credit OS?" (it may
//                              go on with the subtitle) that scrolls #explainer into view: scrollIntoView on
//                              #explainer, or window/element scrollTo with a top at #explainer.
//   A stage of "How information flows" and a step of "How it uses AI" are each its own <li> holding a native
//   <button> (its name) and its sentence. Activating the button sets aria-current="step" on that button at
//   once (not on the scroll), clears it on the others of the chapter, starts a scroll, and calls
//   onPicture({scene: "flow", step: stageIndex}) or ({scene: "lanes", step: stepIndex}).
//   Every scroll the page starts goes through window.scrollTo/scroll/scrollBy or Element.scrollTo/scroll/
//   scrollIntoView, with an options object whose behavior is "auto" under reduced motion.
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  draws,
  env,
  installDoubles,
  pendingNow,
  step,
  stillDraws,
  wellFormed,
} from "../field/canvasDouble";
import { DotField } from "../field/DotField";
import { dotReads, recordContexts, sameReads } from "../field/glRecorder";
import type { Picture } from "../field/scenes";
import copy from "../keys/explainer-copy.json";
import forbidden from "../keys/forbidden-terms.json";
import { Banner } from "./Banner";
import { Explainer } from "./Explainer";

installDoubles();

const stages = copy.stages as [name: string, rows: string[], sentence: string][];
const steps = copy.steps as [name: string, sentence: string][];
const nav = copy.nav as [key: string, label: string][];
const W3_STRINGS = copy.strings.slice(
  0,
  copy.strings.indexOf("Every figure leads back to its page"),
);
const W3_NAV = nav.slice(0, 2).map(([, label]) => label); // W4 adds trace, parts and gain
const flowNames = stages.map(([name]) => name);
const stepNames = steps.map(([name]) => name);
const DEFAULT: Picture = { scene: "symbol", step: 0 };
const BANNER = /^What is Credit OS\?/;
const EXPLAINER_TOP = 1234;

/** The field and the explainer as the page mounts them; `pictures` records what the explainer asks for. */
function Harness({ pictures, onSignIn }: { pictures: Picture[]; onSignIn: () => void }) {
  const [picture, setPicture] = useState<Picture>(DEFAULT);
  return (
    <>
      <DotField picture={picture} sweeping={false} onSwept={vi.fn()} />
      <Banner />
      <Explainer
        onSignIn={onSignIn}
        onPicture={(p) => {
          pictures.push(p);
          setPicture(p);
        }}
      />
    </>
  );
}

interface Scroll {
  target: unknown;
  behavior?: string;
  top?: number;
}
const undo: (() => void)[] = [];
afterEach(() => {
  while (undo.length) undo.pop()?.();
});
/** Put a value on `target` for this test, whether or not jsdom has one (jsdom has no Element.scrollTo). */
function install(target: object, name: string, value: unknown) {
  const before = Object.getOwnPropertyDescriptor(target, name);
  Object.defineProperty(target, name, { configurable: true, writable: true, value });
  undo.push(() =>
    before ? Object.defineProperty(target, name, before) : Reflect.deleteProperty(target, name),
  );
}
/** Test-owned stand-ins for every way a page can scroll; each records [target, options]. */
function watchScrolls() {
  const calls: Scroll[] = [];
  const record = function (this: unknown, ...args: unknown[]) {
    const options =
      typeof args[0] === "object" && args[0] !== null
        ? (args[0] as { behavior?: string; top?: number })
        : undefined;
    calls.push({
      target: this,
      behavior: options?.behavior,
      top: options?.top ?? (typeof args[1] === "number" ? args[1] : undefined),
    });
  };
  for (const name of ["scrollTo", "scroll", "scrollBy"]) install(window, name, record);
  for (const name of ["scrollTo", "scroll", "scrollBy", "scrollIntoView"])
    install(Element.prototype, name, record);
  return calls;
}
function scrollAt(y: number) {
  for (const name of ["scrollY", "pageYOffset"]) install(window, name, y);
  act(() => {
    window.dispatchEvent(new Event("scroll"));
  });
  step(16);
}
function open() {
  const rec = recordContexts();
  const scrolls = watchScrolls();
  const pictures: Picture[] = [];
  const onSignIn = vi.fn();
  render(<Harness pictures={pictures} onSignIn={onSignIn} />);
  const root = document.getElementById("explainer") as HTMLElement;
  install(root, "offsetTop", EXPLAINER_TOP);
  install(root, "getBoundingClientRect", () => ({
    top: EXPLAINER_TOP,
    y: EXPLAINER_TOP,
    left: 0,
    right: 0,
    bottom: EXPLAINER_TOP,
    width: 0,
    height: 0,
    x: 0,
    toJSON: () => ({}),
  }));
  step(16);
  return { pictures, onSignIn, scrolls, rec };
}
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const current = (names: string[]) =>
  names.filter((n) => button(n).getAttribute("aria-current") === "step");

const norm = (s: string | null) => (s ?? "").replace(/\s+/g, " ").trim();
const ownText = (el: Element) =>
  norm(
    [...el.childNodes]
      .filter((n) => n.nodeType === 3)
      .map((n) => n.textContent)
      .join(""),
  );
/** Visible elements that read exactly `wanted`: by their own text (a sentence beside a <b>) or by all of it (a label with an icon or a span). */
const holders = (wanted: string) =>
  [...document.body.querySelectorAll("*")].filter(
    (el) =>
      !/^(SCRIPT|STYLE|CANVAS)$/.test(el.tagName) &&
      !el.closest("[hidden], [aria-hidden='true']") &&
      (ownText(el) === wanted || norm(el.textContent) === wanted),
  );
const spaced = () => {
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const out: string[] = [];
  for (let node = walk.nextNode(); node; node = walk.nextNode()) out.push(node.textContent ?? "");
  return norm(out.join(" "));
};

describe("KW3.1: every string of the W3 entries is in the DOM at once", () => {
  it("has the bar, intro, flow and AI strings, the stage rows and sentences and the step sentences, whole and none hidden", () => {
    // Wrong: a step's sentence only while it is current; a label that is only a substring of another string.
    open();
    expect(W3_STRINGS).toHaveLength(6);
    expect(nav.slice(0, 2).map(([key]) => key)).toEqual(["flow", "ai"]);
    const all = [
      ...W3_NAV,
      ...W3_STRINGS,
      ...copy.lanes,
      ...stages.flatMap(([name, rows, sentence]) => [name, ...rows, sentence]),
      ...steps.flat(),
    ];
    const missing = all.filter((wanted) => holders(wanted).length === 0);
    expect(missing).toEqual([]);
  });

  it("keeps every sentence in the DOM after the current step moves", () => {
    open();
    fireEvent.click(button(flowNames[4] ?? ""));
    fireEvent.click(button(stepNames[6] ?? ""));
    const missing = [...stages.map((s) => s[2]), ...steps.map((s) => s[1])].filter(
      (s) => holders(s).length === 0,
    );
    expect(missing).toEqual([]);
  });
});

describe("KW3.2: steps are list items holding a button", () => {
  const chapters = [
    { label: "flow", names: flowNames, sentences: stages.map((s) => s[2]), scene: "flow" },
    { label: "ai", names: stepNames, sentences: steps.map((s) => s[1]), scene: "lanes" },
  ] as const;

  it.each(chapters)(
    "$label: every step is a native button in an <li> of its own, with its own sentence and no other's",
    ({ names, sentences }) => {
      // Wrong: all the buttons in one <li>; a sentence outside the list.
      open();
      const items = names.map((name) => {
        const control = button(name);
        expect(control.tagName).toBe("BUTTON"); // a native button is what Tab, Enter and Space act on
        expect(control).toBeEnabled();
        expect(control.tabIndex).toBeGreaterThanOrEqual(0);
        const item = control.closest("li");
        expect(item, name).not.toBeNull();
        expect(["UL", "OL"]).toContain(item?.parentElement?.tagName);
        return item as HTMLLIElement;
      });
      expect(new Set(items).size).toBe(names.length);
      items.forEach((item, i) => {
        const own = norm(item.textContent);
        expect(own, names[i]).toContain(sentences[i]);
        for (const [j, other] of sentences.entries())
          if (j !== i) {
            const message = `${names[i] ?? ""} holds the sentence of ${names[j] ?? ""}`;
            expect(own, message).not.toContain(other);
          }
      });
    },
  );

  it.each(chapters)(
    "$label: activating one sets aria-current=step on it and clears the one before",
    ({ names, scene }) => {
      const { pictures } = open();
      for (const index of [2, 5, 0]) {
        const name = names[index] ?? "";
        fireEvent.click(button(name)); // what Enter and Space do on a native button
        expect(current([...names]), name).toEqual([name]);
        expect(pictures.at(-1)).toEqual({ scene, step: index });
      }
    },
  );

  it("has no aria-live, role=status, role=alert or role=log anywhere in the explainer, before or after", () => {
    open();
    const none = () => {
      expect(
        document.querySelectorAll("[aria-live], [role='status'], [role='alert'], [role='log']"),
      ).toHaveLength(0);
    };
    none();
    fireEvent.click(button(flowNames[3] ?? ""));
    fireEvent.click(button(stepNames[3] ?? ""));
    none();
  });

  it("the bar: home, W3's two chapter buttons and Sign in; Sign in reaches the page; inert until the page has scrolled past the hero", () => {
    // Wrong: <header inert> for good (the scrolled check), or never inert (the first).
    const { onSignIn } = open();
    const bar = document.querySelector("header") as HTMLElement;
    expect(bar).toHaveAttribute("inert");
    scrollAt(env.height); // past 0.75 of the window's height: the bar can be used
    expect(bar).not.toHaveAttribute("inert");
    expect(within(bar).getByRole("button", { name: /^Credit OS$/ })).toBeEnabled();
    for (const label of W3_NAV)
      expect(within(bar).getByRole("button", { name: label })).toBeEnabled();
    fireEvent.click(within(bar).getByRole("button", { name: "Sign in" }));
    expect(onSignIn).toHaveBeenCalledTimes(1);
    scrollAt(0);
    expect(bar).toHaveAttribute("inert");
  });

  it("a step's activation reaches the field: the dot pass reads other positions, and nothing is malformed", () => {
    const { rec } = open();
    const before = dotReads(rec.glLog());
    expect(before.length).toBeGreaterThan(0);
    fireEvent.click(button(flowNames[2] ?? ""));
    step(16);
    expect(sameReads(dotReads(rec.glLog()), before), "the dot pass reads what it read before").toBe(
      false,
    );
    expect(wellFormed()).toEqual([0, 0, 0]);
  });

  it("without WebGL2 a step's activation redraws the 2D still", () => {
    env.webgl2 = false;
    open();
    const before = stillDraws();
    expect(before).toBeGreaterThan(0);
    fireEvent.click(button(flowNames[2] ?? ""));
    step(16);
    expect(stillDraws()).toBeGreaterThan(before);
    expect(pendingNow()).toBe(0); // a still is redrawn once, not by a frame loop
  });

  it("under reduced motion a step's activation draws the new picture once, with no frame loop queued", () => {
    env.reduced = true;
    const { rec } = open();
    const [framesBefore, readsBefore] = [draws(), dotReads(rec.glLog())];
    expect(readsBefore.length).toBeGreaterThan(0);
    fireEvent.click(button(stepNames[3] ?? ""));
    step(16);
    expect(draws()).toBeGreaterThan(framesBefore);
    expect(sameReads(dotReads(rec.glLog()), readsBefore)).toBe(false);
    expect(pendingNow()).toBe(0);
  });
});

describe("KW3.3: the canvas holds no text", () => {
  it.each([true, false])(
    "webgl2 %s: aria-hidden canvases, nothing inside, no fillText or strokeText",
    (webgl2) => {
      env.webgl2 = webgl2;
      const { rec } = open();
      for (const name of [flowNames[1], stepNames[4], flowNames[5], stepNames[1]]) {
        fireEvent.click(button(name ?? ""));
        step(16);
      }
      const canvases = [...document.querySelectorAll("canvas")];
      expect(canvases.length).toBeGreaterThan(0);
      for (const canvas of canvases) {
        expect(canvas).toHaveAttribute("aria-hidden", "true");
        expect(canvas.childNodes).toHaveLength(0);
        expect(canvas.textContent).toBe("");
      }
      const drawn = [
        ...rec.calls2d,
        ...[...rec.logs.values()].flatMap((log) => log.map(([name]) => name)),
      ];
      expect(drawn.length).toBeGreaterThan(0); // the recorder saw the field draw
      expect(drawn.filter((n) => /^(fillText|strokeText)$/.test(n))).toEqual([]);
      expect(document.querySelector("#explainer canvas")).toBeNull(); // no picture of words inside the text
    },
  );
});

describe("KW3.4: reduced motion, the scroll behavior", () => {
  // jsdom applies no author style sheet or media query, so this row covers the scroll behavior only. The
  // text animations under reduced motion (no fade on a sentence) are proven in the browser by the W3
  // writer's proof (web/scripts/front-proof.mjs), not here.
  const controls = () =>
    [
      ["home", () => button(/^Credit OS$/)],
      ...W3_NAV.map((label) => [label, () => button(label)] as const),
      ["banner", () => button(BANNER)],
      ["stage", () => button(flowNames[3] ?? "")],
      ["step", () => button(stepNames[5] ?? "")],
    ] as const;

  it.each([true, false])(
    "reduced=%s: every control starts a scroll, and its behavior is auto when reduced",
    (reduced) => {
      env.reduced = reduced;
      const { scrolls } = open();
      scrollAt(env.height); // the bar is usable only past the hero
      const seen: string[] = [];
      for (const [label, find] of controls()) {
        const before = scrolls.length;
        fireEvent.click(find());
        expect(scrolls.length, `${label} starts a scroll`).toBeGreaterThan(before);
        seen.push(...scrolls.slice(before).map((s) => s.behavior ?? "unset"));
      }
      if (reduced) expect(new Set(seen)).toEqual(new Set(["auto"]));
      else expect(seen).toContain("smooth"); // the test can tell the two apart
    },
  );

  it("the banner scrolls to #explainer, by scrollIntoView on it or by a scroll to its top", () => {
    const { scrolls } = open();
    fireEvent.click(button(BANNER));
    const root = document.getElementById("explainer");
    expect(scrolls.some((s) => s.target === root || s.top === EXPLAINER_TOP)).toBe(true);
  });
});

describe("the forbidden terms", () => {
  it("none appears in the rendered text or in any label, title or alt, at the start and on every step", () => {
    open();
    const hits = (where: string) => {
      const marked = [...document.querySelectorAll("[aria-label], [title], [alt]")];
      const attributes = marked.flatMap((el) =>
        ["aria-label", "title", "alt"].map((a) => el.getAttribute(a) ?? ""),
      );
      const words = [spaced(), norm(document.body.textContent), ...attributes]
        .join(" ")
        .toLowerCase();
      expect(words).toContain(copy.strings[0]?.toLowerCase());
      return forbidden.terms
        .filter((term) => words.includes(term.toLowerCase()))
        .map((term) => `${term} (${where})`);
    };
    const found = hits("start");
    for (const name of [...flowNames, ...stepNames]) {
      fireEvent.click(button(name));
      found.push(...hits(name));
    }
    expect(found).toEqual([]);
  });
});
