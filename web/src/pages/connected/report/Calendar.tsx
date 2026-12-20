import { SlideoutMenu } from "@/components/application/slideout-menus/slideout-menu";
import { Table as KitTable } from "@/components/application/table/table";
import { Button } from "@/components/base/buttons/button";
import { Fragment, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Missing } from "@/components/gap/Missing";
import { Expanding } from "@/components/kit/Expanding";
import { TRACE_HOST, TraceButton } from "@/pages/library/parts/TraceControl";
import { cx } from "@/utils/cx";
import { moduleName } from "../api";
import { withoutProseInstrumentCodes } from "../drawnNames";
import {
  type Block,
  containsReference,
  evidencePath,
  identifiesEachRow,
  type OutputEntry,
  readerText,
  type Table,
  UNIDENTIFIED_EVENT_ROWS,
  withoutEmailHeaders,
} from "../publishedReport";
import { EventAxis } from "../visuals/EventAxis";
import {
  EVENT_HEADERS,
  EVENT_LANES,
  eventDateLabel,
  eventRecords,
  recordedRange,
  type EventRecord,
} from "../visuals/EventLane";
import { publishedTables, word } from "../visuals/visualData";
import { Bento, GapNote, Tile, Well } from "./overview/Tile";
import {
  type CalendarRow,
  type EventLocation,
  type FoldedEvent,
  foldRows,
  recordedBy,
  recordingModules,
  withheldReason,
} from "./calendarRows";
import { PublishedSource } from "./PublishedTrace";

type UnplacedEvent = { href: string; cells: string[]; unreadable?: boolean };
type CalendarGap = EventLocation & {
  title: string;
  reason: string;
  unplaced?: UnplacedEvent[];
  /** The events are held back because of the analysis’s state, not because a row was unreadable. */
  withheld?: boolean;
};

const UNPLACED_REASON = "The recorded event name, status, date or precision could not be plotted.";
const UNREADABLE_REASON = "An event row could not be read.";
const UNREADABLE_ROW = "This row could not be read";

const EVENT_INLINE_PORTAL_HOSTS =
  "(?<![A-Za-z0-9.-])(?:[a-z0-9-]+\\.)*(?:creditsights\\.com|levfininsights\\.com|spglobal\\.com|moodys\\.com|fitchratings\\.com|fitchsolutions\\.com|bloomberg\\.com|rbccm\\.com|ny\\.matrix\\.ms\\.com|morganstanley\\.com|ubs\\.com|bnpparibas\\.com|marquee\\.gs\\.com|safelinks\\.protection\\.outlook\\.com)";
const EVENT_INLINE_BALANCED = String.raw`[^\s()>\]]*(?:\([^\s()]*(?:\([^\s()]*\)[^\s()]*)*\)[^\s()>\]]*)*`;
const EVENT_INLINE_URI = String.raw`(?:(?:https?:\/\/|www\.|mailto:\s*|blob:\s*)${EVENT_INLINE_BALANCED}|${EVENT_INLINE_PORTAL_HOSTS}(?::\d+)?(?:[/?#]${EVENT_INLINE_BALANCED})?(?![A-Za-z0-9-]))`;
const CITATION_LEAD_IN = "per|from|in|see|ref";
const NEWS_PACK_CLAUSE_DELIM = String.raw`[,;)\]]`;
const NEWS_PACK_TOKEN_RE = /(?<![A-Za-z0-9])(?:[a-z0-9]+_)?news_pack:(?:\s*[^\s,;|)\]]+)?/gi;
const NEWS_PACK_INLINE_SOURCE = String.raw`(?:[a-z0-9]+_)?news_pack:(?:\s*[A-Za-z0-9_-](?:[A-Za-z0-9._-]*[A-Za-z0-9_-])?)?`;
const NEWS_PACK_INLINE_RE = new RegExp(`^${NEWS_PACK_INLINE_SOURCE}$`, "i");
const NEWS_PACK_TRAILING_DOT_RE = new RegExp(String.raw`^\s*(?:${NEWS_PACK_CLAUSE_DELIM}|$)`);
const EVENT_INLINE_CITATION = new RegExp(
  String.raw`(?<![A-Za-z0-9])(?:${NEWS_PACK_INLINE_SOURCE}(?:\.(?=\s*${NEWS_PACK_CLAUSE_DELIM}))?|(?:[a-z0-9]+_)?(?:web-[0-9a-f]{6,}(?![A-Za-z0-9])|${EVENT_INLINE_URI}))`,
  "i",
);
const EVENT_INLINE_REFERENCE = new RegExp(
  String.raw`(?:(?<!\s)\s+(?:${CITATION_LEAD_IN})(?::\s*|\s+))?(?:${EVENT_INLINE_CITATION.source}|(?<![\w.-])(?:[\w.-]+\/)*[\w-]+(?:\.[\w-]+)*\.(?:pdf|docx?|pptx?|xlsx?|xlsm|csv|tsv|txt|md|jsonl?|html?|zip)\b(?:(?:\s*,\s*|\s+)(?:p\.|page)\s*\d+(?:[-–]\d+)?)?)`,
  "gi",
);
const UNSAFE_INLINE_SCHEME = /(?<![A-Za-z0-9])(?:javascript|vbscript|data):/i;
const EMPTY_BRACKET_RE = new RegExp(
  String.raw`\((?:(?:${CITATION_LEAD_IN})\b|[;,:\s])*\)|\[(?:(?:${CITATION_LEAD_IN})\b|[;,:\s])*\]`,
  "gi",
);

