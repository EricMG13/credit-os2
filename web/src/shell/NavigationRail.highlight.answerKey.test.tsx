import { act, fireEvent, render, screen, within } from "@testing-library/react";
import type * as MotionModule from "motion/react";
import type { MotionProps } from "motion/react";
import { createElement } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { NavigationRail, railLinks } from "./NavigationRail";

const inspectRailSpan = vi.hoisted(() => vi.fn<(props: MotionProps) => void>());

vi.mock("motion/react", async (importOriginal) => {
  const actual = await importOriginal<typeof MotionModule>();
  function RailSpan(props: MotionProps) {
    inspectRailSpan(props);
    return createElement(actual.motion.span, props);
  }
  const motion = new Proxy(actual.motion, {
    get: (target, tag) => (tag === "span" ? RailSpan : target[tag as keyof typeof target]),
  });
  return { ...actual, motion };
});

const links = railLinks([
  { area: "coverage", href: "/coverage" },
  { area: "library", href: "/" },
  { area: "help", href: "/help" },
  { area: "admin", href: "/admin" },
]);

function show(pinned: boolean) {
  render(
    <>
      <NavigationRail
        links={links}
        current="library"
        pinned={pinned}
        togglePinned={vi.fn()}
        compact={false}
        toggleDensity={vi.fn()}
        theme="light"
        setTheme={vi.fn()}
        account={null}
        symbol="./symbol.svg"
      />
      <button type="button">Outside the rail</button>
    </>,
  );
  return screen.getByRole("navigation", { name: "Areas" });
}

function recordHighlight(nav: HTMLElement, item: HTMLElement) {
  const markers = nav.querySelectorAll("[data-motion]");
  const props = inspectRailSpan.mock.lastCall?.[0];
  const dependency: unknown = props?.layoutDependency;
  return {
    count: markers.length,
    ownedByItem: markers[0]?.parentElement === item,
    hidden: markers[0]?.getAttribute("aria-hidden"),
    dependency,
    id: props?.layoutId,
    initial: props?.initial,
    transition: props?.transition,
  };
}

function expectHighlights(readings: ReturnType<typeof recordHighlight>[]) {
  expect(
    readings.map(({ count }) => count),
    "one S13 highlight per hovered or focused item",
  ).toEqual(readings.map(() => 1));
  const id = readings[0]?.id;
  expect(id).toEqual(expect.any(String));
  expect(id).not.toBe("");
  for (const { dependency, ...marker } of readings) {
    expect(dependency).toBeDefined();
    expect(marker).toEqual({
      count: 1,
      ownedByItem: true,
      hidden: "true",
      id,
      initial: false,
      transition: { duration: 0.2, ease: [0.2, 0, 0, 1] },
    });
  }
  expect(new Set(readings.map(({ dependency }) => dependency)).size).toBe(readings.length);
}

beforeEach(() => {
  inspectRailSpan.mockClear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

it("keeps an idle rail free of styles and moves one highlight between hovered items", () => {
  const nav = show(false);
  const rail = within(nav);
  const outside = screen.getByRole("button", { name: "Outside the rail" });
  const items = [
    rail.getByRole("link", { name: "Coverage" }),
    rail.getByRole("link", { name: "Help" }),
    rail.getByRole("button", { name: "Account menu" }),
    rail.getByRole("link", { name: "Admin" }),
    rail.getByRole("button", { name: "Pin navigation" }),
  ];
  expect(nav.querySelectorAll("[style], [data-motion]")).toHaveLength(0);
  expect(nav.querySelector(".cs-rail-content")?.firstElementChild).toBe(
    rail.getByRole("link", { name: "Credit OS home" }),
  );
  expect(nav).toHaveAttribute("data-expanded", "false");
  expect(nav).toHaveAttribute("data-pinned", "false");

  let from = outside;
  const readings = items.map((item) => {
    fireEvent.pointerOut(from, { pointerType: "mouse", relatedTarget: item });
    fireEvent.pointerOver(item, { pointerType: "mouse", relatedTarget: from });
    fireEvent.mouseOut(from, { relatedTarget: item });
    fireEvent.mouseOver(item, { relatedTarget: from });
    fireEvent.pointerMove(item, { pointerType: "mouse" });
    from = item;
    expect(nav).toHaveAttribute("data-expanded", "true");
    return recordHighlight(nav, item);
  });
  expect(rail.getByRole("link", { name: "Library" })).toHaveAttribute("aria-current", "page");
  expect(rail.getByRole("button", { name: "Pin navigation" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  fireEvent.pointerOut(from, { pointerType: "mouse", relatedTarget: outside });
  fireEvent.mouseOut(from, { relatedTarget: outside });
  expect(nav).toHaveAttribute("data-expanded", "false");
  expect(nav.querySelectorAll("[data-motion]")).toHaveLength(0);
  expectHighlights(readings);
});

it("tracks keyboard focus until it leaves, while the rail stays pinned", () => {
  const nav = show(true);
  const library = within(nav).getByRole("link", { name: "Library" });
  const pin = within(nav).getByRole("button", { name: "Pin navigation" });
  const outside = screen.getByRole("button", { name: "Outside the rail" });
  const readings = [library, pin].map((item) => {
    // Supply the UA's keyboard-focus pseudo-class only for the actual focused item.
    // The browser key traverses the rail with native Tab.
    const matches = item.matches.bind(item);
    vi.spyOn(item, "matches").mockImplementation((selector) =>
      selector === ":focus-visible" ? document.activeElement === item : matches(selector),
    );
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Tab" });
    act(() => {
      item.focus();
    });
    expect(item).toHaveFocus();
    return recordHighlight(nav, item);
  });
  act(() => {
    outside.focus();
  });
  expect(nav.querySelectorAll("[data-motion]")).toHaveLength(0);
  expect(nav).toHaveAttribute("data-expanded", "true");
  expect(nav).toHaveAttribute("data-pinned", "true");
  expect(library).toHaveAttribute("aria-current", "page");
  expect(pin).toHaveAttribute("aria-pressed", "true");
  expectHighlights(readings);
});
