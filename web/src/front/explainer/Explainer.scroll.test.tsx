// Where the explainer reads the page and when it stops waiting for a scroll (W3-02, W3-04, mx-precise L5),
// with the sections laid out by stand-ins, since jsdom lays nothing out.
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { env, installDoubles } from "../field/canvasDouble";
import type { Picture } from "../field/scenes";
import copy from "../keys/explainer-copy.json";
import { Explainer } from "./Explainer";

installDoubles();

const WINDOW = 900;
// [top, height] of each section, with the window 900 high.
const LAYOUT: Record<string, [number, number]> = {
  "explainer-intro": [WINDOW, WINDOW * 1.35],
  "explainer-flow": [WINDOW * 2.35, WINDOW * 3.4],
  "explainer-ai": [WINDOW * 5.75, WINDOW * 3.6],
};
const AI_TITLE_HEIGHT = 150;
const [FLOW_TOP, FLOW_HEIGHT] = LAYOUT["explainer-flow"] ?? [0, 0];
const STAGES = copy.stages.map(([name]) => name as string);
/** The scroll position in the middle of a stage of "How information flows". */
const inStage = (k: number) => FLOW_TOP + (FLOW_HEIGHT - WINDOW) * ((k + 0.5) / STAGES.length);
const [AI_TOP, AI_HEIGHT] = LAYOUT["explainer-ai"] ?? [0, 0];
/** The scroll position in the middle of a step of "How it uses AI". */
const inStep = (i: number) => AI_TOP + (AI_HEIGHT - WINDOW) * ((i + 0.5) / copy.steps.length);

const undo: (() => void)[] = [];
afterEach(() => {
  while (undo.length) undo.pop()?.();
});
function patch(target: object, name: string, descriptor: PropertyDescriptor) {
  const before = Object.getOwnPropertyDescriptor(target, name);
  Object.defineProperty(target, name, { configurable: true, ...descriptor });
  undo.push(() => {
    if (before) Object.defineProperty(target, name, before);
    else Reflect.deleteProperty(target, name);
  });
}
let scrolledTo = 0;
function layOut() {
  patch(HTMLElement.prototype, "offsetHeight", {
    get(this: HTMLElement) {
      if (this.classList.contains("ai")) return AI_TITLE_HEIGHT;
      return Number.parseFloat(this.style.height) || 0;
    },
  });
  const plain = Reflect.get(Element.prototype, "getBoundingClientRect");
  patch(Element.prototype, "getBoundingClientRect", {
    writable: true,
    value(this: Element) {
      const place = LAYOUT[this.id];
      return place ? ({ top: place[0] - scrolledTo } as DOMRect) : plain.call(this);
    },
  });
  patch(window, "scrollTo", { writable: true, value: vi.fn() });
}
function scrollAt(y: number) {
  scrolledTo = y;
  patch(window, "scrollY", { get: () => y });
}
const moveTo = (y: number, event = "scroll") => {
  scrollAt(y);
  act(() => {
    window.dispatchEvent(new Event(event));
  });
};
async function open(y = 0) {
  layOut();
  scrollAt(y);
  const pictures: Picture[] = [];
  const onPicture = (picture: Picture) => pictures.push(picture);
  render(<Explainer onSignIn={vi.fn()} onPicture={onPicture} />);
  await act(async () => {
    await Promise.resolve();
  });
  return pictures;
}
const stage = (k: number) => screen.getByRole("button", { name: STAGES[k] ?? "" });
const marked = () => STAGES.filter((_, k) => stage(k).getAttribute("aria-current") === "step");

describe("a page that opens part way down", () => {
  it("marks the stage it is at, shows the bar and asks for the picture of that stage", async () => {
    // Wrong: the page reads nothing until the first scroll: stage 0, an inert bar, the symbol.
    const where = 3;
    const pictures = await open(inStage(where));
    expect(marked()).toEqual([STAGES[where]]);
    expect(document.querySelector("header")).not.toHaveAttribute("inert");
    expect(pictures.at(-1)).toEqual({ scene: "flow", step: where });
  });

  it("at the top asks for the symbol and keeps the bar inert", async () => {
    const pictures = await open(0);
    expect(pictures.at(-1)).toEqual({ scene: "symbol", step: 0 });
    expect(document.querySelector("header")).toHaveAttribute("inert");
  });
});

