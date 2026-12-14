import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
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

const row = (date: string, precision: string, name: string, status: string) => [
  date,
  precision,
  "2026-09-30",
  name,
  status,
  "file",
  "Wall",
];

const rows = [
  row("2027-06-30", "day", "Day event", "Scheduled"),
  row("2027-Q2", "quarter", "Quarter event", "Scheduled"),
  row("2026-11", "month", "Month event", "Scenario — Conditional"),
  row("2028", "year", "Year event", "Historical"),
  row("2026-12-01", "day", "Reminder", "User reminder"),
];

function draw(asOf?: string | null, data = rows) {
  render(<Calendar calendar={buildCalendar([handoff(data)], "current")} asOf={asOf} />);
  return within(screen.getByRole("group", { name: /^Events on a time axis/ }));
}

const widthOf = (button: HTMLElement) =>
  Number.parseFloat(button.querySelector<HTMLElement>("[data-span-bar]")?.style.width ?? "");

it("draws a period-only event as a span of its recorded width and a day event as a mark", () => {
  const axis = draw();
  // §1.1 changes the spoken labels, not the widths or raw placement dates.
  const day = axis.getByRole("button", { name: "Day event, 30 Jun 2027, day, Scheduled" });
  expect(day).toHaveAttribute("data-event-shape", "mark");
  expect(day.querySelector("[data-span-bar]")).toBeNull();
  const spans = [
    axis.getByRole("button", { name: "Quarter event, Q2-27, quarter, Scheduled" }),
    axis.getByRole("button", { name: "Month event, Nov-26, month, Scenario — Conditional" }),
    axis.getByRole("button", { name: "Year event, 2028, year, Historical" }),
  ];
  spans.forEach((span) => {
    expect(span).toHaveAttribute("data-event-shape", "span");
    expect(widthOf(span)).toBeGreaterThan(0);
  });
  const [quarter, month, year] = spans.map(widthOf);
  expect(year).toBeGreaterThan(quarter ?? 0);
  expect(quarter).toBeGreaterThan(month ?? 0);
});

it("positions events in proportion to their dates", () => {
  const axis = draw();
  const left = (name: RegExp) => Number.parseFloat(axis.getByRole("button", { name }).style.left);
  const first = left(/Month event/);
  const reminder = left(/Reminder/);
  const day = left(/Day event/);
  expect(first).toBe(0);
  expect(reminder).toBeGreaterThan(first);
  expect(day).toBeGreaterThan(reminder);
  const dayMs = 86_400_000;
  const range = Date.UTC(2028, 11, 31) + dayMs - Date.UTC(2026, 10, 1);
  expect(day).toBeCloseTo(((Date.UTC(2027, 5, 30) - Date.UTC(2026, 10, 1)) / range) * 100, 5);
});

it("draws the as-of rule only for a valid date", () => {
  draw("2027-01-15");
  expect(screen.getByText("As of 15 Jan 2027")).toBeInTheDocument(); // §1.1 as-of notation.
  expect(document.querySelector("[data-as-of-rule='2027-01-15']")).not.toBeNull();
});

it.each([undefined, null, "2027-02-30", "15/01/2027", "2027-1-5"])(
  "draws no as-of rule for %s",
  (asOf) => {
    draw(asOf);
    expect(screen.queryByText(/^As of /)).toBeNull();
    expect(document.querySelector("[data-as-of-rule]")).toBeNull();
  },
);

it("puts Scheduled first, followed by Historical, Scenario and User reminder", () => {
  draw();
  const lanes = screen
    .getAllByRole("group")
    .map((group) => group.getAttribute("aria-label") ?? "")
    .filter((name) => name.endsWith(" lane"));
  expect(lanes).toEqual([
    "Scheduled lane",
    "Historical lane",
    "Scenario lane",
    "User reminder lane",
  ]);
});

it("lists the table behind the axis in date order with a trace per row", () => {
  draw();
  const table = within(screen.getByRole("table", { name: "Published events" }));
  const names = table.getAllByRole("rowheader").map((cell) => cell.textContent);
  expect(names).toEqual(["Month event", "Reminder", "Quarter event", "Day event", "Year event"]);
  expect(table.getAllByRole("link", { name: /^Source for / })).toHaveLength(5);
  expect(table.getByRole("columnheader", { name: "Evidence trace" })).toBeInTheDocument();
});

