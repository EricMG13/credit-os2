import { act, fireEvent, render, screen, within } from "@testing-library/react";
import type * as MotionModule from "motion/react";
import type { MotionProps } from "motion/react";
import { createElement } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { CommandPalette, type PaletteDestination } from "./CommandPalette";

const observeHighlight = vi.hoisted(() => vi.fn<(props: MotionProps) => void>());

// Observe the props that Motion receives while still rendering its real element.
vi.mock("motion/react", async (importOriginal) => {
  const actual = await importOriginal<typeof MotionModule>();
  function Highlight(props: MotionProps) {
    observeHighlight(props);
    return createElement(actual.motion.span, props);
  }
  const motion = new Proxy(actual.motion, {
    get: (target, tag) => (tag === "span" ? Highlight : target[tag as keyof typeof target]),
  });
  return { ...actual, motion };
});

const items: PaletteDestination[] = [
  { id: "library", label: "Library", href: "/", group: "Destinations" },
  { id: "coverage", label: "Coverage", href: "/coverage", group: "Destinations" },
  { id: "signal", label: "Signal", href: "/signal", group: "Destinations" },
];
const envelope = { duration: 0.2, ease: [0.2, 0, 0, 1] };
const palette = (open: boolean) => <CommandPalette open={open} items={items} onClose={vi.fn()} />;

type Observation = {
  label: string;
  key: string;
  count: number;
  onActive: boolean;
  hidden: string | null | undefined;
  dependency: unknown;
  initial: MotionProps["initial"];
  transition: MotionProps["transition"];
  layoutId: MotionProps["layoutId"];
};

beforeEach(() => {
  observeHighlight.mockClear();
});

it("keeps one highlight with the active option through arrows, hover, focus and reopen", () => {
  const view = render(palette(true));
  const box = screen.getByRole("combobox");
  const list = screen.getByRole("listbox", { name: "Destinations" });
  const option = (name: string) => within(list).getByRole("option", { name: new RegExp(name) });
  const observations: Observation[] = [];

  function read(label: string, key: string) {
    const active = option(label);
    const markers = list.querySelectorAll("[data-motion]");
    expect(box).toHaveAttribute("aria-activedescendant", active.id);
    expect(within(list).getAllByRole("option", { selected: true })).toEqual([active]);
    expect(list.querySelector(".is-active")).toBe(active);
    expect(active.parentElement).toHaveAttribute("role", "presentation");
    const props = observeHighlight.mock.lastCall?.[0];
    observations.push({
      label,
      key,
      count: markers.length,
      onActive: markers[0]?.parentElement === active,
      hidden: markers[0]?.getAttribute("aria-hidden"),
      dependency: props?.layoutDependency,
      initial: props?.initial,
      transition: props?.transition,
      layoutId: props?.layoutId,
    });
  }

  read("Library", "library");
  fireEvent.keyDown(box, { key: "ArrowDown" });
  read("Coverage", "coverage");
  fireEvent.keyDown(box, { key: "ArrowUp" });
  read("Library", "library");
  fireEvent.keyDown(box, { key: "ArrowUp" });
  read("Signal", "signal");
  fireEvent.mouseEnter(option("Coverage"));
  read("Coverage", "coverage");
  act(() => {
    option("Signal").focus();
  });
  read("Signal", "signal");

  view.rerender(palette(false));
  expect(view.container.querySelectorAll("[style], [data-motion]")).toHaveLength(0);
  expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  view.rerender(palette(true));
  expect(
    within(screen.getByRole("listbox")).getByRole("option", { selected: true }),
  ).toHaveTextContent("Library");

  expect(
    observations.map(({ label, count }) => [label, count]),
    "one S13 marker per active option",
  ).toEqual([
    ["Library", 1],
    ["Coverage", 1],
    ["Library", 1],
    ["Signal", 1],
    ["Coverage", 1],
    ["Signal", 1],
  ]);
  const layoutId = observations[0]?.layoutId;
  expect(layoutId).toEqual(expect.any(String));
  expect(layoutId).not.toBe("");
  for (const { label, key, ...marker } of observations) {
    expect(marker, label).toEqual({
      count: 1,
      onActive: true,
      hidden: "true",
      dependency: key,
      initial: false,
      transition: envelope,
      layoutId,
    });
  }
  expect(screen.getByRole("listbox").querySelectorAll("[data-motion]")).toHaveLength(1);
});

it("scopes the shared highlight layout id to each mounted palette", () => {
  render(
    <>
      {palette(true)}
      {palette(true)}
    </>,
  );
  const lists = screen.getAllByRole("listbox");
  expect(lists.map((list) => list.querySelectorAll("[data-motion]").length)).toEqual([1, 1]);
  const ids = observeHighlight.mock.calls.map(([props]) => props.layoutId);
  expect(ids.every((id) => typeof id === "string" && id.length > 0)).toBe(true);
  expect(new Set(ids).size).toBe(2);
});
