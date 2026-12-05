// R16-37: scrollClear clears the sticky header by arithmetic (S6-Q26: no pinned column any more). jsdom lays nothing out, so the
// geometry is written by hand onto the nodes as own properties; every expected scroll is worked from it by hand.
import type { FocusEvent } from "react";
import { scrollClear } from "./scrollClear";

const rect = (left: number, top: number, width: number, height: number) =>
  ({
    left,
    top,
    right: left + width,
    bottom: top + height,
    width,
    height,
    x: left,
    y: top,
    toJSON: () => ({}),
  }) as DOMRect;

function found<T>(node: T | null): T {
  if (node === null) throw new Error("fixture node missing");
  return node;
}

function setup() {
  const box = document.createElement("div");
  box.innerHTML =
    '<table><thead><tr><th>Issuer</th><th><button id="head">Net</button></th></tr></thead>' +
    '<tbody><tr><td><button id="pinned">Open</button></td><td><button id="cell">x</button></td></tr></tbody></table>';
  document.body.append(box);
  // Box on screen at left 100, top 200; a 1px border; 800 x 400 inside; scrolled 500 across and 300 down.
  box.getBoundingClientRect = () => rect(100, 200, 802, 402);
  Object.defineProperties(box, {
    clientLeft: { value: 1 },
    clientTop: { value: 1 },
    clientWidth: { value: 800 },
    clientHeight: { value: 400 },
  });
  box.scrollLeft = 500;
  box.scrollTop = 300;
  // The header row is 33 high: the clear area is x 101..901, y 234..601.
  found(box.querySelector("thead")).getBoundingClientRect = () => rect(101, 201, 800, 33);
  const scrolled = vi.fn();
  for (const node of box.querySelectorAll("button")) node.scrollIntoView = scrolled;
  const at = (id: string, left: number, top: number, right: number, bottom: number) => {
    const node = found(box.querySelector<HTMLElement>(`#${id}`));
    node.getBoundingClientRect = () => rect(left, top, right - left, bottom - top);
    return node;
  };
  const focus = (target: HTMLElement) => {
    scrollClear({ currentTarget: box, target } as unknown as FocusEvent<HTMLElement>);
    return { left: box.scrollLeft, top: box.scrollTop };
  };
  return { box, at, focus, scrolled };
}

afterEach(() => {
  document.body.replaceChildren();
  vi.restoreAllMocks();
});

// S6-Q26: the R16-44 top-bar branch and its tests (grid row under the top bar scrolls the page; pointer focus never
// does; a clear grid top never does) are deleted, as are the pinned-column tests (a pinned cell, a control pinned on
// both axes). R16-44 moves to CSS `scroll-margin-top` on the grid's rows (S6-Q38; B5), not retired.
function boxSetup(label: string) {
  const s = setup();
  s.box.setAttribute("aria-label", label);
  const bar = document.createElement("div");
  bar.className = "cs-topbar";
  bar.getBoundingClientRect = () => rect(0, 0, 1440, 48);
  document.body.append(bar);
  const scrollBy = vi.spyOn(window, "scrollBy").mockImplementation(() => undefined);
  const focused = (id: string) => {
    const cell = s.at(id, 400, 300, 480, 332);
    cell.focus();
    return s.focus(cell);
  };
  return { ...s, scrollBy, focused };
}

describe("scrollClear", () => {
  it("a body cell past the box's left edge is scrolled in, and no more vertically", () => {
    const { at, focus } = setup();
    // The clear left edge is 101; left 90 is 11 short: scrollLeft 500 - 11 = 489. Rows 300..332 are inside y 234..601.
    expect(focus(at("cell", 90, 300, 170, 332))).toEqual({ left: 489, top: 300 });
  });

  it("a header control past the right edge scrolls across and never down", () => {
    const { at, focus } = setup();
    // right 960 is 59 past the clear edge 901: scrollLeft 500 + 59 = 559. The header is stuck on y.
    expect(focus(at("head", 880, 205, 960, 230))).toEqual({ left: 559, top: 300 });
  });

  it("a body cell under the sticky header is scrolled below it", () => {
    const { at, focus } = setup();
    // top 220 is 14 short of the clear edge 234: scrollTop 300 - 14 = 286.
    expect(focus(at("cell", 400, 220, 480, 252))).toEqual({ left: 500, top: 286 });
  });

  it("the box's own focus changes nothing", () => {
    const { box, focus } = setup();
    expect(focus(box)).toEqual({ left: 500, top: 300 });
  });

  it("keyboard focus in the Trend table box never scrolls the page", () => {
    const { focused, scrollBy } = boxSetup("Trend table");
    focused("cell");
    expect(scrollBy).not.toHaveBeenCalled();
  });

  it("keyboard focus in the Scatter table box never scrolls the page", () => {
    const { focused, scrollBy } = boxSetup("Scatter table");
    focused("cell");
    expect(scrollBy).not.toHaveBeenCalled();
  });
});
