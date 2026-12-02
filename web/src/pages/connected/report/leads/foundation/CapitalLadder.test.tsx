// S3-T6 fix round 1 (C-R18, C-R16, §1.9.6 item 4): the supplied EV, equity and share-of-EV path of
// the capital-structure ladder. Northbridge writes these rows Not supplied, so the cases mutate its
// Coverage data cells by hand; the expected words are written out here, not computed.
import { cleanup, render, screen, within } from "@testing-library/react";
import path from "node:path";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, Table } from "../../../publishedReport";
import { fixtureEntry } from "../markdown.fixture";
import { leadProps } from "../lead.fixture";
import { CapitalLadder } from "./DebtStack";

afterEach(cleanup);

const handoff = () => {
  const entry = fixtureEntry(
    "CP-1",
    path.resolve(import.meta.dirname, "../../../../../../../proof/handoffs/CP-1.md"),
  );
  const tables = entry.sections.flatMap((section) =>
    section.blocks.filter((block): block is Table => block.type === "table"),
  );
  const stack = tables.find((table) => table.headers[0] === "Facility");
  if (!stack) throw new Error("no debt stack");
  return fixtureEntry(
    "CP-1",
    path.resolve(import.meta.dirname, "../../../../../../../proof/handoffs/CP-1.md"),
    {
      charts: [
        {
          title: "Debt stack",
          table: stack.line,
          kind: "stack",
          label: 0,
          rank: 1,
          secured: 2,
          amount: 3,
          leverage: 4,
          unit: "US$m",
        },
      ] as OutputEntry["output"]["charts"],
    },
  );
};

/** Overwrite the Value cell of a Coverage data row whose Field cell is `field`. */
function write(entry: OutputEntry, values: Record<string, string>) {
  const rows = entry.sections
    .flatMap((section) => section.blocks)
    .flatMap((block) => (block.type === "table" && block.headers[0] === "Field" ? block.rows : []))
    .filter((row) => row.cells[1] === "FY2024");
  for (const [field, value] of Object.entries(values)) {
    const row = rows.find((candidate) => candidate.cells[0] === field);
    if (!row) throw new Error(`no row ${field}`);
    row.cells[2] = value;
  }
}

const draw = (entry: OutputEntry) => {
  render(<CapitalLadder lead={leadProps(entry)} />);
  return screen.getByRole("region", { name: "Capital structure ladder" });
};
const rowOf = (card: HTMLElement, label: RegExp) =>
  within(card)
    .getAllByRole("row")
    .find((row) => label.test(row.textContent)) as HTMLElement;

const SUPPLIED = {
  "enterprise value": "2750",
  "enterprise value date": "2025-03-31",
  "equity value": "1625",
  "share of EV (Senior secured term loan)": "43.6",
  "share of EV (Senior notes)": "Not supplied: no share is stated",
};

it("draws supplied EV, equity and share rows, each naming the EV date (C-R18)", () => {
  const entry = handoff();
  write(entry, SUPPLIED);
  const card = draw(entry);
  expect(rowOf(card, /^Enterprise value/).textContent).toContain("$2,750m");
  expect(rowOf(card, /^Enterprise value/).textContent).toContain("2025-03-31");
  expect(rowOf(card, /^Equity value/).textContent).toContain("$1,625m");
  expect(rowOf(card, /^Equity value/).textContent).toContain("2025-03-31");
  expect(within(card).getByRole("columnheader", { name: /Share of EV.*2025-03-31/ })).toBeTruthy();
  expect(rowOf(card, /^Senior secured term loan/).textContent).toContain("43.6%");
});

it("draws a stated-gap share as a dash with the gap icon, not an empty cell (C-R16)", () => {
  const entry = handoff();
  write(entry, SUPPLIED);
  const row = rowOf(draw(entry), /^Senior notes/);
  expect(row.textContent).toContain("–");
  expect(within(row).getAllByRole("button").length).toBeGreaterThan(0);
});

it("omits only Not supplied EV rows; another reader gap draws its row with a dash and the icon", () => {
  const entry = handoff();
  write(entry, { "enterprise value": "Not calculable: no market price", "equity value": "1625" });
  const card = draw(entry);
  const ev = rowOf(card, /^Enterprise value/);
  expect(ev.textContent).toContain("–");
  expect(within(ev).getAllByRole("button").length).toBeGreaterThan(0);
  expect(rowOf(card, /^Equity value/).textContent).toContain("$1,625m");
});

/** Drop the Coverage data rows whose Field cell is `field`. */
function dropRow(entry: OutputEntry, field: string) {
  const coverage = entry.sections
    .flatMap((section) => section.blocks)
    .find((block) => block.type === "table" && block.headers[0] === "Field");
  if (coverage?.type !== "table") throw new Error("no coverage table");
  coverage.rows = coverage.rows.filter((row) => row.cells[0] !== field);
}

it("draws a dash with the gap icon for a facility the handoff writes no share for (C-R16)", () => {
  const entry = handoff();
  write(entry, SUPPLIED);
  dropRow(entry, "share of EV (Senior notes)");
  const card = draw(entry);
  const row = rowOf(card, /^Senior notes/);
  expect(row.textContent).toContain("–");
  expect(within(row).getAllByRole("button").length).toBeGreaterThan(0);
  expect(row.querySelector("[title='share of EV not written for this class']")).not.toBeNull();
  expect(rowOf(card, /^Cash/).querySelector("[title*='share of EV']")).toBeNull();
});

it.each([
  ["no date row", undefined, "EV date not stated"],
  ["a stated gap", "Not supplied: date withheld", "date withheld"],
])("flags the EV as undated when the date is %s (C-R18)", (_name, date, reason) => {
  const entry = handoff();
  write(entry, { ...SUPPLIED, ...(date === undefined ? {} : { "enterprise value date": date }) });
  if (date === undefined) dropRow(entry, "enterprise value date");
  const card = draw(entry);
  const ev = rowOf(card, /^Enterprise value/);
  expect(ev.textContent).not.toContain("2025-03-31");
  expect(ev.querySelector(`[title="${reason}"]`)).not.toBeNull();
  expect(within(ev).getAllByRole("button").length).toBeGreaterThan(0);
  expect(
    within(card).getByRole("columnheader", { name: /Share of EV.*EV date not stated/ }),
  ).toBeTruthy();
});

it("draws no EV or equity row when CP-1 writes them Not supplied", () => {
  const card = draw(handoff());
  expect(rowOf(card, /^Enterprise value/)).toBeUndefined();
  expect(rowOf(card, /^Equity value/)).toBeUndefined();
});

// G-13 round 3: the Amount header draws the unit as a label ($m), never the raw US$m.
it("headers the Amount column with the unit label, never the raw unit", () => {
  const card = draw(handoff());
  const headers = within(card)
    .getAllByRole("columnheader")
    .map((header) => header.textContent);
  expect(headers).toContain("Amount, $m");
  expect(headers.some((header) => /US\$m/.test(header))).toBe(false);
});