function hasBalancedDelimiters(text: string) {
  let parens = 0;
  let brackets = 0;
  for (const ch of text) {
    if (ch === "(") parens += 1;
    else if (ch === ")") parens -= 1;
    else if (ch === "[") brackets += 1;
    else if (ch === "]") brackets -= 1;
    if (parens < 0 || brackets < 0) return false;
  }
  return parens === 0 && brackets === 0;
}

function hasUnstrippedNewsPack(text: string) {
  return [...text.matchAll(NEWS_PACK_TOKEN_RE)].some((m) => {
    const token = m[0];
    if (!token.endsWith(".")) return !NEWS_PACK_INLINE_RE.test(token);
    const after = text.slice(m.index + token.length);
    const bare = NEWS_PACK_TRAILING_DOT_RE.test(after) ? token.slice(0, -1) : token;
    return !NEWS_PACK_INLINE_RE.test(bare);
  });
}

/** A reference in a status keeps the lane before it, so the lane still reads (`isHistoricalStatus`). */
function eventDisplay(cells: string[]) {
  return cells.map((value, index) => {
    const text = withoutEmailHeaders(value);
    if (text !== value && !text.trim()) return "See Evidence";
    const relevant =
      index === 6
        ? ((
            {
              Wall: "Maturity wall",
              Cost: "Cost-related event",
              Rating: "Rating-related event",
            } as Record<string, string>
          )[text] ?? text)
        : text;
    if (!containsReference(relevant)) {
      return readerText(index === 3 ? withoutProseInstrumentCodes(relevant) : relevant);
    }
    if (index === 4) {
      const lane = /^(Historical|Scheduled|Scenario|User reminder)(?: — |$)/.exec(text)?.[1];
      return lane ? `${lane} — See Evidence` : "See Evidence";
    }
    if (index === 3) {
      if (UNSAFE_INLINE_SCHEME.test(text) || hasUnstrippedNewsPack(text)) return "See Evidence";
      const name = text
        .replace(EVENT_INLINE_REFERENCE, "")
        .replace(EMPTY_BRACKET_RE, "")
        .replace(EMPTY_BRACKET_RE, "")
        .trim()
        .replace(/(?<![\s,;:(\[])[\s,;:(\[]+$/, "");
      return name && hasBalancedDelimiters(name) && !containsReference(name)
        ? readerText(withoutProseInstrumentCodes(name))
        : "See Evidence";
    }
    return "See Evidence";
  });
}

function readableCells(cells: unknown): cells is string[] {
  return (
    Array.isArray(cells) &&
    cells.length === EVENT_HEADERS.length &&
    cells.every((cell) => typeof cell === "string")
  );
}

/** As at 1778835: a table whose rows are not each identified is withheld as a whole. */
function unidentifiedReason(block: Table, placed: number) {
  if (!block.rows.every(({ cells }) => readableCells(cells))) {
    return "The event table could not be read.";
  }
  return placed === block.rows.length ? UNIDENTIFIED_EVENT_ROWS : UNPLACED_REASON;
}

function placeEvents(block: Table, entry: OutputEntry, folder: string, owner: string) {
  const readable = block.rows.flatMap(({ cells }, index) => (readableCells(cells) ? [index] : []));
  const events = eventRecords({
    line: block.line,
    headers: EVENT_HEADERS,
    rows: readable.map((index) => block.rows[index]?.cells ?? []),
  });
  if (!identifiesEachRow(block)) {
    return { rows: [], reason: unidentifiedReason(block, events.length), unplaced: [] };
  }
  const href = (index: number) =>
    evidencePath(folder, entry, block.rows[index]?.line ?? block.line);
  const placed = new Set(events.map(({ index }) => readable[index]));
  const rows: CalendarRow[] = events.flatMap(({ index, from, to }) => {
    const at = readable[index] ?? -1;
    const row = block.rows[at];
    if (!row) return [];
    const written = { status: row.cells[4] ?? "", source: row.cells[5] ?? "" };
    return [{ owner, href: href(at), cells: eventDisplay(row.cells), written, from, to }];
  });
  const unplaced: UnplacedEvent[] = block.rows.flatMap(({ cells }, index) => {
    if (placed.has(index)) return [];
    return readableCells(cells)
      ? [
          {
            href: href(index),
            cells: eventDisplay(cells),
          },
        ]
      : [{ href: href(index), cells: [], unreadable: true }];
  });
  const reason = [
    unplaced.some((event) => !event.unreadable) ? UNPLACED_REASON : "",
    unplaced.some((event) => event.unreadable) ? UNREADABLE_REASON : "",
  ]
    .filter(Boolean)
    .join(" ");
  return { rows, reason, unplaced };
}

function tableProblem(block: Table, blocks: Block[], readable: ReturnType<typeof publishedTables>) {
  if (blocks.filter((item) => item.type === "table" && item.line === block.line).length > 1) {
    return "The event table could not be read.";
  }
  if (block.headers.join("\0") === EVENT_HEADERS.join("\0")) return null;
  return readable.has(block.line) ? UNPLACED_REASON : "The event table could not be read.";
}

export function buildCalendar(entries: OutputEntry[], folder: string, pathway?: string | null) {
  const calendars = entries.map((entry) => entryCalendar(entry, folder, pathway));
  const read = (text: string) => readerText(text, pathway);
  const rows = calendars
    .flatMap(({ rows }) => rows)
    .map((row) => ({
      ...row,
      written: { status: read(row.written.status), source: read(row.written.source) },
    }));
  const gaps = calendars.flatMap(({ gaps }) => gaps);
  rows.sort((a, b) => a.from - b.from || a.to - b.to);
  return { rows, gaps, folder };
}

function entryCalendar(entry: OutputEntry, folder: string, pathway?: string | null) {
  const rows: CalendarRow[] = [];
  const gaps: CalendarGap[] = [];
  const { output, sections, selected } = entry;
  if (!selected || !output.events?.length || output.parseError) return { rows, gaps };
  const owner = [moduleName(output.module, pathway), output.state?.declared]
    .filter(Boolean)
    .join(" · ");
  const withheld = withheldReason(entry);
  const tables = publishedTables(sections);
  const blocks = sections.flatMap((section) => section.blocks);
  const seen = new Set<number>();
  for (const descriptor of output.events) {
    addCalendarEvent(descriptor, entry, folder, owner, withheld, tables, blocks, seen, rows, gaps);
  }
  return { rows, gaps };
}

function addCalendarEvent(
  descriptor: NonNullable<OutputEntry["output"]["events"]>[number],
  entry: OutputEntry,
  folder: string,
  owner: string,
  withheld: string,
  tables: ReturnType<typeof publishedTables>,
  blocks: Block[],
  seen: Set<number>,
  rows: CalendarRow[],
  gaps: CalendarGap[],
) {
  const title = word(descriptor.lane);
  if (!title || descriptor.table <= 0 || seen.has(descriptor.table)) return;
  const block = blocks.find((item) => item.type === "table" && item.line === descriptor.table);
  if (block?.type !== "table") return;
  const gap = word(descriptor.gap);
  // A stated gap is the module's own record: it stands even when the table holds no rows.
  if (!gap && !block.rows.length) return;
  seen.add(block.line);
  const href = evidencePath(folder, entry, block.line);
  // A stated gap is the module's own reason; withheld events are stated too, never left out.
  if (gap || withheld) {
    gaps.push({ owner, href, title, reason: gap || withheld, ...(gap ? {} : { withheld: true }) });
    return;
  }
  addPlacedEvents(block, entry, folder, owner, href, title, tables, blocks, rows, gaps);
}

function addPlacedEvents(
  block: Table,
  entry: OutputEntry,
  folder: string,
  owner: string,
  href: string,
  title: string,
  tables: ReturnType<typeof publishedTables>,
  blocks: Block[],
  rows: CalendarRow[],
  gaps: CalendarGap[],
) {
  const problem = tableProblem(block, blocks, tables);
  if (problem) {
    gaps.push({ owner, href, title, reason: problem });
    return;
  }
  const placed = placeEvents(block, entry, folder, owner);
  rows.push(...placed.rows);
  if (placed.reason) {
    const unplaced = placed.unplaced.length ? placed.unplaced : undefined;
    gaps.push({ owner, href, title, reason: placed.reason, unplaced });
  }
}

/** The as-of date as a timestamp, or null when it is not a real YYYY-MM-DD date. */
function asOfTimestamp(asOf: string | null | undefined) {
  if (!asOf || !/^\d{4}-\d{2}-\d{2}$/u.test(asOf)) return null;
  const timestamp = Date.parse(`${asOf}T00:00:00Z`);
  if (!Number.isFinite(timestamp) || new Date(timestamp).toISOString().slice(0, 10) !== asOf) {
    return null;
  }
  return timestamp;
}

export function upcomingCalendarRows(rows: CalendarRow[], asOf: string | null) {
  const timestamp = asOfTimestamp(asOf);
  if (timestamp === null) return null;
  return rows
    .filter(({ cells, to }) => !isHistoricalStatus(cells[4] ?? "") && to >= timestamp)
    .map((row) => ({
      ...row,
      timingWithinRecordedPeriod: row.from < timestamp && timestamp <= row.to,
    }));
}

function isHistoricalStatus(status: string) {
  return status === "Historical" || status.startsWith("Historical — ");
}

const ROUTINE_FILING_SIGNATURE =
  /\b(?:10-[KQ]|20-F|8-K)\b.*\bsignatures?\b|\bsignatures?\b.*\b(?:10-[KQ]|20-F|8-K)\b|\b(?:routine\s+)?(?:filing|10-[KQ])\s+signatures?\b|\badministrative\s+filing\b|\bsignature\s+page\b|\b(?:10-[KQ]|filing)\s+certifications?\b/iu;

function isRoutineFilingSignature(row: CalendarRow) {
  return (
    ROUTINE_FILING_SIGNATURE.test(row.cells[3] ?? "") ||
    ROUTINE_FILING_SIGNATURE.test(row.cells[6] ?? "")
  );
}

function statusLane(status: string | undefined) {
  if (!status) return undefined;
  return EVENT_LANES.find((lane) => status === lane || status.startsWith(`${lane} — `));
}

function EventSource({ href, name }: { href: string; name: string }) {
  return (
    <PublishedSource href={href} name={name} linkLabel={`Source for ${name}`}>
      View source
    </PublishedSource>
  );
}

/** The written date, status and source of each recording module's row, in that order. */
function writtenFields({ cells, written }: CalendarRow) {
  return [cells[0] ? eventDateLabel(cells[0]) : "", written.status, written.source];
}

/**
 * One trace control for a folded event. No single module's row heads it: the drawer says how many
 * modules recorded the event, shows what they all wrote once, and gives each module a link to its
 * own Evidence row with only what that module wrote differently.
 */
function FoldedSources({ rows, name }: { rows: CalendarRow[]; name: string }) {
  const [isOpen, setOpen] = useState(false);
  const modules = recordingModules(rows);
  const fields = rows.map(writtenFields);
  const shared = (at: number) => {
    const first = fields[0]?.[at] ?? "";
    return first !== "" && fields.every((field) => field[at] === first);
  };
  const close = () => {
    setOpen(false);
  };
  return (
    <>
      <TraceButton
        label={`Show sources for ${name}`}
        open={() => {
          setOpen(true);
        }}
      />
      <SlideoutMenu
        isOpen={isOpen}
        onOpenChange={setOpen}
        isDismissable
        aria-label={`Sources for ${name}`}
      >
        <SlideoutMenu.Header onClose={close}>
          <p className="pr-10 text-caption text-text-small-strong">
            {recordedBy(modules.map(({ owner }) => owner))}
          </p>
          <h2 className="pr-10 text-h4 text-balance wrap-anywhere text-text-primary">{name}</h2>
        </SlideoutMenu.Header>
        <SlideoutMenu.Content>
          <p className="flex flex-wrap gap-x-2 text-small text-text-small-strong">
            {(fields[0] ?? []).flatMap((value, at) =>
              shared(at)
                ? [
                    <span key={at} className="whitespace-nowrap">
                      {value}
                    </span>,
                  ]
                : [],
            )}
          </p>
          <ul className="grid gap-3">
            {modules.map(({ owner, rows: own }) => (
              <li key={owner} className="flex flex-col gap-1 border-t border-border-hairline pt-3">
                {own.map((row, k) => (
                  <Fragment key={row.href}>
                    <a
                      href={row.href}
                      onClick={close}
                      className="text-small font-medium text-pastel-blue-ink underline"
                    >
                      {own.length > 1
                        ? `Recorded by ${owner} (${String(k + 1)} of ${String(own.length)})`
                        : `Recorded by ${owner}`}
                    </a>
                    {writtenFields(row).map((value, at) =>
                      shared(at) || fields.every((field) => field[at] === "") ? null : (
                        <span key={at} className="text-small text-text-small-strong">
                          {value || <Missing />}
                        </span>
                      ),
                    )}
                  </Fragment>
                ))}
              </li>
            ))}
          </ul>
        </SlideoutMenu.Content>
      </SlideoutMenu>
    </>
  );
}

const TABLE_HEAD = ["Event", "Date", "Status", "Credit relevance", "Module", "Evidence trace"];
const CAPTION =
  "Events keep their recorded status (Historical or Scheduled) regardless of the run’s as-of date. Dates can be precise to the day, month, quarter or year.";

function focusRow(id: string) {
  const row = document.getElementById(id);
  if (!row) return;
  row.focus();
  if (typeof row.scrollIntoView === "function") row.scrollIntoView({ block: "nearest" });
}

/** At 800px and below each row stacks as a block of label and value pairs; nothing scrolls. */
const STACK = "max-[800px]:block";
const CELL = cx(
  "px-3 py-1.5 text-left align-top max-[800px]:justify-items-start max-[800px]:grid max-[800px]:grid-cols-[7.5rem_minmax(0,1fr)] max-[800px]:gap-x-3 max-[800px]:px-0 max-[800px]:py-1",
  "max-[800px]:before:text-caption max-[800px]:before:text-text-small-strong max-[800px]:before:content-[attr(data-label)]",
);

function DateCell({ cells, published }: { cells: string[]; published: (string | undefined)[] }) {
  return (
    <td data-label="Date" className={CELL}>
      <span className="min-w-0">
        <span className="cs-num font-mono whitespace-nowrap tabular-nums">
          {cells[0] ? eventDateLabel(cells[0]) : "–"}
        </span>{" "}
        <span className="text-text-small-strong">{cells[1]}</span>
        <span className="text-caption text-text-small-strong">
          {" · Published "}
          {published.map((date, index) => (
            <span key={date ?? ""}>
              {index > 0 && ", "}
              <span className={date && /^\d/.test(date) ? "cs-num whitespace-nowrap" : undefined}>
                {date ? eventDateLabel(date) : "–"}
              </span>
            </span>
          ))}
        </span>
      </span>
    </td>
  );
}

function RecordedBy({ owners }: { owners: string[] }) {
  const [only] = owners;
  if (owners.length <= 1) return <span className="min-w-0">{only || <Missing />}</span>;
  return (
    <span className="min-w-0">
      <span title={owners.join(", ")}>{recordedBy(owners)}</span>
      <span className="sr-only">{`: ${owners.join(", ")}`}</span>
    </span>
  );
}

const PAGE_SIZE = 25;

function EventsTable({
  events,
  rowId,
  offset = 0,
}: {
  events: FoldedEvent<CalendarRow>[];
  rowId: (index: number) => string;
  offset?: number;
}) {
  return (
    <table className={cx("w-full border-collapse text-small", STACK)}>
      <caption className="sr-only">Published events</caption>
      <thead className="max-[800px]:sr-only">
        <tr className="border-b-2 border-border-hairline">
          {TABLE_HEAD.map((heading) => (
            <th
              key={heading}
              scope="col"
              className="sticky top-[var(--cs-topbar-h)] z-10 bg-[var(--cs-surface-muted)] px-3 py-2 text-left font-medium whitespace-nowrap text-text-small-strong"
            >
              {heading}
            </th>
          ))}
        </tr>
      </thead>
      <tbody className={STACK}>
        {events.map(({ rows }, index) => {
          const rowIndex = offset + index;
          const cells = rows[0]?.cells ?? [];
          const status = cells[4];
          const relevance = cells[6];
          return (
            <tr
              key={rowIndex}
              id={rowId(rowIndex)}
              data-trace-item={rows.length === 1 || undefined}
              tabIndex={-1}
              className="group/trace relative border-b border-border-hairline outline-hidden focus:ring-2 focus:ring-focus focus:ring-inset max-[800px]:block max-[800px]:px-3 max-[800px]:py-3"
            >
              <th
                scope="row"
                data-label="Event"
                className={cx(CELL, "font-medium max-[800px]:text-body")}
              >
                {eventName(cells)}
              </th>
              <DateCell cells={cells} published={[...new Set(rows.map((row) => row.cells[2]))]} />
              <td data-label="Status" className={CELL}>
                {status ? (
                  <span className="cs-cal-status" data-lane={statusLane(status)}>
                    {status}
                  </span>
                ) : (
                  <Missing />
                )}
              </td>
              <td data-label="Credit relevance" className={CELL}>
                {relevance ? <span className="cs-cal-kind">{relevance}</span> : <Missing />}
              </td>
              <td data-label="Module" className={CELL}>
                <RecordedBy owners={recordingModules(rows).map(({ owner }) => owner)} />
              </td>
              <td data-label="Evidence trace" className={CELL}>
                {rows.length > 1 ? (
                  <FoldedSources rows={rows} name={eventName(cells)} />
                ) : (
                  rows[0] && (
                    <EventSource
                      href={rows[0].href}
                      name={`${eventName(cells)} · ${rows[0].owner}`}
                    />
                  )
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function eventName(cells: string[]) {
  return cells[3] ?? "event";
}

function axisReading(events: EventRecord[], total: number) {
  const words = recordedRange(events);
  const count = total === 1 ? "1 dated event" : `${String(total)} dated events`;
  return words ? `${count}, ${words.first} to ${words.last}` : count;
}

/** From this viewport width up the table behind the axis starts open; on a phone it starts closed. */
const WIDE_QUERY = "(min-width: 641px)";

function useEventTableOpen() {
  const [open, setOpen] = useState(
    () => typeof window.matchMedia !== "function" || window.matchMedia(WIDE_QUERY).matches,
  );
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const query = window.matchMedia(WIDE_QUERY);
    const read = () => {
      setOpen(query.matches);
    };
    read();
    query.addEventListener("change", read);
    return () => {
      query.removeEventListener("change", read);
    };
  }, []);
  return [open, setOpen] as const;
}

function CalendarFigure({
  folded,
  asOf,
}: {
  folded: FoldedEvent<CalendarRow>[];
  asOf: string | null | undefined;
}) {
  const prefix = useId();
  const [tableOpen, setTableOpen] = useEventTableOpen();
  const pendingFocus = useRef<number | null>(null);
  const [pageState, setPageState] = useState({ count: folded.length, page: 0 });
  const totalPages = Math.max(1, Math.ceil(folded.length / PAGE_SIZE));
  const safePage = pageState.count === folded.length ? Math.min(pageState.page, totalPages - 1) : 0;
  const start = safePage * PAGE_SIZE;
  const pageEvents = folded.slice(start, start + PAGE_SIZE);
  const end = start + pageEvents.length;
  const rowId = (index: number) => `${prefix}-row-${String(index)}`;
  const events = eventRecords({
    line: 0,
    headers: EVENT_HEADERS,
    rows: folded.map(({ rows }) => rows[0]?.cells ?? []),
  });
  const time = asOfTimestamp(asOf);
  const ordered = [...events].sort((a, b) => a.from - b.from || a.to - b.to);

  useLayoutEffect(() => {
    const index = pendingFocus.current;
    if (!tableOpen || index === null || Math.floor(index / PAGE_SIZE) !== safePage) return;
    pendingFocus.current = null;
    focusRow(`${prefix}-row-${String(index)}`);
  }, [prefix, safePage, tableOpen]);

  return (
    <>
      <Tile span={12} label="Dated events" title="Dated events">
        <p className="text-caption text-text-small-strong">{axisReading(ordered, events.length)}</p>
        <figure aria-label="Published events" className="grid min-w-0 gap-3">
          <EventAxis
            events={events}
            asOf={time === null || !asOf ? null : { time, text: asOf }}
            rowId={rowId}
            onSelect={(index) => {
              const targetPage = Math.floor(index / PAGE_SIZE);
              if (tableOpen && targetPage === safePage) {
                focusRow(`${prefix}-row-${String(index)}`);
                return;
              }
              pendingFocus.current = index;
              setTableOpen(true);
              if (targetPage !== safePage) {
                setPageState({ count: folded.length, page: targetPage });
              }
            }}
          />
          <figcaption className="max-w-[68ch] text-caption text-text-small-strong">
            {CAPTION}
          </figcaption>
        </figure>
      </Tile>
      <Tile span={12} label="Event list" title="Every event, in date order">
        <Expanding
          summary="Table of events"
          open={tableOpen}
          onOpenChange={setTableOpen}
          triggerClassName="mb-2 min-h-8 w-full max-[480px]:min-h-11"
        >
          <EventsTable events={pageEvents} rowId={rowId} offset={start} />
          {folded.length > PAGE_SIZE && (
            <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-border-hairline pt-3">
              <span
                aria-live="polite"
                className="mr-auto text-small text-text-small-strong tabular-nums"
              >
                {`Showing ${String(start + 1)}–${String(end)} of ${String(folded.length)} events`}
              </span>
              <Button
                size="sm"
                color="secondary"
                isDisabled={safePage === 0}
                onPress={() => {
                  setPageState({ count: folded.length, page: Math.max(0, safePage - 1) });
                }}
              >
                Previous
              </Button>
              <Button
                size="sm"
                color="secondary"
                isDisabled={end >= folded.length}
                onPress={() => {
                  setPageState({
                    count: folded.length,
                    page: Math.min(totalPages - 1, safePage + 1),
                  });
                }}
              >
                Next
              </Button>
            </div>
          )}
        </Expanding>
      </Tile>
    </>
  );
}

function UnplacedTable({ owner, events }: { owner: string; events: UnplacedEvent[] }) {
  const shown = (text: string | undefined) => text || "Not recorded";
  return (
    <KitTable aria-label="Events not placed on the calendar" size="sm">
      <KitTable.Header>
        <KitTable.Head id="event" isRowHeader label="Event" />
        <KitTable.Head id="date" label="Recorded date" />
        <KitTable.Head id="precision" label="Date precision" />
        <KitTable.Head id="published" label="Published" />
        <KitTable.Head id="status" label="Status" />
        <KitTable.Head id="relevance" label="Credit relevance" />
        <KitTable.Head id="evidence" label="Evidence" />
      </KitTable.Header>
      <KitTable.Body items={events.map((event, index) => ({ ...event, id: String(index) }))}>
        {({ id, href, cells, unreadable }) => {
          const name = unreadable ? UNREADABLE_ROW : shown(cells[3]);
          const values = unreadable
            ? ["", "", "", "", ""]
            : [0, 1, 2, 4, 6].map((at) => {
                const written = shown(cells[at]);
                // The recorded and published dates are drawn as the placed rows draw them.
                return (at === 0 || at === 2) && cells[at]?.trim()
                  ? eventDateLabel(written)
                  : written;
              });
          return (
            <KitTable.Row id={id} data-trace-item>
              <KitTable.Cell>{name}</KitTable.Cell>
              {values.map((value, at) => (
                <KitTable.Cell
                  key={at}
                  className={
                    at === 0 || at === 2
                      ? cx("cs-num tabular-nums", /^\d/.test(value) && "whitespace-nowrap")
                      : undefined
                  }
                >
                  {value}
                </KitTable.Cell>
              ))}
              <KitTable.Cell>
                <EventSource href={href} name={`${name} · ${owner}`} />
              </KitTable.Cell>
            </KitTable.Row>
          );
        }}
      </KitTable.Body>
    </KitTable>
  );
}

function GapTile({ gap }: { gap: CalendarGap }) {
  const { owner, href, title, reason, unplaced } = gap;
  return (
    <Tile
      span={12}
      label={title}
      tone="gap"
      className={TRACE_HOST}
      traceItem={!unplaced || undefined}
    >
      <Well className="grid gap-3 bg-surface-card p-4">
        <h3 className="text-h4 font-medium text-text-primary">{title}</h3>
        <p className="text-small text-text-small-strong">{owner}</p>
        <GapNote>
          <span role="note">
            {containsReference(reason)
              ? "An event gap is recorded in Evidence."
              : readerText(reason)}
          </span>
        </GapNote>
        {unplaced ? (
          <UnplacedTable owner={owner} events={unplaced} />
        ) : (
          <EventSource href={href} name={title} />
        )}
      </Well>
    </Tile>
  );
}

function emptySentence(calendar: Pick<ReturnType<typeof buildCalendar>, "gaps">) {
  if (calendar.gaps.some(({ unplaced }) => unplaced?.some((event) => !event.unreadable))) {
    return "No published events could be plotted. See the events and recorded gaps below.";
  }
  return calendar.gaps.length
    ? "No events could be plotted. See the recorded gaps below."
    : "No dated events were published for this run.";
}

export function ReportCalendar({
  entries,
  folder,
  pathway,
  asOf,
  initialHidden = false,
  onHiddenChange,
}: {
  entries: OutputEntry[];
  folder: string;
  pathway?: string | null;
  asOf?: string | null;
  initialHidden?: boolean;
  onHiddenChange?: (hidden: boolean) => void;
}) {
  const calendar = useMemo(
    () => buildCalendar(entries, folder, pathway),
    [entries, folder, pathway],
  );
  return (
    <Calendar
      calendar={calendar}
      asOf={asOf}
      initialHidden={initialHidden}
      onHiddenChange={onHiddenChange}
    />
  );
}

export function Calendar({
  calendar,
  asOf,
  initialHidden = false,
  onHiddenChange,
}: {
  calendar: Omit<ReturnType<typeof buildCalendar>, "folder"> & { folder?: string };
  asOf?: string | null;
  /** The filter's state when the tab opens; the open report keeps it while the tab is away. */
  initialHidden?: boolean;
  onHiddenChange?: (hidden: boolean) => void;
}) {
  const [prevInitialHidden, setPrevInitialHidden] = useState(initialHidden);
  const [hideRoutineSignatures, setHideRoutineSignatures] = useState(initialHidden);
  if (prevInitialHidden !== initialHidden) {
    setPrevInitialHidden(initialHidden);
    setHideRoutineSignatures(initialHidden);
  }
  const visibleRows = hideRoutineSignatures
    ? calendar.rows.filter((row) => !isRoutineFilingSignature(row))
    : calendar.rows;
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h2 className="font-display text-h3 text-text-primary">Issuer calendar</h2>
        <div className="flex flex-wrap items-center gap-4">
          {calendar.rows.length > 0 && (
            <label className="inline-flex min-h-8 cursor-pointer items-center gap-2 rounded-ds-sm px-1 text-small text-text-small-strong select-none">
              <input
                type="checkbox"
                checked={hideRoutineSignatures}
                onChange={(event) => {
                  const { checked } = event.currentTarget;
                  onHiddenChange?.(checked);
                  setHideRoutineSignatures(checked);
                }}
                className="size-4 rounded-ds-xs border border-border-control accent-[var(--cs-accent)]"
              />
              <span>Hide routine filing signatures</span>
            </label>
          )}
          <a
            href="#overview"
            className="inline-flex min-h-8 items-center rounded-ds-sm text-small text-text-link underline underline-offset-4 focus-visible:ring-2 focus-visible:ring-focus max-[480px]:min-h-11"
          >
            Overview
          </a>
        </div>
      </div>
      <Bento>
        {visibleRows.length ? (
          <CalendarFigure folded={foldRows(visibleRows)} asOf={asOf} />
        ) : calendar.rows.length ? (
          <Tile span={12} label="Dated events" title="Dated events">
            <p role="status" className="text-small text-text-small-strong">
              All dated events are hidden by the routine filing signatures filter.
            </p>
          </Tile>
        ) : (
          <Tile span={12} label="Dated events" tone="gap">
            <GapNote>{emptySentence(calendar)}</GapNote>
          </Tile>
        )}
        {calendar.gaps.map((gap) => (
          <GapTile key={gap.href} gap={gap} />
        ))}
      </Bento>
    </>
  );
}