it("stacks overlapping marks of one lane into separate sub-rows", () => {
  const axis = draw(null, [
    row("2027-06-30", "day", "First", "Scheduled"),
    row("2027-06-30", "day", "Second", "Scheduled"),
    row("2028-06-30", "day", "Far", "Scheduled"),
  ]);
  const top = (name: RegExp) => axis.getByRole("button", { name }).style.top;
  expect(top(/First/)).not.toBe(top(/Second/));
  expect(top(/Far/)).toBe(top(/First/));
});

it("focuses the matching table row when a mark is clicked", () => {
  const axis = draw();
  fireEvent.click(axis.getByRole("button", { name: /Day event/ }));
  const table = within(screen.getByRole("table", { name: "Published events" }));
  const target = table.getByRole("rowheader", { name: "Day event" }).closest("tr");
  expect(document.activeElement).toBe(target);
  // D646: the focused row is visible in the open panel controlled by the disclosure button.
  const trigger = screen.getByRole("button", { name: "Table of events" });
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  const panel = document.getElementById(trigger.getAttribute("aria-controls") ?? "");
  expect(panel).toContainElement(target);
  expect(target).toBeVisible();
});

it("hides a lane when its legend entry is turned off", () => {
  draw();
  fireEvent.click(screen.getByRole("button", { name: "Scenario, 1 event" }));
  expect(screen.queryByRole("group", { name: "Scenario lane" })).toBeNull();
  expect(screen.queryByRole("button", { name: /Month event, Nov-26/ })).toBeNull(); // §1.1.
  expect(screen.getByRole("button", { name: "Scenario, 1 event" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
});

it("scrolls the axis in its own region and carries no hex colour or inline script", () => {
  draw("2027-01-15");
  const region = screen.getByTestId("event-axis");
  expect(region).toHaveClass("w-full", "min-w-0", "overflow-x-auto");
  expect(region.firstElementChild).toHaveClass("min-w-[720px]");
  expect(region).toHaveAttribute("tabindex", "0");
  expect(region).toHaveAttribute("aria-label", expect.stringMatching(/^Events on a time axis/));
  const styled = Array.from(document.querySelectorAll<HTMLElement>("[style]"));
  expect(styled.length).toBeGreaterThan(0);
  styled.forEach((element) => {
    expect(element.getAttribute("style")).not.toMatch(/#[0-9a-f]{3,8}\b|rgb|hsl/i);
  });
  expect(document.querySelectorAll("style, script")).toHaveLength(0);
  expect(document.body.innerHTML).not.toMatch(/(?:fill|stroke|color)="#/i);
});

const ids = ["2026-01-15", "2026-06-30", "2026-10-01"];
const oneYear = [
  row(ids[0] ?? "", "day", "Notes issued", "Historical"),
  row(ids[1] ?? "", "day", "Covenant test", "Scheduled"),
  row(ids[2] ?? "", "day", "Review", "User reminder"),
];

it("labels both axis ends and ticks months when every event is in one year", () => {
  const axis = draw(undefined, oneYear);
  // §1.1 keeps the complete day, month and year in display notation.
  expect(document.querySelector("[data-axis-end='start']")).toHaveTextContent("15 Jan 2026");
  expect(document.querySelector("[data-axis-end='end']")).toHaveTextContent("1 Oct 2026");
  const ticks = Array.from(document.querySelectorAll("[data-axis-tick]")).map((tick) =>
    tick.getAttribute("data-axis-tick"),
  );
  expect(ticks.length).toBeGreaterThan(2);
  expect(ticks).toEqual(expect.arrayContaining(["2026-02", "2026-06"]));
  expect(ticks).not.toContain("2026-01");
  expect(axis.getByRole("button", { name: /Notes issued/ })).toBeInTheDocument();
  expect(screen.getByRole("group", { name: /15 Jan 2026 to 1 Oct 2026/ })).toBeInTheDocument();
});

it("ticks years once the range passes two years", () => {
  draw(undefined, rows);
  const ticks = Array.from(document.querySelectorAll("[data-axis-tick]")).map((tick) =>
    tick.getAttribute("data-axis-tick"),
  );
  expect(ticks).toEqual(["2027", "2028"]);
});

it("pads a single event for geometry only and prints no padded end", () => {
  const axis = draw(undefined, [row("2026-06-30", "day", "Lone event", "Scheduled")]);
  const lone = axis.getByRole("button", { name: /Lone event/ });
  expect(Number.parseFloat(lone.style.left)).toBeCloseTo(50, 5);
  expect(document.querySelector("[data-axis-end]")).toBeNull();
  expect(document.querySelector("[data-axis-tick]")).not.toBeNull();
});

it("draws each event's date and name beside its mark", () => {
  const axis = draw(undefined, oneYear);
  const button = axis.getByRole("button", { name: /Covenant test/ });
  expect(button).toHaveTextContent("30 Jun 2026"); // §1.1 Calendar day notation.
  expect(button).toHaveTextContent("Covenant test");
});

it("gives every mark and span a hit area of 32px, 44px on a phone, and one legend", () => {
  const axis = draw();
  const button = axis.getByRole("button", { name: /Day event/ });
  expect(button).toHaveClass("h-11", "w-8", "max-[480px]:w-11");
  expect(axis.getByRole("button", { name: /Quarter event/ })).toHaveClass("h-11", "min-w-8");
  expect(screen.getAllByRole("group", { name: "Show categories" })).toHaveLength(1);
  const toggle = screen.getByRole("button", { name: "Scenario, 1 event" });
  expect(toggle).toHaveClass("min-h-8", "max-[480px]:min-h-11");
});

it("moves a label to the left of a mark at the right end so it stays inside the plot", () => {
  const axis = draw(undefined, oneYear);
  const last = axis.getByRole("button", { name: /Review/ });
  expect(last.querySelector(".right-full")).not.toBeNull();
  const first = axis.getByRole("button", { name: /Notes issued/ });
  expect(first.querySelector(".left-full")).not.toBeNull();
});

it("draws the calendar the same way with and without an as-of date", () => {
  const { unmount } = render(<Calendar calendar={buildCalendar([handoff(oneYear)], "current")} />);
  expect(screen.getByRole("table", { name: "Published events" })).toBeInTheDocument();
  expect(document.querySelector("[data-as-of-rule]")).toBeNull();
  unmount();
  render(<Calendar calendar={buildCalendar([handoff(oneYear)], "current")} asOf="2026-08-01" />);
  expect(screen.getByRole("table", { name: "Published events" })).toBeInTheDocument();
  expect(document.querySelector("[data-as-of-rule='2026-08-01']")).not.toBeNull();
  expect(screen.getByText("As of 1 Aug 2026")).toBeInTheDocument(); // §1.1.
  expect(document.querySelector("[data-axis-end='start']")).toHaveTextContent("15 Jan 2026");
});

// Rewritten (E4): the old test expected the events' first and last dates under "Axis range" at the
// two ends of an axis drawn out to the as-of date, which mislabels the ends. Outside the events the
// ends are no longer printed; the events' own words go in a caption line and the rule keeps its label.
it("outside the events, the axis prints no range ends but a line of the events' own words", () => {
  draw("2027-03-01", oneYear);
  expect(document.body.textContent).not.toContain("Axis range");
  expect(document.querySelector("[data-axis-end]")).toBeNull();
  expect(screen.getByText("Events from 15 Jan 2026 to 1 Oct 2026")).toBeInTheDocument(); // §1.1.
  expect(screen.getByText("As of 1 Mar 2027")).toBeInTheDocument();
});

it("an as-of date before the events gets the same caption and no range ends", () => {
  draw("2025-11-01", oneYear);
  expect(document.body.textContent).not.toContain("Axis range");
  expect(document.querySelector("[data-axis-end]")).toBeNull();
  expect(screen.getByText("Events from 15 Jan 2026 to 1 Oct 2026")).toBeInTheDocument(); // §1.1.
});

it("an as-of date inside the events keeps the range ends and prints no caption", () => {
  draw("2026-08-01", oneYear);
  expect(screen.getByText("Axis range")).toBeInTheDocument();
  expect(document.querySelector("[data-axis-end='end']")).toHaveTextContent("1 Oct 2026"); // §1.1.
  expect(document.body.textContent).not.toContain("Events from");
});

// Rewritten: the six-column table needs about 690px plus the tile's padding, so it stacks up to 800px
// (it used to stack at 640px and pushed the page sideways between 641px and 770px).
it("keeps the table to six columns and stacks each row at 800px and below", () => {
  draw(undefined, oneYear);
  const table = screen.getByRole("table", { name: "Published events" });
  expect(
    within(table)
      .getAllByRole("columnheader")
      .map((cell) => cell.textContent),
  ).toEqual(["Event", "Date", "Status", "Credit relevance", "Module", "Evidence trace"]);
  expect(table.querySelector("tr[id]")).toHaveClass("max-[800px]:block");
  expect(table.closest("[tabindex]")).toBeNull();
  const bodyRows = within(table).getAllByRole("row").slice(1);
  expect(bodyRows).toHaveLength(3);
  bodyRows.forEach((bodyRow) => {
    expect(within(bodyRow).getAllByText("Published", { exact: false })).toHaveLength(1);
  });
});

it("lays the page out as a header, the axis tile above the table tile and gaps as tiles", () => {
  draw(undefined, oneYear);
  expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(1);
  expect(screen.queryByText("Back to Overview")).toBeNull();
  expect(screen.getByRole("link", { name: "Overview" })).toHaveAttribute("href", "#overview");
  const tiles = screen.getAllByRole("region");
  const names = tiles.map((tile) => tile.getAttribute("aria-label"));
  expect(names.indexOf("Dated events")).toBeLessThan(names.indexOf("Event list"));
  expect(screen.getByText(/^3 dated events/)).toBeInTheDocument();
});

it("is one Tab stop: the arrow keys, Home and End move between the events", () => {
  const axis = draw();
  const stops = axis.getAllByRole("button").filter((button) => button.dataset.eventStop === "");
  expect(stops.length).toBeGreaterThan(1);
  expect(stops.filter((button) => button.tabIndex === 0)).toEqual([stops[0]]);
  stops[0]?.focus();
  fireEvent.keyDown(stops[0] as HTMLElement, { key: "ArrowRight" });
  expect(document.activeElement).toBe(stops[1]);
  expect(stops.filter((button) => button.tabIndex === 0)).toEqual([stops[1]]);
  fireEvent.keyDown(stops[1] as HTMLElement, { key: "End" });
  expect(document.activeElement).toBe(stops.at(-1));
  fireEvent.keyDown(stops.at(-1) as HTMLElement, { key: "ArrowRight" });
  expect(document.activeElement).toBe(stops.at(-1));
  fireEvent.keyDown(stops.at(-1) as HTMLElement, { key: "Home" });
  expect(document.activeElement).toBe(stops[0]);
});

it("C-11: puts an ancient historical outlier (>25y gap) into an Earlier pre-break zone while keeping main cluster full-width and interactive", () => {
  const alsmLike = [
    row("1915", "year", "Business founded", "Historical"),
    row("2016-09-23", "day", "Refinancing closed", "Historical"),
    row("2026-09-30", "day", "Latest reporting", "Historical"),
    row("2027-11-15", "day", "2027 Notes maturity", "Scheduled"),
    row("2031-06-01", "day", "2031 Notes maturity", "Scheduled"),
    row("2033-06-01", "day", "2033 Notes maturity", "Scheduled"),
  ];
  const axis = draw("2026-09-30", alsmLike);
  const earlierCol = document.querySelector("[data-earlier-column]");
  expect(earlierCol).not.toBeNull();
  expect(earlierCol).toHaveTextContent("Earlier");
  expect(document.querySelector("[data-axis-break='earlier']")).not.toBeNull();

  // The ancient event is rendered in the Earlier column as an interactive traceable button.
  const founded = axis.getByRole("button", { name: /^Business founded,/ });
  expect(axis.getByRole("button", { name: /^2027 Notes maturity,/ }).tabIndex).toBe(0);
  expect(founded.tabIndex).toBe(-1);
  expect(founded).toHaveAttribute("data-earlier-event");
  expect(document.querySelector("[data-earlier-lane='Historical']")?.contains(founded)).toBe(true);
  expect(founded).toHaveTextContent("1915");
  expect(founded).toHaveTextContent("Business founded");

  // Main linear axis range starts at the main cluster (23 Sep 2016), not 1915.
  expect(document.querySelector("[data-axis-end='start']")).toHaveTextContent("23 Sep 2016");
  expect(document.querySelector("[data-axis-end='end']")).toHaveTextContent("1 Jun 2033");

  // Main-cluster events span the full plot width (0% to 100%) instead of crowding at 85%-100%.
  const refinancing = axis.getByRole("button", { name: /^Refinancing closed,/ });
  expect(Number.parseFloat(refinancing.style.left)).toBeCloseTo(0, 5);
  const ticks = Array.from(document.querySelectorAll("[data-axis-tick]")).map((tick) =>
    Number(tick.getAttribute("data-axis-tick")),
  );
  expect(Math.min(...ticks)).toBeGreaterThanOrEqual(2016);

  // Clicking the Earlier event opens and focuses its matching table row.
  fireEvent.click(founded);
  const table = within(screen.getByRole("table", { name: "Published events" }));
  const target = table.getByRole("rowheader", { name: "Business founded" }).closest("tr");
  expect(document.activeElement).toBe(target);

  // ArrowRight from the Earlier chip moves focus onto the main axis events.
  founded.focus();
  fireEvent.keyDown(founded, { key: "ArrowRight" });
  expect(document.activeElement).toBe(refinancing);

  // Legend toggle for Historical hides the Earlier chip too.
  fireEvent.click(screen.getByRole("button", { name: "Historical, 3 events" }));
  expect(axis.queryByRole("button", { name: /^Business founded,/ })).toBeNull();
});

it("bounds a dense Historical lane until all 53 events are requested", () => {
  const hist = Array.from({ length: 53 }, (_, i) =>
    row(`${String(2022 + (i % 3))}-01-01`, "day", `Historical ${String(i)}`, "Historical"),
  );
  const axis = draw("2025-01-01", [...hist, row("2026-01-01", "day", "Maturity", "Scheduled")]);
  const lane = axis.getByRole("group", { name: "Historical lane" });
  const btn = axis.getByRole("button", { name: /^Show all 53 historical events/ });
  const height = () => Number.parseFloat(lane.style.height);
  expect(btn).toHaveAttribute("aria-controls", lane.id);
  for (const open of [false, true, false]) {
    expect(btn).toHaveAttribute("aria-expanded", String(open));
    expect(open ? height() > 600 : height() <= 320).toBe(true);
    fireEvent.click(btn);
  }
});

it("stacks Earlier date above a full-width title inside w-36", () => {
  const axis = draw("2026-09-30", [
    row("1915-07-13", "day", "Business founded", "Historical"),
    row("2016-09-23", "day", "Refinancing closed", "Historical"),
  ]);
  const founded = axis.getByRole("button", { name: /^Business founded, 13 Jul 1915,/ });
  expect(founded).toHaveClass("flex-col");
  expect(within(founded).getByText("13 Jul 1915")).toBeVisible();
  expect(within(founded).getByText("Business founded")).toHaveClass("w-full", "truncate");
});

it("C-11: keeps single-cluster calendars spanning 15+ years (no >25y gap) 100% free of an Earlier break", () => {
  draw("2026-09-30", [
    row("2018-03-01", "day", "Original facility", "Historical"),
    row("2026-09-30", "day", "Latest reporting", "Historical"),
    row("2033-06-01", "day", "2033 Notes maturity", "Scheduled"),
  ]);
  expect(document.querySelector("[data-earlier-column]")).toBeNull();
  expect(document.querySelector("[data-axis-break='earlier']")).toBeNull();
  expect(document.querySelector("[data-axis-end='start']")).toHaveTextContent("1 Mar 2018");
});
