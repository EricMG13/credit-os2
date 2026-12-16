// W4 answer key for plan rows KW3.1–KW3.5. The W3 interfaces and keys still apply.
//
// Fixed W4 interface:
// - field/scenes/index.ts: SceneName extends "symbol" | "pages" | "flow" | "lanes"
//   with "trace" | "coverage" | "library" | "signal" | "runs" | "end". sceneDots(scene,
//   width, height) returns 17,000 finite, deterministic [x, y, light, phase] dots in a
//   Float32Array, with distinct layouts. End is the symbol without currents at
//   [W * 0.6, H * 0.24, Math.min(H * 0.52, W * 0.32)].
// - sceneLight(picture) uses [0.28 + clamp(step / 2) * 0.75, 1.5, 0.3, 0.7] for Trace.
//   Coverage uses [2, 1, 0.22, 1], Library [2, 1, 0.3, 0.8], Signal [2, 1.4, 0.4, 1.2],
//   and End [2, 1.2, 0.14, 0.7]. Runs has a moving head or, for stills, a 0.6 head.
// - field/still.ts: drawStill(canvas, width, height, ratio, picture) lights Runs
//   through phase 0.6 and dims or omits phases after it. Reduced-motion WebGL uses
//   the same head and draws once per picture change without a frame loop.
// - Explainer keeps onSignIn() and onPicture(picture: Picture), adding narrow?: boolean
//   (default false). Wide mode has all five copy.nav buttons in the labelled header nav.
//   #explainer-trace has the heading, subtitle, illustrated ratio, captioned table and
//   filing label. Its three native list-item buttons emit { scene: "trace", step } in
//   list order. #explainer-parts has the four named list-item buttons with their own
//   sentences and all stage labels. Its buttons emit the matching scene with step 0.
//   Both sets mark only the activated button aria-current="step" immediately and scroll.
//   #explainer-gain has both headings, the audience dl, the limitations ul and the
//   "Sign in to Credit OS" button calling onSignIn. No live regions in the explainer.
// - Narrow mode uses headings and lists in normal flow, preserves the full frozen copy
//   and calls onSignIn from the same closing button. It has no bar, pinned layout or
//   canvas. The real front entry below 1024px mounts this explainer for signed-out
//   readers without mounting DotField, and keeps the real sign-in form usable at 320px.
import { act, fireEvent, render, within } from "@testing-library/react";
import { useState } from "react";
import type * as ReactDOMClient from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { env, installDoubles, pendingNow, states, step, stillDraws } from "../field/canvasDouble";
import { DotField } from "../field/DotField";
import { recordContexts } from "../field/glRecorder";
import type { Picture } from "../field/scenes";
import copy from "../keys/explainer-copy.json";
import forbidden from "../keys/forbidden-terms.json";
import panelCopy from "../keys/panel-copy.json";
import { Explainer } from "./Explainer";

const appRoots = vi.hoisted(() => new Map<HTMLElement, ReactDOMClient.Root>());

// Keep the actual React root so the key can unmount what the entry mounted.
vi.mock("react-dom/client", async (importOriginal) => {
  const client = await importOriginal<typeof ReactDOMClient>();
  return {
    ...client,
    createRoot(...args: Parameters<typeof client.createRoot>) {
      const root = client.createRoot(...args);
      const [container] = args;
      if (container instanceof HTMLElement && container.id === "root")
        appRoots.set(container, root);
      return root;
    },
  };
});

installDoubles();

const SIGN_IN = "Sign in to Credit OS";
const NAV_LABEL = "What is Credit OS";
const PART_SCENES = ["coverage", "library", "signal", "runs"] as const;
const CHAPTERS = ["intro", "flow", "ai", "trace", "parts", "gain"] as const;
const TRACE_TITLE = "Every figure leads back to its page";
const TRACE_LABELS = [
  "Pick any number in a report and open the calculation behind it, then the page it came from.",
  "Net leverage, as a report states it",
  "The page in the filing",
];
const PARTS_TITLE = "Four places to work";
const PART_LABELS = [
  "Spread",
  "Leverage",
  ...copy.issuers,
  ...copy.changeLabels,
  ...copy.signalSources,
  "Your issuers",
  "Each block is a module; it fills as the module finishes",
];
const AUDIENCES = copy.strings.slice(
  copy.strings.indexOf("Portfolio managers"),
  copy.strings.indexOf("What it will not do"),
);
const LIMITATIONS = [
  "Fill a gap. Missing information is shown as missing, never as zero.",
  "Spend without a limit. A person approves the limit before a run starts.",
  "Decide for you. A recommendation stays proposed until an analyst confirms it.",
];

