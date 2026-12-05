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

function entry(module: string, id: string, cells: string[] = NOTES): OutputEntry {
  const table = {
    type: "table" as const,
    line: 20,
    headers: EVENT_HEADERS,
    rows: [{ line: 22, cells }],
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

function written(status: string, source: string) {
  return ["2027-04-15", "day", "2026-09-30", "Notes due", status, source, "Refinancing"];
}

function open(entries: OutputEntry[]) {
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
  const tr = table.getByRole("rowheader", { name: "Notes due" }).closest("tr") as HTMLElement;
  // Exactly one control, and no per-row source link, for the folded event.
  const controls = within(tr).getAllByRole("button", { name: /^Show sources for / });
  expect(controls).toHaveLength(1);
  expect(within(tr).queryAllByRole("link", { name: /^Source for / })).toHaveLength(0);
  fireEvent.click(controls[0] as HTMLElement);
  return { calendar, tr, dialog: screen.getByRole("dialog") };
}

// E-RP-02: one Evidence control per folded event, still reaching every recording module's row.
it("draws one trace control for an event three modules record and lists all three rows in it", () => {
  const entries = [entry("CP-2D", "a"), entry("CP-3C", "b"), entry("CP-4", "c")];
  const { tr, dialog } = open(entries);
  const drawer = within(dialog);
  for (const module of ["Liquidity", "Refinancing & LME", "Legal & covenants"]) {
    expect(drawer.getByText(`Recorded by ${module}`)).toBeInTheDocument();
  }
  // Every module wrote the same date, status and source: drawn once, not per module.
  expect(drawer.getAllByText("15 Apr 2027")).toHaveLength(1);
  expect(drawer.getAllByText("agreement.pdf")).toHaveLength(1);
  expect(within(tr).getByText("Recorded by 3 modules")).toHaveAttribute(
    "title",
    "Liquidity, Refinancing & LME, Legal & covenants",
  );
});

// E-RP-02 (S7.5 fix 2): a folded event's drawer names no single module or row, and each
// recording module's line opens that module's own Evidence row.
it("heads a folded drawer with the module count and links each module to its own row", () => {
  const entries = [
    entry("CP-2D", "a", written("Scheduled — per agreement.pdf s.4", "agreement.pdf p. 3")),
    entry("CP-3C", "b", written("Scheduled — per indenture.pdf s.9", "indenture.pdf p. 12")),
    entry("CP-4", "c", written("Scheduled — per facility.docx", "facility.docx s.7")),
  ];
  const { calendar, dialog } = open(entries);
  const drawer = within(dialog);
  const header = dialog.querySelector("header") as HTMLElement;
  expect(header.textContent).toContain("Recorded by 3 modules");
  expect(header.textContent).not.toMatch(/Liquidity|Refinancing|Legal|row/i);
  expect(drawer.queryByRole("link", { name: /Open in Evidence/ })).toBeNull();
  const targets = new Set<string>();
  for (const module of ["Liquidity", "Refinancing & LME", "Legal & covenants"]) {
    const link = drawer.getByRole("link", { name: `Recorded by ${module}` });
    const own = calendar.rows.find((row) => row.owner === module);
    expect(link).toHaveAttribute("href", own?.href);
    targets.add(link.getAttribute("href") ?? "");
  }
  expect(targets.size).toBe(3);
  expect(drawer.getAllByText("15 Apr 2027")).toHaveLength(1);
  for (const value of ["Scheduled — per agreement.pdf s.4", "indenture.pdf p. 12"]) {
    expect(drawer.getAllByText(value)).toHaveLength(1);
  }
});

it("shows values every module shares once and per module only what differs", () => {
  const entries = [
    entry("CP-2D", "a", written("Scheduled — Contract", "agreement.pdf")),
    entry("CP-3C", "b", written("Scheduled — Contract", "indenture.pdf")),
    entry("CP-4", "c", written("Scheduled — Contract", "facility.docx")),
  ];
  const { dialog } = open(entries);
  const drawer = within(dialog);
  expect(drawer.getAllByText("15 Apr 2027")).toHaveLength(1);
  expect(drawer.getAllByText("Scheduled — Contract")).toHaveLength(1);
  for (const source of ["agreement.pdf", "indenture.pdf", "facility.docx"]) {
    expect(drawer.getAllByText(source)).toHaveLength(1);
  }
  expect(dialog.textContent).not.toMatch(/CP-(2D|3C|4)\b/);
});

it("leaves a single-module event's drawer as it was", () => {
  const entries = [entry("CP-2D", "a", written("Scheduled — Contract", "agreement.pdf"))];
  const { dialog } = open(entries);
  expect(within(dialog).getByRole("link", { name: "Open in Evidence" })).toBeInTheDocument();
  expect(dialog.textContent).toContain("Liquidity");
  expect(dialog.textContent).not.toContain("Recorded by");
});
