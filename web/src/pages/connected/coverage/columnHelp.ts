import { bandPhrases, LIQUIDITY, type Column, type Market } from "./model";

const MEDIAN = "△ above · ▽ below · ○ at the group median (computed; three or more).";

/**
 * A column's help, as the grid's key draws it (G-3 band form; plan §3.6): what a dot, a mark or a change
 * means for that column. Null for a column with nothing to explain.
 */
export function columnHelp(column: Column, market: Market | null | undefined): string | null {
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
