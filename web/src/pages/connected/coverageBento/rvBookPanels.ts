import { RV_UNITS, type RvBlock, type RvValue } from "../coverage/rvReply";
import type { TraceNotes, WrittenGap } from "@/pages/library/parts/TraceParts";
import { isNotSupplied, rvCellText } from "./rvCell";

export type RvDepth = "compact" | "detailed";

/** One RV card's schema: the label column and the value columns, in canonical names (3.3, C-O19). */
type CardSchema = {
  label: string;
  all: readonly string[];
  compact: readonly string[];
};

export const INDEX_STATISTICS_SCHEMA: CardSchema = {
  label: "Index",
  all: [
    "Market Value ($Bn)",
    "Avg Price",
    "Δ1D",
    "Δ1W",
    "Δ1M",
    "Δ3M",
    "Δ6M",
    "Δ1YR",
    "ΔYTD",
    "YTM",
    "3Y DM",
  ],
  compact: ["Δ1M", "YTM", "3Y DM"],
};
export const SECTOR_AVERAGES_SCHEMA: CardSchema = {
  label: "Rating",
  all: [
    "# Issuers",
    "Size",
    "Margin",
    "Maturity",
    "Bid",
    "Ask",
    "Δ1D",
    "Δ1W",
    "Δ1M",
    "Δ3M",
    "Δ6M",
    "Δ1YR",
    "ΔYTD",
    "Mid YTM",
    "Mid 3Y DM",
  ],
  compact: ["# Issuers", "Mid YTM", "Mid 3Y DM"],
};

export type BlockTable = {
  id: string;
  /** The block's own title, the only label a block is drawn under (never its id). */
  title: string;
  /** The book's own headings, the label column's first. */
  head: string[];
  rows: { id: string; label: string; cells: string[] }[];
  /** Every cell drawn as a dash, with the token the book wrote (null for a blank cell). */
  gaps: { rowLabel: string; heading: string; token: string | null }[];
  stale: boolean;
};

const heading = (block: RvBlock, column: string): string => block.headers[column] ?? column;

function hasSupplied(block: RvBlock, schema: CardSchema): boolean {
  return block.rows.some((row) =>
    schema.all.some((column) => {
      const value = row[column];
      return value !== undefined && !isNotSupplied(value);
    }),
  );
}

function tableOf(block: RvBlock, schema: CardSchema, depth: RvDepth): BlockTable {
  const wanted = depth === "compact" ? schema.compact : schema.all;
  const columns = wanted.filter((column) => block.columns.includes(column));
  const gaps: BlockTable["gaps"] = [];
  const rows = block.rows.map((row, at) => {
    const labelValue: RvValue | undefined = row[schema.label];
    const label = labelValue === undefined ? "–" : rvCellText(labelValue);
    const cells = columns.map((column) => {
      const value = row[column];
      if (value === undefined) {
        gaps.push({ rowLabel: label, heading: heading(block, column), token: null });
        return "–";
      }
      if (isNotSupplied(value)) {
        gaps.push({ rowLabel: label, heading: heading(block, column), token: value.token ?? null });
      }
      return rvCellText(value, RV_UNITS[column]);
    });
    return { id: `${block.id}:${String(at)}`, label, cells };
  });
  return {
    id: block.id,
    title: block.title,
    head: [heading(block, schema.label), ...columns.map((column) => heading(block, column))],
    rows,
    gaps,
    stale: block.stale,
  };
}

/** The blocks with a supplied value, as tables; a block with none is skipped (G-5). Reply order, rows as given. */
export function blockTables(
  blocks: readonly RvBlock[],
  schema: CardSchema,
  depth: RvDepth,
): BlockTable[] {
  return blocks.filter((block) => hasSupplied(block, schema)).map((b) => tableOf(b, schema, depth));
}

/** The block a Sector averages card shows: the pick if it is offered, else the first offered. */
export function shownBlockId(offered: readonly string[], chosen: string | null): string | null {
  if (chosen !== null && offered.includes(chosen)) return chosen;
  return offered[0] ?? null;
}

/**
 * The sector-averages blocks with the mapped ones first, each group in the reply's order. A tab with no
 * saved sector mapping is titled by its own tab name (rvReply `blocksOf`), so it is a block whose title
 * is its tab; it is listed after the mapped blocks and is the default only when none is mapped (E-CV-16).
 */
export function mappedFirst(blocks: readonly RvBlock[]): readonly RvBlock[] {
  const unmapped = (block: RvBlock) => block.title === tabAndLine(block.id).tab;
  return [...blocks.filter((block) => !unmapped(block)), ...blocks.filter(unmapped)];
}

/** "tab" and the header row's line from a block id `${tab}#${line}`. */
function tabAndLine(id: string): { tab: string; line: string | null } {
  const at = id.lastIndexOf("#");
  return at < 0 ? { tab: id, line: null } : { tab: id.slice(0, at), line: id.slice(at + 1) };
}

/**
 * The drawer's notes for a card: "RV book", each block's tab and header row's line, the read time,
 * and each cell the book did not supply with its token. Nothing here is drawn outside the drawer.
 */
export function rvBookNotes(tables: readonly BlockTable[], readText: string | null): TraceNotes {
  const blocks = tables.map(({ id }) => {
    const { tab, line } = tabAndLine(id);
    return line === null ? tab : `${tab}, header row at line ${line}`;
  });
  const gaps: WrittenGap[] = tables.flatMap((table) =>
    table.gaps.map(({ rowLabel, heading: column, token }) => ({
      label: column,
      rowLabel,
      value: token ?? "blank cell",
    })),
  );
  return {
    references: ["RV book", ...blocks, ...(readText === null ? [] : [`read ${readText}`])],
    gaps,
  };
}
