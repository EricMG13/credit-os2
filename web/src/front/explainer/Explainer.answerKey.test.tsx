// Answer key for the explainer's first half (plan rows KW3.1 to KW3.4, W3 only): the bar, the banner, the
// intro and the chapters "How information flows" and "How it uses AI". The words are the frozen
// keys/explainer-copy.json; the picture contract is in field/drawing.explainer.answerKey.test.ts.
//
// INTERFACE (fixed here; the W3 writer implements it, and may not edit this file):
//   field/scenes/index.ts      export type SceneName = "symbol" | "pages" | "flow" | "lanes";
//                              export interface Picture { scene: SceneName; step: number }
//                              export function sceneDots(scene, width, height): Float32Array  (as symbolDots)
//   field/drawing.ts           Frame gains `hero?: number` (0..1, default 1: how much of the symbol pass is
//                              drawn over the dots); Drawing gains `setScene(scene: SceneName): void`.
//   field/DotField.tsx         gains an optional prop `picture?: Picture`; a change of it shows that scene
//                              (moving: setScene; still: redrawn on the 2D canvas).
//   explainer/Explainer.tsx    export function Explainer(props: { onSignIn(): void; onPicture(p: Picture): void })
//                              Root element: id="explainer", data-motion="still" under reduced motion, else "full".
//                              Holds the bar (a header with a home button, a nav of the five chapter buttons,
//                              a "Sign in" button; `inert` until shown), the intro and the two chapters.
//   explainer/Banner.tsx       export function Banner(): a button named "What is Credit OS?" that scrolls to #explainer.
//   A stage of "How information flows" and a step of "How it uses AI" are each an <li> holding a native
//   <button> (its name) and its sentence. Activating the button sets aria-current="step" on that button at
//   once (not on the scroll), clears it on the others of the chapter, starts a scroll, and calls
//   onPicture({scene: "flow", step: stageIndex}) or ({scene: "lanes", step: stepIndex}).
//   Every scroll the page starts goes through window.scrollTo/scrollBy or Element.scrollTo/scrollIntoView
//   with an options object whose behavior is "auto" under reduced motion.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { env, glCanvas, glStateOf, installDoubles, step, wellFormed } from "../field/canvasDouble";
import { DotField } from "../field/DotField";
import type { Picture } from "../field/scenes";
import copy from "../keys/explainer-copy.json";
import forbidden from "../keys/forbidden-terms.json";
import { Banner } from "./Banner";
import { Explainer } from "./Explainer";

installDoubles();

const W3_STRINGS = copy.strings.slice(0, copy.strings.indexOf("Every figure leads back to its page"));
const flowNames = copy.stages.map(([name]) => name as string);
const stepNames = copy.steps.map(([name]) => name);
const DEFAULT: Picture = { scene: "symbol", step: 0 };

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
function open() {
  const pictures: Picture[] = [];
  const onSignIn = vi.fn();
  render(<Harness pictures={pictures} onSignIn={onSignIn} />);
  step(16);
  return { pictures, onSignIn };
}
const button = (name: string) => screen.getByRole("button", { name });
const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const current = (names: string[]) => names.filter((n) => button(n).getAttribute("aria-current") === "step");
/** Every scroll the page starts, as [target, options]. */
function watchScrolls() {
  const calls: [unknown, { behavior?: string } | undefined][] = [];
  const record = (target: unknown) =>
    function (this: unknown, ...args: unknown[]) {
      calls.push([this ?? target, typeof args[0] === "object" ? (args[0] as { behavior?: string }) : undefined]);
    };
  vi.spyOn(window, "scrollTo").mockImplementation(record(window));
  vi.spyOn(window, "scrollBy").mockImplementation(record(window));
  vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(record(null));
  vi.spyOn(Element.prototype, "scrollTo").mockImplementation(record(null));
  return calls;
}