function required<T>(value: T | null | undefined, description: string): T {
  if (value === null || value === undefined) throw new Error(`Missing ${description}`);
  return value;
}

const NAV_LABELS = copy.nav.map(([, label]) => required(label, "frozen chapter label"));
const ALL_WORDS = [
  ...copy.strings,
  ...NAV_LABELS,
  ...copy.stages.flat(2),
  ...copy.steps.flat(),
  ...copy.lanes,
  ...copy.parts.flat(),
  ...copy.table.flat(),
  ...copy.issuers,
  ...copy.changeLabels,
  ...copy.signalSources,
];

const textOf = (value: string | null) => (value ?? "").replace(/\s+/g, " ").trim();

function expectTexts(scope: HTMLElement, expected: readonly string[]) {
  const found = new Set<string>();
  for (const element of scope.querySelectorAll("*")) {
    if (element.closest("canvas, script, style, [hidden], [aria-hidden='true']")) continue;
    const own = [...element.childNodes]
      .filter((node) => node.nodeType === Node.TEXT_NODE)
      .map((node) => node.textContent)
      .join("");
    found.add(textOf(own));
    found.add(textOf(element.textContent));
  }
  expect([...new Set(expected)].filter((value) => !found.has(value))).toEqual([]);
}

function expectNoForbiddenTerms(scope: HTMLElement) {
  const walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT);
  const pieces: string[] = [];
  for (let node = walker.nextNode(); node; node = walker.nextNode())
    pieces.push(node.textContent ?? "");
  for (const element of [scope, ...scope.querySelectorAll("[aria-label], [alt], [title]")]) {
    for (const attr of ["aria-label", "alt", "title"])
      pieces.push(element.getAttribute(attr) ?? "");
  }
  const text = [scope.textContent, ...pieces].join(" ").toLowerCase();
  expect(forbidden.terms.filter((term) => text.includes(term.toLowerCase()))).toEqual([]);
}

const noLiveRegions = (root: HTMLElement) => {
  const live = "[aria-live], [role='alert'], [role='status'], [role='log']";
  expect(root.matches(live)).toBe(false);
  expect(root.querySelectorAll(live)).toHaveLength(0);
};

function expectH2(scope: HTMLElement, name: string) {
  expect(within(scope).getByRole("heading", { name, level: 2 }).tagName).toBe("H2");
}

const button = (scope: HTMLElement, name: string) => within(scope).getByRole("button", { name });
const explainerIn = (scope: HTMLElement) =>
  required(scope.querySelector<HTMLElement>("#explainer"), "#explainer");
const chapterIn = (scope: HTMLElement, key: (typeof CHAPTERS)[number]) =>
  required(scope.querySelector<HTMLElement>(`#explainer-${key}`), `#explainer-${key}`);

interface Scroll {
  behavior: unknown;
  top: unknown;
}

const undo: (() => void)[] = [];
afterEach(() => {
  for (const restore of undo.splice(0).reverse()) restore();
});

function replace(target: object, property: string, value: unknown) {
  const previous = Object.getOwnPropertyDescriptor(target, property);
  Object.defineProperty(target, property, { configurable: true, writable: true, value });
  undo.push(() => {
    if (previous) Object.defineProperty(target, property, previous);
    else Reflect.deleteProperty(target, property);
  });
}

function watchScrolls() {
  const calls: Scroll[] = [];
  const record = (...args: unknown[]) => {
    const [first, second] = args;
    if (typeof first === "object" && first !== null) {
      calls.push({
        behavior: "behavior" in first ? first.behavior : undefined,
        top: "top" in first ? first.top : undefined,
      });
    } else calls.push({ behavior: undefined, top: second });
  };
  for (const name of ["scrollTo", "scroll", "scrollBy"]) replace(window, name, record);
  for (const name of ["scrollTo", "scroll", "scrollBy", "scrollIntoView"])
    replace(Element.prototype, name, record);
  return calls;
}

