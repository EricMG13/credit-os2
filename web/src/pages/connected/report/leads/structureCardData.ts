import type { OutputEntry, Row, Table } from "../../publishedReport";
import { latestReported, periodPlace, type ReportView } from "../../reportView";
import { figureSource, unitOf, type Cell } from "../overview/figureData";
import { stackRows, type StackRow } from "../overview/structureData";
import { said, type Said } from "./validationData";

/** One link between two entities, the edge type as the module wrote it. */
export type EntityLink = {
  from: string;
  to: string;
  word: string;
  /** The row's Relationship cell as written (a gap or empty cell does not skip the row). */
  relationship: Said;
  line: number;
};

const MAPS = ["Map: legal entities", "Map: intercreditor"];
const MAP_HEADERS = ["From", "Relationship", "Edge type", "To"];

const tablesUnder = (entry: OutputEntry, headings: readonly string[]) =>
  entry.sections
    .filter((section) => headings.includes(section.heading))
    .flatMap((section) => section.blocks)
    .filter((block): block is Table => block.type === "table");

/** A map row the chain could not draw: the cells it states (null where not stated) and why. */
export type SkippedLink = {
  from: string | null;
  to: string | null;
  word: string | null;
  relationship: Said;
  reason: string;
  line: number;
};

/**
 * The entity chain of Legal & covenants: entities in first-seen order and each edge as written
 * (legal-entity map first, then intercreditor map) with the row's Relationship cell as written (a
 * gap or empty Relationship does not skip a row), and each row it could not draw with its reason
 * (a stated gap cell keeps the module's words; an empty cell reads "not stated"). Null when neither
 * map holds a row. (Unlike the other readers it reads each of the two maps; it does not treat a
 * repeated map as absent.)
 */
export function entityChain(entry: OutputEntry) {
  const tables = tablesUnder(entry, MAPS).filter((table) =>
    MAP_HEADERS.every((name) => table.headers.includes(name)),
  );
  const entities: string[] = [];
  const links: EntityLink[] = [];
  const skipped: SkippedLink[] = [];
  for (const table of tables) {
    const [from, edge, to] = ["From", "Edge type", "To"].map((name) => table.headers.indexOf(name));
    const relation = table.headers.indexOf("Relationship");
    for (const row of table.rows) {
      const readings = [from, edge, to].map((at) => said(row.cells[at ?? -1]));
      const [start, word, end] = [from, edge, to].map((at, index) =>
        readings[index]?.kind === "text" ? (row.cells[at ?? -1] ?? "").trim() : null,
      );
      const relationship = said(row.cells[relation]);
      if (start && word && end) {
        for (const name of [start, end]) if (!entities.includes(name)) entities.push(name);
        links.push({ from: start, to: end, word, relationship, line: row.line });
        continue;
      }
      const reason =
        readings.flatMap((reading) => (reading.kind === "gap" ? [reading.reason] : []))[0] ||
        "not stated";
      skipped.push({
        from: start ?? null,
        to: end ?? null,
        word: word ?? null,
        relationship,
        reason,
        line: row.line,
      });
    }
  }
  return links.length === 0 && skipped.length === 0 ? null : { entities, links, skipped };
}

/** A figure the ladder marks by role. `amount` is the written cell; null with `gap` when stated absent. */
export type LadderFigure = {
  label: "Cash" | "Net debt";
  amount: string | null;
  gap?: string;
  /** Cash is drawn as a deduction; the reader only marks the row, it never negates the amount. */
  sign?: "negative";
  /** The row's own Reporting unit cell as written; null when the table has no such column or cell. */
  unit: string | null;
  line: number;
};

export type LadderRow = {
  label: string;
  amount: Cell;
  /** The published cumulative leverage cell, when the handoff writes one for the row. */
  cumulative: Cell | null;
  line?: number;
};

/** Rows sharing one written Secured value; `name` is null for rows whose class is not written. */
export type LadderGroup = { name: "Secured" | "Unsecured" | null; rows: LadderRow[] };

const groupName = (secured: StackRow["secured"]) =>
  secured === null ? null : secured ? "Secured" : "Unsecured";

function figureAt(
  table: Table,
  row: Row,
  header: string,
  label: LadderFigure["label"],
): LadderFigure | null {
  const text = (row.cells[table.headers.indexOf(header)] ?? "").trim();
  const value = said(text);
  const unitAt = table.headers.indexOf("Reporting unit");
  const unit = (unitAt < 0 ? "" : (row.cells[unitAt] ?? "")).trim() || null;
  if (value.kind === "gap") return { label, amount: null, gap: value.reason, unit, line: row.line };
  return value.kind === "text" ? { label, amount: text, unit, line: row.line } : null;
}

/** Cash and Net debt of the latest period of CP-1's "Net debt data", as written. */
function netDebtFigures(entry: OutputEntry) {
  const [table] = tablesUnder(entry, ["Net debt data"]);
  const at = table?.headers.indexOf("Period") ?? -1;
  if (!table || at < 0) return null;
  const latest = latestReported(table.rows, (row) =>
    row.cells.length === table.headers.length ? periodPlace(row.cells[at] ?? "") : undefined,
  )?.latest;
  if (!latest) return null;
  const cash = figureAt(table, latest, "Cash", "Cash");
  return {
    period: (latest.cells[at] ?? "").trim(),
    cash: cash && { ...cash, sign: "negative" as const },
    netDebt: figureAt(table, latest, "Net debt", "Net debt"),
  };
}

/**
 * The capital ladder: the same Debt stack table and descriptor Overview's "Capital structure by
 * rank" reads (`figureSource` then `stackRows`), grouped by the written Secured value, with CP-1's
 * Cash and Net debt for the latest period. Null when the stack is not there, a duplicated stack
 * table included (it is treated as absent). No equity, EV or share.
 */
export function capitalLadder(view: ReportView) {
  const source = figureSource(view, "CP-1", "Debt stack", "Financial foundation");
  if (source.state !== "ready") return null;
  const unit = unitOf(source.descriptor);
  const rows = stackRows(source.table, source.descriptor, unit);
  if (!rows) return null;
  const groups: LadderGroup[] = [];
  for (const row of rows) {
    const name = groupName(row.secured);
    let group = groups.find((candidate) => candidate.name === name);
    if (!group) {
      group = { name, rows: [] };
      groups.push(group);
    }
    group.rows.push({
      label: row.label,
      amount: row.amount,
      cumulative: row.leverage,
      line: row.line,
    });
  }
  const net = netDebtFigures(source.entry);
  return {
    unit,
    groups,
    period: net?.period ?? null,
    cash: net?.cash ?? null,
    netDebt: net?.netDebt ?? null,
  };
}
