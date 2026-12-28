import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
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

beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function draw(data: string[][]) {
  render(<Calendar calendar={buildCalendar([handoff(data)], "current")} />);
}

const ends = () => ({
  start: document.querySelector("[data-axis-end='start']")?.textContent,
  end: document.querySelector("[data-axis-end='end']")?.textContent,
});
const reading = () => screen.getByText(/^\d+ dated event/).textContent;
const groupName = () =>
  screen.getByRole("group", { name: /^Events on a time axis/ }).getAttribute("aria-label");

// C8
it("C8: a year-only first event prints its own text, not a computed 2025-01-01", () => {
  mockViewport(1440);
  draw([row("2025", "year", "Plan year"), row("2026-Q3", "quarter", "Window")]);
  // §1.1 compacts calendar quarters without inventing a date to represent a period.
  expect(ends()).toEqual({ start: "2025", end: "Q3-26" });
  expect(reading()).toBe("2 dated events, 2025 to Q3-26");
  expect(groupName()).toBe("Events on a time axis: 2 events, 2025 to Q3-26");
  expect(document.body.textContent).not.toContain("2025-01-01");
  expect(document.body.textContent).not.toContain("1 Jan 2025");
  expect(document.body.textContent).not.toContain("2026-09-30 to");
  expect(document.body.textContent).not.toContain("30 Sep 2026 to");
});

it("C8: a single event prints no axis range and none of its padding", () => {
  mockViewport(1440);
  draw([row("2026-06-30", "day", "Lone event")]);
  expect(document.querySelector("[data-axis-end]")).toBeNull();
  expect(reading()).toBe("1 dated event");
  expect(groupName()).toBe("Events on a time axis: 1 event");
  expect(document.body.textContent).not.toContain("2026-05-31");
  expect(document.body.textContent).not.toContain("2026-07-30");
});

it("C8: a year-only last event is printed as 2026, never 2026-12-31", () => {
  mockViewport(1440);
  draw([row("2025-03-01", "day", "Notes issued"), row("2026", "year", "Plan year")]);
  expect(ends()).toEqual({ start: "1 Mar 2025", end: "2026" }); // §1.1 day notation.
  expect(reading()).toBe("2 dated events, 1 Mar 2025 to 2026");
});

it("C8: the quarter that reaches furthest ends the range, though a day event starts later", () => {
  mockViewport(1440);
  draw([
    row("2026-02-10", "day", "Start"),
    row("2026-Q3", "quarter", "Window"),
    row("2026-08-01", "day", "Inside the window"),
  ]);
  expect(ends()).toEqual({ start: "10 Feb 2026", end: "Q3-26" }); // §1.1.
});

it("C8: the phone axis prints the same recorded words", () => {
  mockViewport(390);
  draw([row("2025", "year", "Plan year"), row("2026-Q3", "quarter", "Window")]);
  expect(ends()).toEqual({ start: "2025", end: "Q3-26" }); // §1.1.
});

// C12
const LONG = [
  "Springing leverage covenant test date",
  "Revolving credit facility commitment termination",
  "Senior notes maturity and mandatory redemption",
];
const dense = [
  row("2026-01-05", "day", LONG[0] ?? ""),
  row("2026-01-07", "day", LONG[1] ?? ""),
  row("2026-01-09", "day", LONG[2] ?? ""),
  row("2026-01-11", "day", "Rating action"),
  row("2026-01-13", "day", "AGM"),
  row("2026-12-31", "day", "Year end"),
];

it("C12: the labels whose text overflows are cut, and the open table carries each full name", () => {
  mockViewport(1440);
  const isLabel = (el: HTMLElement) => el.matches("[data-event-label] .truncate");
  // jsdom lays nothing out: the three long names overflow their label box, the short ones fit it.
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    return isLabel(this) ? 200 : 1200;
  });
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    if (!isLabel(this)) return 0;
    return LONG.includes(this.textContent) ? 400 : 60;
  });
  draw(dense);
  const table = screen.getByRole("table", { name: "Published events" });
  // D646: the desktop table is visible in the expanded disclosure's panel.
  const trigger = screen.getByRole("button", { name: "Table of events" });
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  const panel = document.getElementById(trigger.getAttribute("aria-controls") ?? "");
  expect(panel).toContainElement(table);
  expect(table).toBeVisible();
  const labels = Array.from(
    screen
      .getByRole("group", { name: /^Events on a time axis/ })
      .querySelectorAll<HTMLElement>("[data-event-label] .truncate"),
  );
  expect(labels).toHaveLength(dense.length);
  const cut = labels.filter((label) => label.scrollWidth > label.clientWidth);
  expect(cut.map((label) => label.textContent)).toEqual(LONG);
  for (const name of LONG) {
    expect(within(table).getByRole("rowheader", { name })).toHaveTextContent(name);
  }
  const whole = labels.filter((label) => label.scrollWidth <= label.clientWidth);
  expect(whole.map((label) => label.textContent)).toEqual(["Rating action", "AGM", "Year end"]);
  for (const label of whole) {
    const name = label.textContent;
    expect(within(table).getByRole("rowheader", { name })).toHaveTextContent(name);
  }
});

it("C12: on the phone the horizontal axis stays scrollable and the table holds every full name", () => {
  mockViewport(390);
  draw(dense);
  // D646: the phone table stays mounted with its full names inside the closed panel.
  const trigger = screen.getByRole("button", { name: "Table of events" });
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  const panel = document.getElementById(trigger.getAttribute("aria-controls") ?? "");
  const table = screen.getByRole("table", { name: "Published events", hidden: true });
  expect(panel).toContainElement(table);
  expect(table).not.toBeVisible();
  expect(screen.getByTestId("event-axis")).toHaveClass("overflow-x-auto");
  for (const name of [...LONG, "Rating action", "AGM", "Year end"]) {
    expect(within(table).getByRole("rowheader", { name, hidden: true })).toHaveTextContent(name);
  }
});
