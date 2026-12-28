import { serviceText } from "../api";
import { outputEntries, type Snapshot } from "../publishedReport";
import { buildCalendar, upcomingCalendarRows } from "../report/calendarData";

export type NextEvent = {
  /** The date as the module wrote it. */
  date: string;
  name: string;
  /** The event's start as the Calendar reads it (ms since epoch), so a quarter or year date sorts by when it begins. */
  from: number;
  /** The event's status as written, such as "Scheduled — Contract"; empty when none. */
  status: string;
  /** The recorded period holds the as-of date, so the exact date is unresolved. */
  withinRecordedPeriod: boolean;
  href: string;
  /** Some event row of the report could not be placed on the Calendar, so an earlier date may exist. */
  unplaced: boolean;
};

/**
 * The first dated event on or after the run's as-of date, by the Calendar's own reader. "none" only when
 * the Calendar read every event table and none is upcoming; "unknown" when it could not say: no
 * readable as-of date, the report is not in the snapshot, or event rows could not be read or placed.
 */
// Any run, output or section field this reads must also be carried by `calendar_payload` (react_frontend/library_cards.py) and `CalendarPayload` (libraryTable/calendarPayload.ts): `calendarSnapshot` rebuilds only those.
export function nextDatedEvent(snapshot: Snapshot, folder: string): NextEvent | "none" | "unknown" {
  const found = Object.entries(snapshot.workspace.runs).find(([, run]) => run.folder === folder);
  if (!found) return "unknown";
  const [routeKey, run] = found;
  const calendar = buildCalendar(outputEntries(snapshot, run, routeKey), folder);
  const { rows } = calendar;
  // A withheld analysis shows the Library no events, as a blocked output always has (C-D3-2 key).
  const gaps = calendar.gaps.filter(({ withheld }) => !withheld);
  const upcoming = upcomingCalendarRows(rows, run.asOf);
  if (upcoming === null) return "unknown";
  const first = upcoming[0];
  const date = first?.cells[0];
  const name = first?.cells[3];
  if (first && date && name)
    return {
      date,
      from: first.from,
      // A module code in the event's words is drawn as the module's name, never as the code.
      name: serviceText(name),
      status: serviceText(first.cells[4] ?? ""),
      withinRecordedPeriod: first.timingWithinRecordedPeriod,
      href: first.href,
      unplaced: gaps.length > 0,
    };
  return gaps.length > 0 ? "unknown" : "none";
}
