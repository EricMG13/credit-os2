export type EventLocation = { owner: string; href: string };
export type CalendarRow = EventLocation & { cells: string[]; from: number; to: number };

/** What the Calendar draws for a name that only cites a register; it says nothing about the event. */
const PLACEHOLDER_NAME = "See Evidence";

/** One event as the reader sees it, with every row (one per recording module) that states it. */
export type FoldedEvent<R extends CalendarRow> = { key: string; rows: R[] };

/**
 * Rows from several modules are one event only when they state the same date, precision, name,
 * status, relevance and timing note; an unnamed row is never merged. The Calendar and "Dates to
 * watch" both read their events through this fold.
 */
export function foldRows<R extends CalendarRow & { timingWithinRecordedPeriod?: boolean }>(
  rows: readonly R[],
): FoldedEvent<R>[] {
  const found = new Map<string, FoldedEvent<R>>();
  for (const [at, row] of rows.entries()) {
    const named = row.cells[3] && row.cells[3] !== PLACEHOLDER_NAME;
    const key = named
      ? JSON.stringify([
          ...[0, 1, 3, 4, 6].map((index) => row.cells[index] ?? ""),
          row.timingWithinRecordedPeriod,
        ])
      : `unnamed-${String(at)}`;
    const known = found.get(key);
    if (known) known.rows.push(row);
    else found.set(key, { key, rows: [row] });
  }
  return [...found.values()];
}
