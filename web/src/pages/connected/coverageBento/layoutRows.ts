import type { PanelId } from "./layoutModel";

export type CardId = "strip" | "grid" | PanelId;

const UNIT = 32;
const GAP = 16;

/** Row units a card of this height needs: the smallest n >= 1 with 32n + 16(n - 1) >= height. */
export function rowUnits(height: number): number {
  return Math.max(1, Math.ceil((height + GAP) / (UNIT + GAP)));
}

/** Rows per drawn card. A card absent from `heights` is not drawn and gets no entry. */
export function layoutRows(
  heights: Readonly<Partial<Record<CardId, number>>>,
): Partial<Record<CardId, number>> {
  const rows: Partial<Record<CardId, number>> = {};
  for (const id of Object.keys(heights) as CardId[]) {
    const height = heights[id];
    if (height !== undefined) rows[id] = rowUnits(height);
  }
  return rows;
}

/**
 * Rows the left column keeps empty under the grid so the 4-span side cards stay in their own column
 * (E-CV-15): the side stack's rows (an expanded card is full width, so left out) less the grid's own.
 */
export function gridReserve(
  rows: Readonly<Partial<Record<CardId, number>>>,
  expanded: PanelId | null,
): number {
  if (rows.grid === undefined) return 0;
  let stack = 0;
  for (const id of Object.keys(rows) as CardId[]) {
    if (id !== "strip" && id !== "grid" && id !== expanded) stack += rows[id] ?? 0;
  }
  return Math.max(0, stack - rows.grid);
}
