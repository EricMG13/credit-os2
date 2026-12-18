import type { OutputEntry } from "../../publishedReport";
import { IN_EVIDENCE, namesSource, safeText } from "./kit/reader";
import { allTables, tableWith } from "./kit/tables";
import { uniqueColumnOf } from "./read";

/** The mark a row's state is drawn with; `other` is any word the page does not know, drawn neutral. */
export type ReadinessMark = "ready" | "limited" | "conditional" | "blocked" | "other";

export const MARKS: readonly ReadinessMark[] = [
  "ready",
  "limited",
  "conditional",
  "blocked",
  "other",
];

type Word = { word: string; mark: ReadinessMark };

/**
 * The states the handoff contract writes, and the library's words for them. "Not ready" stays "Not
 * ready" and "Blocked" stays "Blocked": both are drawn with the same slash mark, neither is renamed.
 */
const KNOWN: Record<string, Word> = {
  READY: { word: "Ready", mark: "ready" },
  READY_WITH_LIMITATIONS: { word: "Ready with limitations", mark: "limited" },
  READY_WITH_LIMITATION: { word: "Ready with limitations", mark: "limited" },
  CONDITIONAL: { word: "Conditional", mark: "conditional" },
  BLOCKED: { word: "Blocked", mark: "blocked" },
  NOT_READY: { word: "Not ready", mark: "blocked" },
};

/** A readiness cell as the handoff wrote it; a word the page does not know is drawn as written. */
export function readinessWord(cell: string | undefined): Word {
  const text = (cell ?? "").replaceAll("*", "").trim();
  const key = text.toUpperCase().replace(/[\s-]+/g, "_");
  const known = Object.hasOwn(KNOWN, key) ? KNOWN[key] : undefined;
  if (known) return known;
  return { word: safeText(text) || "Not read", mark: "other" };
}

const REASON_IN_EVIDENCE = "Reason is in Evidence.";
const NO_LIMITATION = "This page could not read a limitation for this area.";

export type ReadinessRow = {
  area: string;
  /** The state as written. */
  word: string;
  mark: ReadinessMark;
  /** The free-text limitation in words; the Evidence pointer where it names a source. */
  reason: string;
  /** The command's own hold words (without its syntax), or null when the table holds nothing back. */
  hold: string | null;
  line: number;
};

const readable = (text: string, fallback: string) => safeText(text) || fallback;

const GATE_SHAPES = [
  {
    field: "Gate field",
    context: "Resolved input",
    verdict: "Readiness boundary",
    row: "Objective and profile",
  },
  {
    field: "Required field",
    context: "Readiness effect",
    verdict: "Entry value or resolution",
    row: "Overall source determination",
  },
] as const;
const OVERALL_STATE =
  /^\s*`?(READY[\s_-]+WITH[\s_-]+LIMITATIONS?|NOT[\s_-]+READY|CONDITIONAL|BLOCKED|READY)`?(?:\s+|(?=[:–—.,;])|$)(.*)$/i;

/** The objective-level verdict in CP-0's gate; other readiness tables retain their own scope. */
export function overallReadiness(entry: OutputEntry) {
  const found = allTables(entry).flatMap(({ heading, table }) => {
    if (heading.trim().toLowerCase() !== "t1 input gate") return [];
    return GATE_SHAPES.filter(
      ({ field, verdict }) => table.headers.includes(field) && table.headers.includes(verdict),
    ).map((shape) => ({ table, shape }));
  });
  const [one] = found;
  if (found.length !== 1 || !one) return null;
  const { table, shape } = one;
  const field = uniqueColumnOf(table, shape.field);
  const input = uniqueColumnOf(table, shape.context);
  const boundary = uniqueColumnOf(table, shape.verdict);
  if (field < 0 || boundary < 0) return null;
  const rows = table.rows.filter((row) => row.cells[field]?.trim() === shape.row);
  const [row] = rows;
  if (rows.length !== 1 || !row) return null;
  const raw = row.cells[boundary] ?? "";
  const match = OVERALL_STATE.exec(raw);
  const [, status = "", explanation = ""] = match ?? [];
  if (!match) return null;
  const state = readinessWord(status);
  const context = safeText(explanation);
  const writtenSeparator = /^([:–—]|-(?=\s|$)|[.,;])\s*/.exec(context);
  const words = context.slice(writtenSeparator?.[0].length ?? 0);
  const written = writtenSeparator?.[1];
  const separator = written && !/[.,;]/.test(written) ? written : "—";
  const boundaryText = words
    ? `${state.word}${separator === ":" ? ": " : ` ${separator} `}${words}`
    : state.word;
  return {
    line: row.line,
    word: state.word,
    mark: state.mark,
    context: words,
    headers: input < 0 ? [shape.field, shape.verdict] : [shape.field, shape.context, shape.verdict],
    cells:
      input < 0
        ? [shape.row, boundaryText]
        : [shape.row, safeText(row.cells[input] ?? ""), boundaryText],
  };
}

