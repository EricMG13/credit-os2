import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { serviceText } from "../api";
import { outputEntries, type Snapshot } from "../publishedReport";
import { buildCalendar, upcomingCalendarRows } from "../report/Calendar";
import type { LoadSnapshot } from "./rowSnapshot";

export type NextEvent = {
  /** The date as the module wrote it. */
  date: string;
  /** The Calendar's own interval for the date, as it sorts its rows (a month, quarter or year spans its days). */
  from: number;
  to: number;
  name: string;
  /** The event's status as written, such as "Scheduled — Contract"; empty when none. */
  status: string;
  /** The recorded period holds today, so the exact date is unresolved. */
  withinRecordedPeriod: boolean;
  href: string;
  /** Some event row of the report could not be placed on the Calendar, so an earlier date may exist. */
  unplaced: boolean;
};

/** A date's calendar day in the browser's own time zone, as YYYY-MM-DD. */
export function localDay(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${String(now.getFullYear())}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/**
 * The earliest dated event on or after `today` (YYYY-MM-DD, the browser's date), by the Calendar's
 * own reader; the run's as-of date does not matter, so an event already past is never "next". "none"
 * only when the Calendar read every event table and none is upcoming; "unknown" when it could not
 * say: `today` is not a real date, the report is not in the snapshot, or event rows could not be
 * read or placed.
 */
export function nextDatedEvent(
  snapshot: Snapshot,
  folder: string,
  today: string,
): NextEvent | "none" | "unknown" {
  const found = Object.entries(snapshot.workspace.runs).find(([, run]) => run.folder === folder);
  if (!found) return "unknown";
  const [routeKey, run] = found;
  const { rows, gaps } = buildCalendar(outputEntries(snapshot, run, routeKey), folder);
  const upcoming = upcomingCalendarRows(rows, today);
  if (upcoming === null) return "unknown";
  const first = upcoming[0];
  const date = first?.cells[0];
  const name = first?.cells[3];
  if (first && date && name)
    return {
      date,
      from: first.from,
      to: first.to,
      // A module code in the event's words is drawn as the module's name, never as the code.
      name: serviceText(name),
      status: serviceText(first.cells[4] ?? ""),
      withinRecordedPeriod: first.timingWithinRecordedPeriod,
      href: first.href,
      unplaced: gaps.length > 0,
    };
  return gaps.length > 0 ? "unknown" : "none";
}

export type NextEventState =
  | { status: "idle" | "loading" | "none" | "unknown" | "failed" }
  | { status: "found"; event: NextEvent };

/**
 * The next dated event, on or after `today`, of each report asked for with `want`, read once per folder and kept. The
 * shelf asks for a row's report when the row comes into view or opens, and for every row's when it
 * sorts by next event, so the sort and the cell read the same answer.
 */
export function useNextEvents(load: LoadSnapshot, today: string) {
  const [wanted, setWanted] = useState<ReadonlySet<string>>(new Set());
  const [states, setStates] = useState<ReadonlyMap<string, NextEventState>>(new Map());
  // Folders already answered, a failure included: a failed read is not asked again as more rows
  // scroll into view; it stays "Dates unavailable" for the life of this view.
  const answered = useRef(new Set<string>());
  useEffect(() => {
    let current = true;
    for (const folder of wanted) {
      if (answered.current.has(folder)) continue;
      void load(folder)
        .then((snapshot) => {
          const event = snapshot ? nextDatedEvent(snapshot, folder, today) : "unknown";
          return typeof event === "string"
            ? ({ status: event } as const)
            : ({ status: "found", event } as const);
        })
        .catch(() => ({ status: "failed" }) as const)
        .then((value) => {
          if (!current) return;
          answered.current.add(folder);
          setStates((previous) => new Map(previous).set(folder, value));
        });
    }
    return () => {
      current = false;
    };
  }, [wanted, load, today]);
  const want = useCallback((folder: string) => {
    setWanted((previous) => (previous.has(folder) ? previous : new Set(previous).add(folder)));
  }, []);
  const stateOf = (folder: string | undefined): NextEventState => {
    if (!folder || !wanted.has(folder)) return { status: "idle" };
    return states.get(folder) ?? { status: "loading" };
  };
  return { stateOf, want };
}

/**
 * Whether the element has come into view, kept once true. Where the browser cannot say, it stays
 * false and the row reads its dates when it is opened.
 */
export function useSeen(target: RefObject<Element | null>): boolean {
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const element = target.current;
    if (seen || !element || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver((entries) => {
      if (!entries.some(({ isIntersecting }) => isIntersecting)) return;
      observer.disconnect();
      setSeen(true);
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, [target, seen]);
  return seen;
}
