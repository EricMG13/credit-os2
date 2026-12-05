import { afterEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { EVENT_HEADERS } from "../visuals/EventLane";
import type { OutputEntry, Snapshot } from "../publishedReport";
import { PublishedTraceProvider } from "./PublishedTrace";
import { buildCalendar, Calendar } from "./Calendar";

afterEach(cleanup);

const eventCells = (source: string) => [
  ...["2027-04-15", "day", "2026-09-30", "Notes due"],
  ...["Scheduled — Contract", source, "Refinancing"],
];
function entry(module: string, id: string, sources: string[]): OutputEntry {
  const tables = sources.map((source, i) => ({
    type: "table" as const,
    line: 20 + 20 * i,
    headers: EVENT_HEADERS,
    rows: [{ line: 22 + 20 * i, cells: eventCells(source) }],
  }));
  return {
    selected: true,
    output: {
      module,
      id,
      label: module,
      href: "",
      sha256: id.repeat(64).slice(0, 64),
      events: tables.map((t) => ({ lane: "Dated events", table: t.line })),
    },
    sections: [{ heading: "Events", line: 19, level: 3, blocks: tables }],
  };
}
const snapshot = {
  workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  chips: {},
} as unknown as Snapshot;

// E-RP-02: a module is counted once however many of its rows state the event; every row stays reachable.
it("counts recording modules, not rows, in the table cell and the drawer header alike", () => {
  const entries = [
    entry("CP-2D", "a", ["agreement.pdf", "indenture.pdf"]),
    entry("CP-4", "c", ["facility.docx"]),
  ];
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
  const tr = within(screen.getByRole("table", { name: "Published events" }))
    .getByRole("rowheader", { name: "Notes due" })
    .closest("tr") as HTMLElement;
  expect(within(tr).getByText("Recorded by 2 modules")).toBeInTheDocument();
  const controls = within(tr).getAllByRole("button", { name: /^Show sources for / });
  expect(controls).toHaveLength(1);
  fireEvent.click(controls[0] as HTMLElement);
  const dialog = screen.getByRole("dialog");
  expect((dialog.querySelector("header") as HTMLElement).textContent).toContain(
    "Recorded by 2 modules",
  );
  expect(within(dialog).getAllByRole("listitem")).toHaveLength(2);
  const hrefs = within(dialog)
    .getAllByRole("link")
    .map((link) => link.getAttribute("href"));
  expect(new Set(hrefs).size).toBe(3);
  for (const source of ["agreement.pdf", "indenture.pdf", "facility.docx"]) {
    expect(within(dialog).getAllByText(source)).toHaveLength(1);
  }
});
