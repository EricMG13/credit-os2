import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry, Table } from "../publishedReport";
import { cellsOf, northbridge, renderModulePage, textOf } from "./answerKey.fixture";

afterEach(cleanup);

type Row = Table["rows"][number];

function edited(change: (table: Table, row: Row) => void) {
  const entry: OutputEntry = structuredClone(northbridge("CP-3"));
  const table = entry.sections
    .filter((section) => section.heading === "Instrument data")
    .flatMap((section) => section.blocks)
    .find((block): block is Table => block.type === "table");
  const row = table?.rows[0];
  if (!table || !row) throw new Error("no Instrument data row");
  change(table, row);
  return entry;
}

function card(entry: OutputEntry) {
  renderModulePage("CP-3", "Security selection", entry);
  return screen.getByRole("region", { name: "Recommendation by instrument" });
}

const set = (table: Table, row: Row, header: string, text: string) => {
  row.cells[table.headers.indexOf(header)] = text;
};

function firstRow(view: HTMLElement) {
  const row = within(view).getAllByRole("row")[1];
  if (!row) throw new Error("no row");
  return row;
}

describe("instrument table gaps and figures", () => {
  it("a stated price gap is a dash, the row icon is in the gap state, the pane gives the reason", () => {
    const view = card(
      edited((table, row) => {
        set(table, row, "Price", "Not supplied: no quote");
      }),
    );
    const first = firstRow(view);
    expect(cellsOf(first).slice(0, 3)).toEqual(["Synthetic secured notes", "1L", "–"]);
    fireEvent.click(within(first).getByRole("button", { name: /Sources · 1 gap/ }));
    expect(textOf(document.body)).toContain("no quote");
    expect(textOf(view)).not.toContain("Not supplied");
  });

  it("a missing RV or Recommendation is a dash with no in-cell reason", () => {
    const view = card(
      edited((table, row) => {
        set(table, row, "RV", "Not supplied: no view");
        set(table, row, "Bucket", "Not supplied: not rated");
      }),
    );
    expect(cellsOf(firstRow(view)).slice(4, 6)).toEqual(["–", "–"]);
    expect(textOf(view)).not.toMatch(/no view|not rated/);
  });

  it("draws no 'Prices as of' caption when the rows' dates disagree", () => {
    const view = card(
      edited((table, row) => {
        set(table, row, "Quote date", "2025-04-02");
      }),
    );
    expect(textOf(view)).not.toContain("Prices as of");
  });

  it("draws a negative figure in table notation, never -0.00", () => {
    const view = card(
      edited((table, row) => {
        set(table, row, "Price", "-5.5");
        set(table, row, "Yield", "-0.004");
      }),
    );
    expect(cellsOf(firstRow(view)).slice(2, 4)).toEqual(["(5.50)", "0.00%"]);
  });
});
