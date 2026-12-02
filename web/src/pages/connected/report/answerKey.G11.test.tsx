// Answer key S3-T4a, ruling G-11 (Security selection, CP-3). Northbridge synthetic run
// (proof/handoffs, as of 2025-03-31). Written on visible text and roles only; the implementer
// does not edit this file.
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { cellsOf, northbridge, renderModulePage, textOf } from "./answerKey.fixture";

afterEach(cleanup);

function recommendationTable() {
  renderModulePage("CP-3", "Security selection", northbridge("CP-3"));
  const card = screen.getByRole("region", { name: "Recommendation by instrument" });
  return within(card).queryByRole("grid") ?? within(card).getByRole("table"); // controller: frozen DataTable
}

function card() {
  return screen.getByRole("region", { name: "Recommendation by instrument" }); // controller: frozen DataTable
}

describe("G-11 recommendation by instrument", () => {
  it("G-11 caption: the table is captioned 'Prices as of 31 Mar 2025'", () => {
    recommendationTable();
    expect(textOf(card())).toContain("Prices as of 31 Mar 2025"); // controller: frozen DataTable
  });

  it("G-11 columns: Instrument | Rank | Price | Yield | RV | Recommendation, then a trace column", () => {
    const headers = within(recommendationTable())
      .getAllByRole("columnheader")
      .map((header) => textOf(header));
    expect(headers.slice(0, 6)).toEqual([
      "Instrument",
      "Rank",
      "Price",
      "Yield",
      "RV",
      "Recommendation",
    ]);
    expect(headers).toHaveLength(7);
  });

  it("G-11 rows: three instruments, in this order, with these values", () => {
    const rows = within(recommendationTable())
      .getAllByRole("row")
      .slice(1)
      .map((row) => cellsOf(row).slice(0, 6));
    expect(rows).toEqual([
      ["Synthetic secured notes", "1L", "93.80", "7.01%", "Fair", "Neutral"],
      ["Synthetic unsecured notes", "SU", "88.12", "8.90%", "Unclear", "Requires More Work"],
      ["Synthetic term loan", "1L", "99.25", "6.08%", "Unclear", "Requires More Work"],
    ]);
  });

  it("G-11 no bar: no image or svg bar in any cell", () => {
    const table = recommendationTable();
    // controller: frozen DataTable — the last cell of a row is its source icon (G-11 "… | ⓘ")
    const dataCells = within(table)
      .getAllByRole("row")
      .slice(1)
      .flatMap((row) => [...row.querySelectorAll('td,[role="gridcell"]')].slice(0, -1));
    expect(dataCells.length).toBeGreaterThan(0);
    for (const cell of dataCells) {
      expect(cell.querySelectorAll('svg,[role="img"]')).toHaveLength(0);
    }
  });

  it("G-11 plain figures: no 'rounded', no '7.0100', no 'points bid'", () => {
    expect(textOf(recommendationTable())).not.toMatch(/rounded|7\.0100|points bid/i);
  });

  it.todo("G-11 colour: RV Fair is grey");
  it.todo("G-11 colour: RV Unclear is amber");
  it.todo("G-11 colour: Recommendation Neutral is an outline chip");
  it.todo("G-11 colour: Recommendation Requires More Work is amber");
});
