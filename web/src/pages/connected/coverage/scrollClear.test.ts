// R16-43: scrollClear clears the sticky header and the pinned column by arithmetic. jsdom lays nothing out, so the
// geometry is written by hand onto the nodes as own properties; every expected scroll is worked from it by hand.
import type { FocusEvent } from "react";
import { scrollClear } from "./scrollClear";

const rect = (left: number, top: number, width: number, height: number) =>
  ({ left, top, right: left + width, bottom: top + height, width, height, x: left, y: top, toJSON: () => ({}) }) as DOMRect;

function found<T>(node: T | null): T {
  if (node === null) throw new Error("fixture node missing");
  return node;
}

function setup() {
  const box = document.createElement("div");
  box.innerHTML =
    '<table><thead><tr><th class="cs-cov-name">Issuer</th><th><button id="head">Net</button></th></tr></thead>' +
    '<tbody><tr><td class="cs-cov-name"><button id="pinned">Open</button></td><td><button id="cell">x</button></td></tr></tbody></table>';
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
  // Pinned header 208 wide; the header row 33 high: the clear area is x 309..901, y 234..601.
  found(box.querySelector("thead th.cs-cov-name")).getBoundingClientRect = () => rect(101, 201, 208, 33);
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

// R16-44: the page correction. The grid box's top is -267 (scrolled 267 above the viewport), the top bar ends at 48:
// the header must sit at 48 + 16 = 64, so the page scrolls by -267 - 64 = -331.
function pageSetup(label: string) {
  const s = setup();
  s.box.setAttribute("aria-label", label);
  s.box.getBoundingClientRect = () => rect(100, -267, 802, 402);
  const bar = document.createElement("div");
  bar.className = "cs-topbar";
  bar.getBoundingClientRect = () => rect(0, 0, 1440, 48);
  document.body.append(bar);
  const scrollBy = vi.spyOn(window, "scrollBy").mockImplementation(() => undefined);
  // jsdom reports every focus as :focus-visible; Chrome reports false after a pointer press, so a pointer or
  // programmatic-after-pointer focus is simulated by the answer Chrome gives.
  const focused = (id: string, visible: boolean) => {
    // A body cell wholly inside the box's clear area, so the box's own arithmetic moves nothing.
    const cell = s.at(id, 400, -100, 480, -70);
    const matches = cell.matches.bind(cell);
    vi.spyOn(cell, "matches").mockImplementation((query) => (query === ":focus-visible" ? visible : matches(query)));
    cell.focus();
    return s.focus(cell);
  };
  return { ...s, scrollBy, focused };
}

describe("scrollClear", () => {
  it("a body cell under the pinned column is scrolled right of it, and no more vertically", () => {
    const { at, focus } = setup();
    // left 250 is 59 short of the clear edge 309: scrollLeft 500 - 59 = 441. Rows 300..332 are inside y 234..601.
    expect(focus(at("cell", 250, 300, 330, 332))).toEqual({ left: 441, top: 300 });
  });

  it("a pinned cell below the header scrolls vertically only, and never calls scrollIntoView", () => {
    const { at, focus, scrolled } = setup();
    // top 220 is 14 short of the clear edge 234: scrollTop 300 - 14 = 286. It is stuck on x: scrollLeft stays.
    expect(focus(at("pinned", 102, 220, 200, 252))).toEqual({ left: 500, top: 286 });
    expect(scrolled).not.toHaveBeenCalled();
  });

  it("a header control past the right edge scrolls across and never down", () => {
    const { at, focus } = setup();
    // right 960 is 59 past the clear edge 901: scrollLeft 500 + 59 = 559. The header is stuck on y.
    expect(focus(at("head", 880, 205, 960, 230))).toEqual({ left: 559, top: 300 });
  });

  it("a control pinned on both axes changes nothing", () => {
    const { box, focus } = setup();
    const pinnedHead = document.createElement("button");
    found(box.querySelector("thead th.cs-cov-name")).append(pinnedHead);
    pinnedHead.getBoundingClientRect = () => rect(102, 205, 60, 25);
    expect(focus(pinnedHead)).toEqual({ left: 500, top: 300 });
  });

  it("the box's own focus changes nothing", () => {
    const { box, focus } = setup();
    expect(focus(box)).toEqual({ left: 500, top: 300 });
  });

  it("keyboard focus on a grid row under the top bar scrolls the page so the header clears the bar", () => {
    const { focused, scrollBy } = pageSetup("Coverage grid");
    focused("cell", true);
    expect(scrollBy).toHaveBeenCalledTimes(1);
    expect(scrollBy).toHaveBeenCalledWith(0, -331);
  });

  it("the drawer's programmatic focus return with :focus-visible false (a pointer close) never scrolls the page", () => {
    const { focused, scrollBy } = pageSetup("Coverage grid");
    focused("cell", false);
    expect(scrollBy).not.toHaveBeenCalled();
  });

  it("the drawer's programmatic focus return with :focus-visible true (a keyboard close) clears the bar", () => {
    const { focused, scrollBy } = pageSetup("Coverage grid");
    focused("cell", true);
    expect(scrollBy).toHaveBeenCalledWith(0, -331);
  });

  it("pointer focus, and the drawer's focus return after a pointer press, never scroll the page", () => {
    const { focused, scrollBy } = pageSetup("Coverage grid");
    focused("cell", false);
    expect(scrollBy).not.toHaveBeenCalled();
  });

  it("keyboard focus in the Trend table box never scrolls the page", () => {
    const { focused, scrollBy } = pageSetup("Trend table");
    focused("cell", true);
    expect(scrollBy).not.toHaveBeenCalled();
  });

  it("keyboard focus with the grid top already clear of the bar never scrolls the page", () => {
    const { box, focused, scrollBy } = pageSetup("Coverage grid");
    box.getBoundingClientRect = () => rect(100, 64, 802, 402);
    focused("cell", true);
    expect(scrollBy).not.toHaveBeenCalled();
  });
});
