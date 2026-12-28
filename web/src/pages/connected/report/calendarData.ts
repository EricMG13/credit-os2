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
import { EVENT_HEADERS, eventRecords } from "../visuals/eventRecords";
import { publishedTables, word } from "../visuals/visualData";
import { type CalendarRow, type EventLocation, withheldReason } from "./calendarRows";

type UnplacedEvent = { href: string; cells: string[]; unreadable?: boolean };
export type CalendarGap = EventLocation & {
  title: string;
  reason: string;
  unplaced?: UnplacedEvent[];
  /** The events are held back because of the analysis’s state, not because a row was unreadable. */
  withheld?: boolean;
};

const UNPLACED_REASON = "The recorded event name, status, date or precision could not be plotted.";
const UNREADABLE_REASON = "An event row could not be read.";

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
export function asOfTimestamp(asOf: string | null | undefined) {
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