function layOutWide(root: HTMLElement) {
  for (const [index, key] of CHAPTERS.entries()) {
    const section = chapterIn(root, key);
    const height = env.height * 2;
    const top = env.height + height * index;
    Object.defineProperties(section, {
      offsetTop: { configurable: true, value: top },
      offsetHeight: { configurable: true, value: height },
      getBoundingClientRect: {
        configurable: true,
        value: () => new DOMRect(0, top - window.scrollY, env.width, height),
      },
    });
  }
  for (const name of ["scrollY", "pageYOffset"]) replace(window, name, env.height);
  act(() => {
    window.dispatchEvent(new Event("scroll"));
  });
  step(16);
}

async function withPage(width: number, check: (host: HTMLElement) => void) {
  env.width = width;
  vi.resetModules();
  const baseMatchMedia = window.matchMedia;
  vi.spyOn(window, "matchMedia").mockImplementation((query) => {
    const media = baseMatchMedia(query);
    return query === "(min-width: 1024px)" ? { ...media, matches: width >= 1024 } : media;
  });
  const host = document.createElement("div");
  host.id = "root";
  document.body.append(host);
  const listening = vi.mocked(window.addEventListener);
  const before = listening.mock.calls.length;
  try {
    await act(async () => {
      await import("../main");
    });
    check(host);
  } finally {
    act(() => {
      appRoots.get(host)?.unmount();
    });
    appRoots.delete(host);
    host.remove();
    for (const [type, listener, options] of listening.mock.calls.slice(before)) {
      if (type === "pageshow") window.removeEventListener(type, listener, options);
    }
  }
}

function Wide({ onPicture }: { onPicture: (picture: Picture) => void }) {
  const [picture, setPicture] = useState<Picture>({ scene: "symbol", step: 0 });
  return (
    <>
      <DotField picture={picture} sweeping={false} onSwept={vi.fn()} />
      <Explainer
        onSignIn={vi.fn()}
        onPicture={(next) => {
          setPicture(next);
          onPicture(next);
        }}
      />
    </>
  );
}

function expectListButtons(controls: HTMLElement[]) {
  const items = controls.map((control) => {
    expect(control.tagName).toBe("BUTTON");
    expect(control).toBeEnabled();
    expect(control.tabIndex).toBeGreaterThanOrEqual(0);
    const item = required(control.closest("li"), "a step's own list item");
    expect(["OL", "UL"]).toContain(item.parentElement?.tagName);
    return item;
  });
  expect(new Set(items).size).toBe(controls.length);
  return items;
}

function traceButtons(root: HTMLElement) {
  const controls = within(chapterIn(root, "trace")).getAllByRole("button");
  expect(controls).toHaveLength(3);
  return controls;
}

const partButtons = (root: HTMLElement) =>
  copy.parts.map(([name]) => button(chapterIn(root, "parts"), required(name, "frozen part name")));
const navIn = (root: HTMLElement) =>
  within(required(root.querySelector<HTMLElement>("header"), "explainer header")).getByRole(
    "navigation",
    { name: NAV_LABEL },
  );