/**
 * The handoff's two shapes of readiness table. `Area | Readiness | Key limitation` is the contract's;
 * `Consumer | Readiness | … | Bounded limitations carried | Command` is what a real run wrote
 * (TransDigm, retained reviews). The earlier real run named its consumer column `Canonical consumer`
 * and its free-text column `Evidence demand and available support`.
 */
const SHAPES = [
  { area: "Area", state: "Readiness", reason: "Key limitation" },
  { area: "Consumer", state: "Readiness", reason: "Bounded limitations carried" },
  {
    area: "Canonical consumer",
    state: "Readiness",
    reason: "Evidence demand and available support",
  },
  {
    area: "Analytical capability",
    state: "Source readiness",
    reason: "Restricted decision or remaining requirement",
  },
] as const;

function readinessTable(entry: OutputEntry) {
  for (const shape of SHAPES) {
    const table = tableWith(entry, [shape.area, shape.state, shape.reason]);
    if (table) return { table, ...shape };
  }
  return null;
}

const HOLD = /\bDO NOT RUN\b/i;
const CONNECTIVE = /^(?:until|pending|unless|while|awaiting|after|when)\b/i;

/**
 * What the command column holds back, in its own words: the cell with the command token taken out
 * ("DO NOT RUN until a prior deliverable is supplied" gives "On hold until a prior deliverable is
 * supplied"); "On hold" alone when nothing else is said. A cell that does not say DO NOT RUN holds nothing.
 */
function holdOf(command: string | undefined) {
  if (!command || !HOLD.test(command)) return null;
  const said = safeText(command.replace(HOLD, "").replace(/^[\s:;,.\u2013\u2014-]+/, ""));
  if (!said || said === IN_EVIDENCE) return "On hold";
  return CONNECTIVE.test(said) ? `On hold ${said}` : `On hold: ${said}`;
}

/** The readiness table as rows, or why there is nothing to draw. */
export function sourceReadiness(entry: OutputEntry) {
  const found = readinessTable(entry);
  if (!found || found.table.rows.length === 0) return null;
  const { table } = found;
  const area = uniqueColumnOf(table, found.area);
  const readiness = uniqueColumnOf(table, found.state);
  const limitation = uniqueColumnOf(table, found.reason);
  const command = uniqueColumnOf(table, "Command");
  if (area < 0 || readiness < 0 || limitation < 0) return null;
  const rows = table.rows.map((row): ReadinessRow => {
    const text = row.cells[limitation] ?? "";
    return {
      area: readable(row.cells[area] ?? "", IN_EVIDENCE),
      ...readinessWord(row.cells[readiness]),
      reason: namesSource(text) ? REASON_IN_EVIDENCE : readable(text, NO_LIMITATION),
      hold: holdOf(row.cells[command]),
      line: row.line,
    };
  });
  return { line: table.line, reasonHeader: found.reason, rows };
}

/** Only CP-0's evidence trace supplies evidence and conflicts for this slot. */
export function readinessEvidence(entry: OutputEntry) {
  const headers = ["Material conclusion and lineage", "Exact evidence or located content"];
  const found = allTables(entry).filter(
    ({ heading, table }) =>
      heading.trim().toLowerCase() === "t6 evidence trace" &&
      headers.every((header) => table.headers.includes(header)),
  );
  const [one] = found;
  if (found.length !== 1 || !one?.table.rows.length) return null;
  const columns = headers.map((header) => uniqueColumnOf(one.table, header));
  if (columns.some((column) => column < 0)) return null;
  return {
    line: one.table.line,
    headers: ["Finding", "Evidence located"],
    rows: one.table.rows.map(({ line, cells }) => ({
      line,
      cells: columns.map((column) => safeText(cells[column] ?? "")),
    })),
    type: "table" as const,
  };
}
