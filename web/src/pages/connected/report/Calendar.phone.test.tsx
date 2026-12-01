import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { buildCalendar, Calendar } from "./Calendar";

function handoff(rows: string[][]): OutputEntry {
  return {
    selected: true,
    output: {
      module: "CP-2D",
      id: "CP-2D-1",
      label: "CP-2D",
      href: "",
      sha256: "2".repeat(64),
      events: [{ table: 20, lane: "Financing" }],
    },
    sections: [
      {
        heading: "Events: Financing",
        line: 19,
        level: 3,
        blocks: [
          {
            type: "table",
            line: 20,
            headers: EVENT_HEADERS,
            rows: rows.map((cells, index) => ({ line: 22 + index, cells })),
          },
        ],
      },
    ],
  };
}

const row = (date: string, precision: string, name: string, status = "Scheduled") => [
  date,
  precision,
  "2026-09-30",
  name,
  status,
  "file",
  "Wall",
];

/** A browser window of this width: the table disclosure switches at 641px; the axis stays horizontal. */
function mockViewport(width: number) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => {
      const limit = Number(/(\d+)px/.exec(query)?.[1]);
      return {
        matches: query.includes("max-width") ? width <= limit : width >= limit,
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      };
    }),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function draw(data: string[][], asOf?: string) {
  render(<Calendar calendar={buildCalendar([handoff(data)], "current")} asOf={asOf} />);
  return within(screen.getByRole("group", { name: /^Events on a time axis/ }));
}

const december = [
  row("2026-12", "month", "December window"),
  row("2027-01-10", "day", "January event"),
];
const leftPct = (element: Element) => Number.parseFloat((element as HTMLElement).style.left);

it("F5a: on a phone the as-of rule sits inside the period's horizontal span", () => {
  mockViewport(390);
  const axis = draw(december, "2026-12-15");
  const dec = axis.getByRole("button", { name: /^December window/ });
  const rule = document.querySelector("[data-as-of-rule='2026-12-15']") as HTMLElement;
  const start = leftPct(dec);
  const end = start + Number.parseFloat(dec.style.width);
  expect(leftPct(rule)).toBeGreaterThan(start);
  expect(leftPct(rule)).toBeLessThan(end);
});

it("F5a: a rule after the period's end sits past the span and before the next event", () => {
  mockViewport(390);
  const axis = draw(december, "2027-01-05");
  const dec = axis.getByRole("button", { name: /^December window/ });
  const jan = axis.getByRole("button", { name: /^January event/ });
  const rule = document.querySelector("[data-as-of-rule='2027-01-05']") as HTMLElement;
  expect(leftPct(rule)).toBeGreaterThanOrEqual(leftPct(dec) + Number.parseFloat(dec.style.width));
  expect(leftPct(rule)).toBeLessThan(leftPct(jan));
});

it("F5b: on a phone the as-of rule keeps its date label on the horizontal axis", () => {
  mockViewport(390);
  draw(december, "2026-12-15");
  expect(screen.getByText("As of 15 Dec 2026")).toBeInTheDocument(); // §1.1.
  expect(document.querySelector("[data-as-of-rule='2026-12-15']")).not.toBeNull();
});

it("F5c: on a phone the horizontal X-axis stays inside a focusable scroll region with 44px targets", () => {
  mockViewport(390);
  const axis = draw(december, "2026-12-15");
  const region = screen.getByTestId("event-axis");
  expect(region).toHaveClass("w-full", "min-w-0", "overflow-x-auto");
  expect(region).toHaveAttribute("tabindex", "0");
  expect(region).toHaveAttribute("aria-label", expect.stringMatching(/^Events on a time axis/));
  expect(region.firstElementChild).toHaveClass("min-w-[720px]");
  expect(axis.queryByRole("list", { name: "Events in date order" })).toBeNull();
  expect(axis.getByRole("group", { name: "Scheduled lane" })).toBeInTheDocument();
  const buttons = axis.getAllByRole("button");
  expect(buttons).toHaveLength(2);
  expect(buttons[0]).toHaveClass("h-11", "max-[480px]:min-w-11");
  expect(buttons[1]).toHaveClass("h-11", "max-[480px]:w-11");
});

it("F5d: on a phone the table is behind a closed disclosure; a desktop has it open", () => {
  mockViewport(390);
  draw(december);
  const summary = screen.getByText("Table of events");
  expect(summary.closest("details")).not.toHaveAttribute("open");
  expect(summary).toHaveClass("max-[480px]:min-h-11");
  cleanup();
  mockViewport(1440);
  draw(december);
  expect(screen.getByText("Table of events").closest("details")).toHaveAttribute("open");
  cleanup();
  mockViewport(641);
  draw(december);
  expect(screen.getByText("Table of events").closest("details")).toHaveAttribute("open");
  cleanup();
  mockViewport(640);
  draw(december);
  expect(screen.getByText("Table of events").closest("details")).not.toHaveAttribute("open");
});

it("F5d: choosing an event on a phone opens the table and focuses its row", () => {
  mockViewport(390);
  const axis = draw(december);
  fireEvent.click(axis.getByRole("button", { name: /^January event/ }));
  const details = screen.getByText("Table of events").closest("details");
  expect(details).toHaveAttribute("open");
  const target = within(screen.getByRole("table", { name: "Published events" }))
    .getByRole("rowheader", { name: "January event" })
    .closest("tr");
  expect(document.activeElement).toBe(target);
});

it("F5e: the axis stays horizontal across 720px and 721px inside its scroll region", () => {
  mockViewport(720);
  draw(december);
  expect(screen.queryByRole("list", { name: "Events in date order" })).toBeNull();
  const at720 = screen.getByTestId("event-axis");
  expect(at720).toHaveClass("overflow-x-auto", "min-w-0");
  expect(at720).toHaveAttribute("tabindex", "0");
  expect(at720.firstElementChild).toHaveClass("min-w-[720px]");
  cleanup();
  mockViewport(721);
  draw(december);
  expect(screen.queryByRole("list", { name: "Events in date order" })).toBeNull();
  expect(document.querySelector(".min-w-\\[720px\\]")).not.toBeNull();
});

it("F5e: a container narrower than 720px keeps the horizontal X-axis inside a focusable scroll region", () => {
  mockViewport(1440);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(700);
  draw(december);
  expect(screen.queryByRole("list", { name: "Events in date order" })).toBeNull();
  const narrow = screen.getByTestId("event-axis");
  expect(narrow).toHaveClass("overflow-x-auto", "min-w-0");
  expect(narrow).toHaveAttribute("tabindex", "0");
  expect(narrow).toHaveAttribute("aria-label", expect.stringMatching(/^Events on a time axis/));
  expect(narrow.firstElementChild).toHaveClass("min-w-[720px]");
  cleanup();
  width.mockReturnValue(720);
  draw(december);
  expect(screen.queryByRole("list", { name: "Events in date order" })).toBeNull();
  expect(document.querySelector(".min-w-\\[720px\\]")).not.toBeNull();
});
