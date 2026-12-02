import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { EventAxis } from "./EventAxis";
import type { EventRecord } from "./EventLane";

afterEach(cleanup);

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
