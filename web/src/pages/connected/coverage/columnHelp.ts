import { bandPhrases, LIQUIDITY, type Column, type Market, type Reply, type Row } from "./model";
import { deskState, readTimeText } from "./rvReply";

const MEDIAN = "△ above · ▽ below · ○ at the group median (computed; three or more).";

/** The columns the cell reads from the RV book (`shownIn`): market measures, `rv:` cells and the four ratings. */
const isRvBookColumn = (column: Column) =>
  column.id.startsWith("mkt:") ||
  column.rv !== undefined ||
  column.id === "rating" ||
  column.agency !== undefined;

/**
 * The note an RV-book column's heading carries when the chosen period group is older than the newest:
 * the book is read once, so its figures are of the read and not of that group (redo-review D-8). Null
 * for the newest group, an RV book not read, or rows that do not say which group is chosen (none shown).
 */
export function rvBookNote(data: Reply, rows: readonly Row[]): string | null {
  const groups = data.periodGroups?.groups ?? [];
  const first = rows[0];
  const chosen = first && groups.find((group) => group.members.includes(first.member));
  const desk = deskState(data);
  if (!chosen || desk.kind !== "read") return null;
  const newer = groups.some(
    (group) =>
      group.year > chosen.year || (group.year === chosen.year && group.quarter > chosen.quarter),
  );
  return newer
    ? `RV book, read ${readTimeText(desk.readAt, new Date())}; not of ${chosen.label}`
    : null;
}

/**
 * A column's help, as the grid's key draws it (G-3 band form; plan §3.6): what a dot, a mark or a change
 * means for that column. Null for a column with nothing to explain.
 */
export function columnHelp(
  column: Column,
  market: Market | null | undefined,
  rvNote: string | null = null,
): string | null {
  const help = helpOf(column, market);
  if (rvNote === null || !isRvBookColumn(column)) return help;
  return help === null ? rvNote : `${help} ${rvNote}`;
}

function helpOf(column: Column, market: Market | null | undefined): string | null {
  if (column.delta !== undefined) {
    return "The change from a year earlier, computed. Green better, red worse; grey for a measure the badge colours do not cover, a leverage at or below zero, or a negative cover. Money shows growth, others the difference.";
  }
  if (column.id === "rating") return "c = computed: the composite of the agency ratings.";
  if (column.id === "mkt:dm") {
    return "Marks count instruments of the same seniority, tenor, rating bucket and currency.";
  }
  if (column.id === LIQUIDITY)
    return `${MEDIAN} c = computed: cash + undrawn committed facilities.`;
  if (column.field === undefined || !column.numeric) return null;
  const bands = bandPhrases(column.fieldLabel ?? "", market);
  return bands === null
    ? MEDIAN
    : `A dot marks ${bands.warm} (amber) or ${bands.hot} (red). ${MEDIAN}`;
}
