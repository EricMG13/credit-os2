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
  expanded: PanelId | null,
): Partial<Record<CardId, number>> {
  const rows: Partial<Record<CardId, number>> = {};
  let panelSum = 0;
  for (const id of Object.keys(heights) as CardId[]) {
    const height = heights[id];
    if (height === undefined) continue;
    const n = rowUnits(height);
    rows[id] = n;
    if (id !== "strip" && id !== "grid" && id !== expanded) panelSum += n;
  }
  if (rows.grid !== undefined) rows.grid = Math.max(rows.grid, panelSum);
  return rows;
}
