import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { buildCalendar, Calendar } from "./Calendar";

afterEach(cleanup);

let sequence = 0;
function entry(module: string, cells: string[]): OutputEntry {
  sequence += 1;
  const table = {
    type: "table" as const,
    line: 20,
    headers: EVENT_HEADERS,
    rows: [{ line: 22, cells }],
  };
  const output = { module, id: `${module}-${String(sequence)}`, label: module, href: "" };
  return {
    selected: true,
    output: {
      ...output,
      sha256: module.slice(-1).repeat(64),
      events: [{ lane: "Dated events", table: 20 }],
    },
    sections: [{ heading: "Events", line: 19, level: 3, blocks: [table] }],
  };
}

const NOTES = [
  "2027-04-15",
  "day",
  "2026-09-30",
  "Notes due",
  "Scheduled — Contract",
  "agreement.pdf",
  "Refinancing",
];

// E-RP-02 (RP-027)
it("draws an event several modules record once, names the recorders and keeps every trace", () => {
  sequence = 0;
  const calendar = buildCalendar(
    [entry("CP-2D", NOTES), entry("CP-3C", NOTES), entry("CP-4", NOTES)],
    "fold run",
  );
  render(<Calendar calendar={calendar} />);
  const table = within(screen.getByRole("table", { name: "Published events" }));
  expect(table.getAllByRole("rowheader", { name: "Notes due" })).toHaveLength(1);
  expect(table.getByText("Recorded by 3 modules")).toBeInTheDocument();
  expect(screen.getByText(/^1 dated event\b/)).toBeInTheDocument();
  expect(table.getAllByRole("link", { name: /^Source for Notes due · / })).toHaveLength(3);
});

it("names the one recording module and never folds events that differ in date or precision", () => {
  sequence = 0;
  const month = [...NOTES];
  month[0] = "2027-04";
  month[1] = "month";
  const later = [...NOTES];
  later[0] = "2027-05-15";
  const calendar = buildCalendar(
    [entry("CP-2D", NOTES), entry("CP-3C", month), entry("CP-4", later)],
    "fold run 2",
  );
  render(<Calendar calendar={calendar} />);
  const table = within(screen.getByRole("table", { name: "Published events" }));
  expect(table.getAllByRole("rowheader", { name: "Notes due" })).toHaveLength(3);
  expect(screen.getByText(/^3 dated events\b/)).toBeInTheDocument();
  expect(table.queryByText(/Recorded by \d+ modules/)).toBeNull();
});

// E-RP-03 (RP-028)
const SIGNATURE = [
  "2027-03-15",
  "day",
  "2026-09-30",
  "10-K filing signature",
  "Historical",
  "f.pdf",
  "Administrative filing",
];

it("keeps the routine-signature filter checked on return to the same run, and clears it on another", () => {
  sequence = 0;
  const first = buildCalendar([entry("CP-1", SIGNATURE), entry("CP-2D", NOTES)], "run one");
  const view = render(<Calendar calendar={first} />);
  fireEvent.click(screen.getByRole("checkbox", { name: "Hide routine filing signatures" }));
  expect(screen.queryByRole("rowheader", { name: "10-K filing signature" })).toBeNull();
  view.unmount();
  render(<Calendar calendar={first} />);
  expect(screen.getByRole("checkbox", { name: "Hide routine filing signatures" })).toBeChecked();
  expect(screen.queryByRole("rowheader", { name: "10-K filing signature" })).toBeNull();
  cleanup();
  const other = buildCalendar([entry("CP-1", SIGNATURE), entry("CP-2D", NOTES)], "run two");
  render(<Calendar calendar={other} />);
  expect(
    screen.getByRole("checkbox", { name: "Hide routine filing signatures" }),
  ).not.toBeChecked();
  expect(screen.getByRole("rowheader", { name: "10-K filing signature" })).toBeInTheDocument();
});

// Ride-along (S7.1 review): a folded row draws each distinct written Published date.
it("draws each distinct published date of a folded event once and never a made-up word", () => {
  sequence = 0;
  const later = [...NOTES];
  later[2] = "2026-10-31";
  const calendar = buildCalendar(
    [entry("CP-2D", NOTES), entry("CP-3C", later), entry("CP-4", NOTES)],
    "published run",
  );
  render(<Calendar calendar={calendar} />);
  const table = within(screen.getByRole("table", { name: "Published events" }));
  expect(table.getAllByText("30 Sep 2026")).toHaveLength(1);
  expect(table.getAllByText("31 Oct 2026")).toHaveLength(1);
  expect(table.queryByText(/various/i)).toBeNull();
});
