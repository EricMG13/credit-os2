// A unit outside the ruled symbol table, or a change with no printable percentage, draws no badge:
// the table's change cell then holds the exact difference of the two stated figures alone (§1.2: no direction or tone word).
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry } from "../../../publishedReport";
import { cp1Entry, leadProps } from "../fixtures/load";
import { edited, setCell } from "../fixtures/mutations";
import { EarningsDebtTile } from "./EarningsDebt";

afterEach(cleanup);

const WORDS = /\b(?:up|down|better|worse|rose|fell)\b/i;

/** The retained CP-1 entry with every unit cell rewritten (a mutated entry, not a real handoff). */
const inUnit = (entry: OutputEntry, unit: string) =>
  edited(entry, (table) => ({
    ...table,
    rows: table.rows.map((row) => ({
      ...row,
      cells: row.cells.map((cell) =>
        /^(?:US\$m|USD millions?)$/i.test(cell.trim()) ? unit : cell,
      ),
    })),
  }));

function tileOf(entry: OutputEntry) {
  render(<EarningsDebtTile lead={leadProps(entry)} />);
  return screen.getByRole("region", { name: "Earnings and debt" });
}

function changeCells(tile: HTMLElement) {
  fireEvent.click(within(tile).getByRole("button", { name: /Table view/ }));
  return within(within(tile).getByRole("table"))
    .getAllByRole("row")
    .slice(1)
    .map((row) => row.lastElementChild?.textContent ?? "");
}

function everything(tile: HTMLElement) {
  const labels = [...tile.querySelectorAll("[aria-label]")].map((n) =>
    n.getAttribute("aria-label"),
  );
  return [tile.textContent, ...labels].join(" ");
}

describe("the change with no badge is written without a word", () => {
  it("an unlisted unit (R$m): the exact difference alone, in the table and the card", () => {
    const tile = tileOf(inUnit(cp1Entry(), "R$m"));
    const cells = changeCells(tile);
    // Revenue 6,585 -> 7,940 and gross debt 19,750 -> 24,880, written by hand from the handoff.
    expect(cells[0]).toBe("+1,355");
    expect(cells[3]).toBe("+5,130");
    for (const cell of cells.slice(0, 4)) expect(cell).not.toMatch(WORDS);
    // The leverage badge (unit x) is listed and keeps its own sentence; the money rows have none.
    const text = everything(tile).replace(/rose 0\.26x year on year, worse/g, "");
    expect(text).not.toMatch(/\b(?:up|down|better|worse|rose|fell)\b/i);
  });

  it("a listed unit with a negative prior (no printable %): the exact difference, no word", () => {
    const entry = setCell(cp1Entry(), "Chart data: revenue and EBITDA", 0, "Revenue", "-50");
    const tile = tileOf(entry);
    const cells = changeCells(tile);
    // Revenue -50 -> 7,940: the exact change is +7,990 but no growth % exists on a negative base.
    expect(cells[0]).toBe("+7,990");
    expect(cells[0]).not.toMatch(WORDS);
    expect(everything(tile)).not.toMatch(/rose 20\.6%/);
  });
});
