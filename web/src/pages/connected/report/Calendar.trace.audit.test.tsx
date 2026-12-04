import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, Snapshot } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { buildCalendar, Calendar } from "./Calendar";
import { PublishedTraceProvider } from "./PublishedTrace";

afterEach(cleanup);

const NOTES = [
  "2027-04-15",
  "day",
  "2026-09-30",
  "Notes due",
  "Scheduled — Contract",
  "agreement.pdf",
  "Refinancing",
];

function entry(module: string, id: string): OutputEntry {
  const table = {
    type: "table" as const,
    line: 20,
    headers: EVENT_HEADERS,
    rows: [{ line: 22, cells: NOTES }],
  };
  return {
    selected: true,
    output: {
      module,
      id,
      label: module,
      href: "",
      sha256: id.repeat(64).slice(0, 64),
      events: [{ lane: "Dated events", table: 20 }],
    },
    sections: [{ heading: "Events", line: 19, level: 3, blocks: [table] }],
  };
}

const snapshot = {
  workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  chips: {},
} as unknown as Snapshot;

// E-RP-02: one Evidence control per folded event, still reaching every recording module's row.
it("draws one trace control for an event three modules record and lists all three rows in it", () => {
  const entries = [entry("CP-2D", "a"), entry("CP-3C", "b"), entry("CP-4", "c")];
  const calendar = buildCalendar(entries, "fold run");
  render(
    <PublishedTraceProvider
      snapshot={snapshot}
      folder="fold run"
      entries={entries}
      route="calendar"
    >
      <Calendar calendar={calendar} />
    </PublishedTraceProvider>,
  );
  const table = within(screen.getByRole("table", { name: "Published events" }));
  const cell = table.getByRole("rowheader", { name: "Notes due" }).closest("tr") as HTMLElement;
  const controls = within(cell).getAllByRole("button", { name: /^Show sources for / });
  expect(controls).toHaveLength(1);
  expect(within(cell).queryAllByRole("link", { name: /^Source for / })).toHaveLength(0);
  fireEvent.click(controls[0] as HTMLElement);
  const drawer = within(screen.getByRole("dialog"));
  for (const module of ["Liquidity", "Refinancing & LME", "Legal & covenants"]) {
    expect(drawer.getByText(`Recorded by ${module}`)).toBeInTheDocument();
  }
  expect(drawer.getAllByText("15 Apr 2027 · Scheduled — Contract · agreement.pdf")).toHaveLength(3);
  expect(within(cell).getByText("Recorded by 3 modules")).toHaveAttribute(
    "title",
    "Liquidity, Refinancing & LME, Legal & covenants",
  );
});
