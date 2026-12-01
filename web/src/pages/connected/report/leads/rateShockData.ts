import type { OutputEntry, Row, Table } from "../../publishedReport";
import { readFigureCell, type Cell } from "../overview/figureData";
import { cellAt, locate, said } from "./validationData";

/** A written cell read with its gap reason kept; nothing is computed from it. */
const written = (text: string | undefined) => readFigureCell(text ?? "", [], "");

export type ShockPair = {
  /** The shock as written ("100 bp"). */
  shock: string;
  before: Cell;
  after: Cell;
  line: number;
};

const SHOCK_HEADERS = [
  "Rate shock",
  "Added annual interest before hedges",
  "Added annual interest after hedges",
];

/** CP-2E's "Interest rate shock": each shock's written added interest before and after hedges. */
export function rateShockPairs(entry: OutputEntry): ShockPair[] | null {
  const found = locate(entry, SHOCK_HEADERS);
  if (found.state !== "found") return null;
  const { table } = found;
  return table.rows.map((row) => ({
    shock: (cellAt(table, row, "Rate shock") ?? "").trim(),
    before: written(cellAt(table, row, SHOCK_HEADERS[1] ?? "")),
    after: written(cellAt(table, row, SHOCK_HEADERS[2] ?? "")),
    line: row.line,
  }));
}

export type HedgeTerm = {
  instrument: string;
  covered: string;
  rateStrike: string;
  maturity: string;
  line: number;
};

/** The hedge schedule's terms as written (no notional: the split carries the amounts). */
export function hedgeTerms(entry: OutputEntry): HedgeTerm[] | null {
  const found = locate(entry, ["Hedge Type", "Instrument Covered", "Rate / Strike", "Maturity"]);
  if (found.state !== "found") return null;
  const { table } = found;
  const text = (row: Row, header: string) => (cellAt(table, row, header) ?? "").trim();
  return table.rows.map((row) => ({
    instrument: text(row, "Hedge Type"),
    covered: text(row, "Instrument Covered"),
    rateStrike: text(row, "Rate / Strike"),
    maturity: text(row, "Maturity"),
    line: row.line,
  }));
}

export type HedgeSplit = {
  hedged: Cell | null;
  unhedged: Cell | null;
  /** As written ("62.50%"). */
  unhedgedShare: Cell | null;
  total: Cell | null;
  /** Null unless the handoff writes it: the reader never computes a share. */
  hedgedShare: Cell | null;
};

const SPLIT_HEADERS = ["Metric", "Amount", "Credit Implication"];

const amountOf = (table: Table, label: RegExp): Cell | null => {
  const rows = table.rows.filter((row) => label.test((row.cells[0] ?? "").trim()));
  const [only] = rows;
  return rows.length === 1 && only ? written(cellAt(table, only, "Amount")) : null;
};

/** CP-2E's floating-rate exposure split, every figure as the module wrote it. */
export function hedgeSplit(entry: OutputEntry): HedgeSplit | null {
  const found = locate(entry, SPLIT_HEADERS);
  if (found.state !== "found") return null;
  const { table } = found;
  return {
    hedged: amountOf(table, /^hedged floating-rate debt$/i),
    unhedged: amountOf(table, /^unhedged floating-rate debt$/i),
    unhedgedShare: amountOf(table, /^unhedged debt percentage$/i),
    total: amountOf(table, /^total debt$/i),
    hedgedShare: amountOf(table, /^hedged (?:floating-rate )?debt (?:percentage|share)$/i),
  };
}

export type LabelledFigure = { text: string; line: number };

/** The last cell of the one row any table labels with this words; null when none or several. */
function labelled(entry: OutputEntry, label: RegExp): LabelledFigure | null {
  const rows = entry.sections
    .flatMap((section) => section.blocks)
    .filter((block): block is Table => block.type === "table")
    .flatMap((table) => table.rows)
    .filter((row) => label.test((row.cells[0] ?? "").trim()) && row.cells.length > 1);
  const [only] = rows;
  const cell = only?.cells.at(-1);
  if (rows.length !== 1 || !only || cell === undefined) return null;
  const value = said(cell);
  return value.kind === "text" ? { text: value.text, line: only.line } : null;
}

/** The all-in cover when the handoff writes one under that label (CP-2E's Northbridge does not). */
export const allInCover = (entry: OutputEntry) => labelled(entry, /^all-in (?:interest )?cover/i);

/** The currency share when the handoff writes one under that label (CP-2E's Northbridge does not). */
export const currencyShare = (entry: OutputEntry) =>
  labelled(entry, /^(?:foreign[- ])?currency (?:share|split|mix)/i);
