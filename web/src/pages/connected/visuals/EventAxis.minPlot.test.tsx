import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { EventAxis } from "./EventAxis";
import type { EventRecord } from "./EventLane";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const day = Date.parse("2026-03-01T00:00:00Z");
const events: EventRecord[] = [0, 1].map((n) => ({
  index: n,
  date: n ? "2026-06-01" : "2026-03-01",
  precision: "day",
  status: "Scheduled",
  category: "Scheduled",
  event: `Event ${String(n)}`,
  source: "",
  from: day + n * 92 * 86_400_000,
  to: day + n * 92 * 86_400_000,
})) as unknown as EventRecord[];

const props = {
  events,
  asOf: null,
  rowId: (i: number) => `r${String(i)}`,
  onSelect: () => undefined,
};

it("keeps the 720px floor by default", () => {
  render(<EventAxis {...props} />);
  const plot = screen.getByTestId("event-axis").firstElementChild;
  expect(plot).toHaveClass("min-w-[720px]");
});

it("minPlotPx={0} drops the floor so the plot follows its container", () => {
  render(<EventAxis {...props} minPlotPx={0} />);
  const plot = screen.getByTestId("event-axis").firstElementChild;
  expect(plot).not.toHaveClass("min-w-[720px]");
  expect(plot).toHaveStyle({ minWidth: "0px" });
});

const PLOT = 236;
const needed = (date: string, name: string) =>
  Math.ceil(date.length * 7.4 + 6 + name.length * 7.2) + 2;

it("OI-3: a period label that fits neither inside nor beside its bar is drawn whole on the row below", () => {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(PLOT);
  const period = {
    ...events[0],
    index: 1,
    date: "2026-Q4",
    precision: "quarter",
    event: "Synthetic maturity",
    from: Date.parse("2026-10-01T00:00:00Z"),
    to: Date.parse("2026-12-31T00:00:00Z"),
  } as unknown as EventRecord;
  const early = {
    ...events[0],
    index: 0,
    date: "2026-07-10",
    precision: "day",
    event: "A",
    from: Date.parse("2026-07-10T00:00:00Z"),
    to: Date.parse("2026-07-10T00:00:00Z"),
  } as unknown as EventRecord;
  render(<EventAxis {...props} events={[early, period]} minPlotPx={0} />);
  const button = screen.getByRole("button", { name: /^Synthetic maturity,/ });
  const label = button.querySelector<HTMLElement>("[data-event-label]");
  expect(label).toHaveAttribute("data-label-side", "below");
  expect(label).toHaveTextContent("Synthetic maturity");
  expect(label?.textContent).not.toContain("\u2026");
  expect(Number.parseFloat(label?.style.maxWidth ?? "0")).toBeGreaterThanOrEqual(
    needed("Q4-26", "Synthetic maturity"),
  );
  // Right-aligned to the bar's end and clamped inside the plot.
  const start = (Number.parseFloat(button.style.left) / 100) * PLOT;
  const left = start + Number.parseFloat(label?.style.marginLeft ?? "0");
  expect(left).toBeGreaterThanOrEqual(0);
  expect(left + needed("Q4-26", "Synthetic maturity") - 2).toBeLessThanOrEqual(PLOT + 1);
  // The early mark's label takes the bar's first row; the bar sits on row 1 with its label on
  // row 2, a row nothing else uses, so the lane is three rows tall.
  expect(screen.getByRole("button", { name: /^A,/ }).style.top).toBe("4px");
  expect(button.style.top).toBe("52px");
  const lane = screen.getByRole("group", { name: "Scheduled lane" });
  expect(lane.style.height).toBe("152px");
});

const NAME = "Refinancing of the term loan";
const at = (date: string) => Date.parse(`${date}T00:00:00Z`);
const record = (index: number, over: Record<string, unknown>) =>
  ({ ...events[0], index, ...over }) as unknown as EventRecord;
const mark = (index: number, date: string, event: string) =>
  record(index, { date, precision: "day", event, from: at(date), to: at(date) });
const quarter = (index: number) =>
  record(index, {
    date: "2026-Q4",
    precision: "quarter",
    event: NAME,
    from: at("2026-10-01"),
    to: at("2026-12-31"),
  });

/** Where each drawn label sits as [row, left, right] in the default-floor plot (560px in jsdom). */
function drawn() {
  return screen.getAllByRole("button").map((button) => {
    const label = button.querySelector<HTMLElement>("[data-event-label]");
    const side = label?.dataset.labelSide;
    const wide = Math.ceil(
      (label?.querySelector(".font-mono")?.textContent.length ?? 0) * 7.4 +
        6 +
        (label?.querySelector(".truncate")?.textContent.length ?? 0) * 7.2,
    );
    const start = (Number.parseFloat(button.style.left) / 100) * FALLBACK;
    const row =
      Math.round((Number.parseFloat(button.style.top) - 4) / 48) + (side === "below" ? 1 : 0);
    const left =
      side === "left"
        ? start - 22 - 6 - wide
        : side === "below"
          ? start + Number.parseFloat(label?.style.marginLeft ?? "0")
          : start + (side === "right" ? 22 + 6 : 0);
    return { side, row, left, right: left + wide, button };
  });
}
const FALLBACK = 560;

it("OI-3: at the default floor a period whose label fits 60-99% inside its bar is drawn whole below, overlapping nothing", () => {
  // Bar 200px of 560: its label (about 260px) neither fits inside (190px) nor beside it.
  render(
    <EventAxis
      {...props}
      events={[mark(0, "2026-07-24", "A"), quarter(1), mark(2, "2027-04-08", "B")]}
    />,
  );
  const plot = screen.getByTestId("event-axis").firstElementChild;
  expect(plot).toHaveClass("min-w-[720px]");
  const items = drawn();
  const bar = items.find(({ button }) => button.getAttribute("aria-label")?.startsWith(NAME));
  expect(bar?.side).toBe("below");
  const label = bar?.button.querySelector("[data-event-label]");
  expect(label).toHaveTextContent(NAME);
  items.forEach((a, i) => {
    items.slice(i + 1).forEach((b) => {
      if (a.row === b.row) expect(a.left >= b.right || b.left >= a.right).toBe(true);
    });
  });
});

it("OI-3: a period whose label fits fully inside its bar is unchanged: inside, on its row", () => {
  render(<EventAxis {...props} events={[quarter(0), mark(1, "2027-03-22", "B")]} />);
  const bar = drawn().find(({ button }) => button.getAttribute("aria-label")?.startsWith(NAME));
  expect(bar?.side).toBe("inside");
  expect(bar?.button.style.top).toBe("4px");
  expect(screen.getByRole("group", { name: "Scheduled lane" }).style.height).toBe("56px");
});
