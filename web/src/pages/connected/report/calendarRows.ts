import { blocked, type OutputEntry } from "../publishedReport";

export type EventLocation = { owner: string; href: string };
/** `written` keeps the status and source as recorded: only the one trace drawer shows them. */
export type CalendarRow = EventLocation & {
  cells: string[];
  written: { status: string; source: string };
  from: number;
  to: number;
};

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

/**
 * The modules that recorded a folded event, in the order first recorded, each with its own rows.
 * A module is its owner name: one module writing the event in two tables is one module. Every
 * module count and "Recorded by" line reads this.
 */
export function recordingModules<R extends CalendarRow>(rows: readonly R[]) {
  const found = new Map<string, R[]>();
  for (const row of rows) found.set(row.owner, [...(found.get(row.owner) ?? []), row]);
  return [...found].map(([owner, own]) => ({ owner, rows: own }));
}

/** "Recorded by N modules", or the one module's name: the table cell and the drawer header. */
export function recordedBy(owners: readonly string[]) {
  return owners.length > 1 ? `Recorded by ${String(owners.length)} modules` : (owners[0] ?? "");
}

/** Why none of a report’s dated events may be placed, in reader words; empty when they may. */
export function withheldReason(entry: OutputEntry) {
  const cause = blocked(entry)
    ? "this analysis is not assessable"
    : entry.output.state?.established === false
      ? "the state of this analysis is not established"
      : "";
  return cause && `These dated events are withheld because ${cause}.`;
}