describe("waiting for a scroll the page started", () => {
  it("does not wait for a scroll the page is already at, so a drag of the scroll bar moves the marks", async () => {
    // Wrong: the wait begins at once, and no scroll or scrollend comes to end it.
    await open(inStage(3));
    fireEvent.click(stage(3));
    moveTo(inStage(1));
    expect(marked()).toEqual([STAGES[1]]);
  });

  it("ends when the pointer is pressed, as on the scroll bar, while a scroll goes on", async () => {
    await open(0);
    fireEvent.click(stage(3)); // a scroll to stage 3 begins; the stand-in does not scroll
    moveTo(inStage(1), "pointerdown");
    moveTo(inStage(1));
    expect(marked()).toEqual([STAGES[1]]);
  });

  it("keeps the selected still when a previous scroll ends before the new scroll moves", async () => {
    const start = inStage(4);
    const pictures = await open(start);
    fireEvent.click(stage(0));
    moveTo(start, "scrollend");

    expect(marked()).toEqual([STAGES[0]]);
    expect(pictures).toEqual([
      { scene: "flow", step: 4 },
      { scene: "flow", step: 0 },
    ]);

    moveTo(inStage(2));
    expect(pictures.at(-1)).toEqual({ scene: "flow", step: 0 });
    moveTo(inStage(0), "scrollend");
    moveTo(inStage(1));
    expect(pictures.at(-1)).toEqual({ scene: "flow", step: 1 });
  });

  it("ends when several small steps carry the window away from the target", async () => {
    const start = inStage(4);
    const pictures = await open(start);
    fireEvent.click(stage(1)); // the target is above the window
    moveTo(start + 3);
    expect(marked()).toEqual([STAGES[1]]);
    moveTo(start + 6);
    expect(marked()).toEqual([STAGES[4]]);
    moveTo(start + 9);
    expect(marked()).toEqual([STAGES[4]]);
    expect(pictures.at(-1)).toEqual({ scene: "flow", step: 4 });
  });
});

it("reads the committed section height after a height-only resize without another scroll", async () => {
  const pictures = await open(3235);
  expect(marked()).toEqual([STAGES[3]]);
  expect(pictures.at(-1)).toEqual({ scene: "flow", step: 3 });

  env.height = 1000;
  await act(async () => {
    window.dispatchEvent(new Event("resize"));
    await Promise.resolve();
  });

  expect(marked()).toEqual([STAGES[2]]);
  expect(pictures.at(-1)).toEqual({ scene: "flow", step: 2 });
});

describe("the explainer's place in the page", () => {
  it("is a labelled region of its own", async () => {
    await open(0);
    const region = screen.getByRole("region", { name: "What is Credit OS" });
    expect(region).toHaveAttribute("id", "explainer");
    expect(region).toContainElement(document.querySelector("header"));
  });

  it("keeps a margin to the right of its sentences as to the left", async () => {
    await open(0);
    const sentence = document.querySelector<HTMLElement>(".say");
    expect(sentence?.style.right).toBe(sentence?.style.left);
    expect(sentence?.style.right).not.toBe("");
  });

  it("starts the AI chapter sentences under its heading, whatever lines it takes", async () => {
    await open(0);
    const section = document.getElementById("explainer-ai");
    expect(section?.style.getPropertyValue("--ai-head")).toBe(`${String(AI_TITLE_HEIGHT)}px`);
  });
});

describe("a scroll the page starts from the bar", () => {
  it.each(["Credit OS", "Sign in"])(
    "%s shows the symbol at once and the steps it passes do not move the picture",
    async (name) => {
      // Wrong: the button only waits for the scroll, so the picture and the marks stay where they were.
      const pictures = await open(inStep(4));
      const bar = document.querySelector("header.bar");
      const ai = screen.getByRole("button", { name: "How it uses AI" });
      expect(pictures.at(-1)).toEqual({ scene: "lanes", step: 4 });
      expect(bar).toHaveClass("on");
      expect(bar).not.toHaveAttribute("inert");
      fireEvent.click(screen.getByRole("button", { name }));
      expect(bar).toHaveAttribute("inert");
      expect(bar).not.toHaveClass("on");
      expect(pictures.at(-1)).toEqual({ scene: "symbol", step: 0 });
      expect(ai).not.toHaveAttribute("aria-current");
      moveTo(1200);
      expect(bar).toHaveAttribute("inert");
      expect(bar).not.toHaveClass("on");
      expect(pictures.at(-1)).toEqual({ scene: "symbol", step: 0 });
      moveTo(1200, "scrollend");
      expect(bar).not.toHaveAttribute("inert");
      expect(bar).toHaveClass("on");
      expect(pictures.at(-1)).toEqual({ scene: "pages", step: 0 });
    },
  );

  it("ends its wait when a scroll with no input event turns away from where it was going", async () => {
    // Wrong: only an input event, arrival or scrollend ends the wait, so a drag of the scroll bar is ignored.
    await open(inStage(5));
    fireEvent.click(stage(1));
    moveTo(inStage(3));
    expect(marked()).toEqual([STAGES[1]]);
    moveTo(inStage(4));
    expect(marked()).toEqual([STAGES[4]]);
  });
});