describe("KW3.1: every string of the W3 entries is in the DOM at once", () => {
  it("has the bar, intro, flow and AI strings, the stage rows and sentences and the step sentences, none hidden", () => {
    open();
    const all = [
      ...copy.nav.flat(),
      ...W3_STRINGS,
      ...copy.lanes,
      ...copy.stages.flatMap(([name, rows, sentence]) => [name, ...(rows as string[]), sentence as string]),
      ...copy.steps.flat(),
    ];
    expect(W3_STRINGS).toHaveLength(6);
    for (const wanted of all) {
      expect(text(), wanted).toContain(wanted);
      // Present is not enough: the holder must be neither `hidden` nor under aria-hidden (clipping is allowed).
      const holders = [...document.querySelectorAll("*")].filter(
        (el) => el.children.length === 0 && el.textContent?.includes(wanted),
      );
      expect(holders.length, wanted).toBeGreaterThan(0);
      expect(
        holders.some((el) => !el.closest("[hidden], [aria-hidden='true']")),
        wanted,
      ).toBe(true);
    }
  });

  it("keeps every sentence in the DOM after the current step moves", () => {
    open();
    fireEvent.click(button(flowNames[4] ?? ""));
    fireEvent.click(button(stepNames[6] ?? ""));
    for (const [, , sentence] of copy.stages) expect(text()).toContain(sentence);
    for (const [, sentence] of copy.steps) expect(text()).toContain(sentence);
  });
});

describe("KW3.2: steps are list items holding a button", () => {
  const chapters = [
    { label: "flow", names: flowNames, scene: "flow" },
    { label: "ai", names: stepNames, scene: "lanes" },
  ] as const;

  it.each(chapters)("$label: every step is a native button inside an <li> of a list", ({ names }) => {
    open();
    for (const name of names) {
      const control = button(name);
      expect(control.tagName).toBe("BUTTON"); // a native button is what Tab, Enter and Space act on
      expect(control).toBeEnabled();
      expect(control.tabIndex).toBeGreaterThanOrEqual(0);
      const item = control.closest("li");
      expect(item, name).not.toBeNull();
      expect(["UL", "OL"]).toContain(item?.parentElement?.tagName);
    }
  });

  it.each(chapters)("$label: activating one sets aria-current=step on it and clears the one before", ({ names, scene }) => {
    const { pictures } = open();
    watchScrolls();
    const order = [2, 5, 0];
    for (const index of order) {
      const name = names[index] ?? "";
      fireEvent.click(button(name)); // what Enter and Space do on a native button
      expect(current([...names]), name).toEqual([name]);
      expect(pictures.at(-1)).toEqual({ scene, step: index });
    }
  });

  it("has no aria-live, role=status, role=alert or role=log anywhere in the explainer, before or after", () => {
    open();
    const none = () =>
      expect(document.querySelectorAll("[aria-live], [role='status'], [role='alert'], [role='log']")).toHaveLength(0);
    none();
    fireEvent.click(button(flowNames[3] ?? ""));
    fireEvent.click(button(stepNames[3] ?? ""));
    none();
  });

  it("the bar's chapter buttons, home and Sign in are buttons; Sign in reaches the page", () => {
    const { onSignIn } = open();
    const bar = document.querySelector("header") as HTMLElement;
    expect(bar).toHaveAttribute("inert"); // as in the mock, until it shows
    for (const [, label] of copy.nav) expect(within(bar).getByRole("button", { name: label })).toBeEnabled();
    fireEvent.click(within(bar).getByRole("button", { name: "Sign in" }));
    expect(onSignIn).toHaveBeenCalledTimes(1);
  });

  it("a step's activation reaches the field: the canvas is given the new picture", () => {
    open();
    const state = glStateOf(glCanvas());
    const before = state.uploads.length;
    fireEvent.click(button(flowNames[2] ?? ""));
    step(16);
    expect(state.uploads.length).toBeGreaterThan(before);
    expect(wellFormed()).toEqual([0, 0, 0]);
  });
});