describe("W4 wide chapters", () => {
  it("KW3.1: all frozen copy is in the DOM at once and free of forbidden terms", () => {
    const { container } = render(<Explainer onSignIn={vi.fn()} onPicture={vi.fn()} />);
    const root = explainerIn(container);
    expectTexts(root, ALL_WORDS);
    expectNoForbiddenTerms(root);
    watchScrolls();
    for (const control of [...traceButtons(root), ...partButtons(root)]) {
      fireEvent.click(control);
      expectTexts(root, ALL_WORDS);
      expectNoForbiddenTerms(root);
    }
  });

  it("KW3.2: all five bar labels name native chapter buttons in order", () => {
    const { container } = render(<Explainer onSignIn={vi.fn()} onPicture={vi.fn()} />);
    const root = explainerIn(container);
    layOutWide(root);
    const nav = navIn(root);
    const controls = within(nav).getAllByRole("button");
    expect(controls).toEqual(NAV_LABELS.map((label) => button(nav, label)));
    for (const control of controls) {
      expect(control.tagName).toBe("BUTTON");
      expect(control).toBeEnabled();
    }
  });

  it("KW3.2: Trace and Parts mark, scroll, and emit their pictures immediately", () => {
    const onPicture = vi.fn<(picture: Picture) => void>();
    const scrolls = watchScrolls();
    const { container } = render(<Explainer onSignIn={vi.fn()} onPicture={onPicture} />);
    const root = explainerIn(container);
    layOutWide(root);
    const trace = traceButtons(root);
    const parts = partButtons(root);
    expectListButtons(trace);
    expectListButtons(parts).forEach((item, index) => {
      const [, sentence] = required(copy.parts[index], "frozen part");
      expectTexts(item, [required(sentence, "frozen part sentence")]);
    });

    const pick = (controls: HTMLElement[], index: number, scene: string, stepIndex: number) => {
      const control = required(controls[index], "step button");
      noLiveRegions(root);
      const before = scrolls.length;
      onPicture.mockClear();
      fireEvent.click(control);
      expect(controls.filter((item) => item.getAttribute("aria-current") === "step")).toEqual([
        control,
      ]);
      expect(onPicture.mock.calls).toEqual([[{ scene, step: stepIndex }]]);
      expect(scrolls.length).toBeGreaterThan(before);
      noLiveRegions(root);
    };
    for (const index of [2, 1, 0]) pick(trace, index, "trace", index);
    for (const index of [1, 2, 3, 0])
      pick(parts, index, required(PART_SCENES[index], "part scene"), 0);
  });

  it("KW3.2: the closing chapter has paired audience copy, limits and the sign-in action", () => {
    const onSignIn = vi.fn();
    const { container } = render(<Explainer onSignIn={onSignIn} onPicture={vi.fn()} />);
    const gain = chapterIn(explainerIn(container), "gain");
    expectH2(gain, "What you get");
    expectH2(gain, "What it will not do");
    const definitions = [...gain.querySelectorAll("dl dt, dl dd")].map((el) => [
      el.tagName,
      textOf(el.textContent),
    ]);
    expect(definitions).toEqual(AUDIENCES.map((line, i) => [i % 2 === 0 ? "DT" : "DD", line]));
    expect([...gain.querySelectorAll("ul > li")].map((el) => textOf(el.textContent))).toEqual(
      LIMITATIONS,
    );
    fireEvent.click(button(gain, SIGN_IN));
    expect(onSignIn).toHaveBeenCalledTimes(1);
  });

  it.each([true, false])("KW3.3: WebGL2 %s exposes figure words in HTML", (webgl2) => {
    env.webgl2 = webgl2;
    const recorder = recordContexts();
    watchScrolls();
    const { container } = render(<Wide onPicture={vi.fn()} />);
    const root = explainerIn(container);
    for (const control of [...traceButtons(root), ...partButtons(root)]) {
      fireEvent.click(control);
      step(16);
    }
    const canvases = [...container.querySelectorAll("canvas")];
    expect(canvases.length).toBeGreaterThan(0);
    for (const canvas of canvases) {
      expect(canvas).toHaveAttribute("aria-hidden", "true");
      expect(canvas.childNodes).toHaveLength(0);
    }
    expect(root.querySelector("canvas")).toBeNull();
    const draws = webgl2 ? states().flatMap((state) => state.draws).length : stillDraws();
    expect(draws).toBeGreaterThan(0);
    expect(recorder.calls2d.filter((name) => /^(fillText|strokeText)$/.test(name))).toEqual([]);

    const trace = chapterIn(root, "trace");
    expectH2(trace, TRACE_TITLE);
    expectTexts(trace, TRACE_LABELS);
    const caption = "Illustrative figures, $m";
    const table = within(trace).getByRole("table", { name: caption });
    expect(table.querySelector("caption")).toHaveTextContent(caption);
    expect(
      [...table.querySelectorAll("tbody tr")].map((row) =>
        [...row.querySelectorAll("th, td")].map((cell) => textOf(cell.textContent)),
      ),
    ).toEqual(copy.table);

    const parts = chapterIn(root, "parts");
    expectH2(parts, PARTS_TITLE);
    expectTexts(parts, [...PART_LABELS, ...copy.parts.flat()]);
  });
});

describe("KW3.4: reduced motion on the real entry", () => {
  it("uses instant scrolls for the W4 controls and draws each changed picture once", async () => {
    env.reduced = true;
    const scrolls = watchScrolls();
    await withPage(1440, (host) => {
      const root = explainerIn(host);
      layOutWide(root);
      const nav = navIn(root);
      const trace = traceButtons(root);
      const parts = partButtons(root);
      const controls = [
        button(nav, "Information flow"),
        button(nav, "How it uses AI"),
        button(nav, "Tracing a figure"),
        ...[...trace].reverse(),
        button(nav, "The parts"),
        ...parts.slice(1),
        required(parts[0], "Coverage button"),
        button(nav, "What you get"),
      ];
      const pointDraws = () =>
        states().flatMap((state) => state.draws.filter(({ count }) => count === 17_000)).length;
      for (const control of controls) {
        const before = scrolls.length;
        const drawn = pointDraws();
        const state = required(states()[0], "reduced-motion WebGL context");
        const uniforms = state.uniforms.length;
        fireEvent.click(control);
        step(16);
        const triggered = scrolls.slice(before);
        expect(triggered.length, control.textContent ?? "").toBeGreaterThan(0);
        expect(new Set(triggered.map(({ behavior }) => behavior))).toEqual(new Set(["auto"]));
        expect(pointDraws()).toBe(drawn + 1);
        expect(pendingNow()).toBe(0);
        if (control.textContent === "Runs") {
          const light = state.uniforms.slice(uniforms).filter((values) => values.length === 4);
          expect(light).toHaveLength(2);
          expect(light[1]?.[0]).toBe(0.6);
        }
        step(16);
        expect(pointDraws()).toBe(drawn + 1);
      }
      const before = scrolls.length;
      fireEvent.click(button(chapterIn(root, "gain"), SIGN_IN));
      expect(scrolls.slice(before)).toEqual([{ behavior: "auto", top: 0 }]);
      expect(within(host).getByLabelText("Work email")).toHaveFocus();
      expect(pendingNow()).toBe(0);
    });
  });
});

function expectNarrow(root: HTMLElement) {
  expect(root.querySelector("header nav, nav[aria-label='What is Credit OS'], .pin")).toBeNull();
  expect(document.querySelectorAll("canvas")).toHaveLength(0);
  for (const title of [
    "Thousands of pages in. One credit view out.",
    "How information flows",
    "AI does the reasoning. Code does the checking. People decide.",
    TRACE_TITLE,
    PARTS_TITLE,
    "What you get",
    "What it will not do",
  ]) {
    expectH2(root, title);
  }
  const lists = [...root.querySelectorAll("ul > li, ol > li, dl dt, dl dd")].map((item) =>
    textOf(item.textContent),
  );
  for (const row of [...copy.stages, ...copy.steps, ...copy.parts]) {
    const sentence = required(row.at(-1), "frozen step sentence");
    if (typeof sentence !== "string") throw new Error("Expected a frozen step sentence");
    expect(lists.some((item) => item.includes(sentence)), sentence).toBe(true);
  }
  for (const line of [...TRACE_LABELS.slice(1), ...AUDIENCES, ...LIMITATIONS])
    expect(lists.some((item) => item.includes(line)), line).toBe(true);
  expectTexts(root, ALL_WORDS);
  expectNoForbiddenTerms(root);
  noLiveRegions(root);
}

describe("KW3.5: the narrow text form", () => {
  it("renders the complete explainer in normal flow and calls onSignIn", () => {
    const onSignIn = vi.fn();
    // Pass the new prop through to the actual component on both revisions.
    const narrow = { narrow: true };
    const { container } = render(<Explainer {...narrow} onSignIn={onSignIn} onPicture={vi.fn()} />);
    const root = explainerIn(container);
    expectNarrow(root);
    fireEvent.click(button(root, SIGN_IN));
    expect(onSignIn).toHaveBeenCalledTimes(1);
  });

  it.each([1000, 320])("mounts all chapters and the real sign-in form at %ipx", async (width) => {
    const scrolls = watchScrolls();
    await withPage(width, (host) => {
      const form = required(host.querySelector("form"), "sign-in form");
      const email = within(form).getByLabelText("Work email");
      const passcode = within(form).getByLabelText("Passcode");
      expect(email).toBeEnabled();
      expect(passcode).toBeEnabled();
      fireEvent.change(email, { target: { value: "analyst@example.test" } });
      fireEvent.click(button(form, panelCopy.signIn.button));
      expect(within(form).getByRole("alert")).toHaveTextContent(panelCopy.messages.passcodeEmpty);
      expect(passcode).toHaveFocus();

      const root = explainerIn(host);
      expectNarrow(root);
      const before = scrolls.length;
      fireEvent.click(button(root, SIGN_IN));
      expect(scrolls.slice(before).map(({ top }) => top)).toEqual([0]);
      expect(email).toHaveFocus();
      expect(email).toHaveValue("analyst@example.test");
    });
  });
});