describe("KW3.3: the canvas holds no text", () => {
  it.each([true, false])("webgl2 %s: aria-hidden canvases, nothing inside, no fillText or strokeText", (webgl2) => {
    env.webgl2 = webgl2;
    const drawn: string[] = [];
    const real = HTMLCanvasElement.prototype.getContext;
    const wrapped = new WeakMap<object, unknown>();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(function (this: HTMLCanvasElement, ...args: [string]) {
      const context = (real as (...a: unknown[]) => object | null).apply(this, args);
      if (!context) return context as never;
      if (!wrapped.has(context))
        wrapped.set(
          context,
          new Proxy(context, {
            get(target, name, receiver) {
              const value = Reflect.get(target, name, receiver);
              return typeof value === "function" && typeof name === "string"
                ? (...a: unknown[]) => {
                    drawn.push(name);
                    return value(...a);
                  }
                : value;
            },
          }),
        );
      return wrapped.get(context) as never;
    });
    open();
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
    expect(drawn.length).toBeGreaterThan(0); // the recorder saw the field draw
    expect(drawn.filter((n) => /^(fillText|strokeText)$/.test(n))).toEqual([]);
    expect(document.querySelector("#explainer canvas")).toBeNull(); // no picture of words inside the text
  });
});

describe("KW3.4: reduced motion", () => {
  const controls = () => [
    ["home", () => screen.getByRole("button", { name: /^Credit OS$/ })],
    ...copy.nav.map(([, label]) => [label, () => button(label as string)] as const),
    ["banner", () => button("What is Credit OS?")],
    ["stage", () => button(flowNames[3] ?? "")],
    ["step", () => button(stepNames[5] ?? "")],
  ] as const;

  it.each([true, false])("reduced=%s: every control starts a scroll, and its behavior is auto when reduced", (reduced) => {
    env.reduced = reduced;
    open();
    const scrolls = watchScrolls();
    const seen: string[] = [];
    for (const [label, find] of controls()) {
      const before = scrolls.length;
      fireEvent.click(find());
      expect(scrolls.length, `${label} starts a scroll`).toBeGreaterThan(before);
      seen.push(...scrolls.slice(before).map(([, o]) => o?.behavior ?? "unset"));
    }
    if (reduced) expect(new Set(seen)).toEqual(new Set(["auto"]));
    else expect(seen).toContain("smooth"); // the test can tell the two apart
  });

  it("the banner scrolls the explainer into view", () => {
    open();
    const scrolls = watchScrolls();
    fireEvent.click(button("What is Credit OS?"));
    expect(scrolls.some(([target]) => target === document.getElementById("explainer"))).toBe(true);
  });

  it.each([true, false])("reduced=%s: the text animations are off exactly when reduced (data-motion on the root)", (reduced) => {
    // jsdom applies no author style sheet or media query, so the reader's effect, no fade on a sentence, is
    // proven in the browser; the root's attribute is what the style sheet reads, and what a screen reader's
    // user can inspect, the same on every step.
    env.reduced = reduced;
    open();
    const root = document.getElementById("explainer") as HTMLElement;
    for (const name of [flowNames[0], stepNames[0], flowNames[4], stepNames[7]]) {
      fireEvent.click(button(name ?? ""));
      expect(root.dataset.motion).toBe(reduced ? "still" : "full");
    }
  });
});

describe("the forbidden terms", () => {
  it("none appears in the rendered text or in any label, title or alt, on any step", () => {
    open();
    for (const name of [...flowNames, ...stepNames]) fireEvent.click(button(name));
    const words = [
      text(),
      ...[...document.querySelectorAll("[aria-label], [title], [alt]")].flatMap((el) =>
        ["aria-label", "title", "alt"].map((a) => el.getAttribute(a) ?? ""),
      ),
    ]
      .join(" ")
      .toLowerCase();
    expect(words).toContain(copy.strings[0]?.toLowerCase());
    for (const term of forbidden.terms) expect(words, term).not.toContain(term);
  });
});
