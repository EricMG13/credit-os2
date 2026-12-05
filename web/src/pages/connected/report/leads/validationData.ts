import { readParagraph, type OutputEntry, type Row, type Table } from "../../publishedReport";
import { bottomLine } from "../overview/read";
import { readCell } from "./kit/numbers";
import { IN_EVIDENCE, reasonText, safeText as readerSafe } from "./kit/reader";
import { allTables, rowLabelled } from "./kit/tables";
import { mapOf } from "./read";

/** A handoff's words for a working page; null when they name a source (the trace control has it). */
function safeText(text: string): string | null {
  const words = readerSafe(text);
  return text.trim() === "" || words === IN_EVIDENCE ? null : words;
}

/** One cell as a lead may draw it: words, the handoff's stated gap, a source citation, or nothing. */
export type Said =
  | { kind: "text"; text: string }
  | { kind: "gap"; reason: string; status?: string }
  | { kind: "evidence" }
  | { kind: "empty" };

export function said(cell: string | undefined): Said {
  const text = (cell ?? "").trim();
  if (text === "") return { kind: "empty" };
  const reading = readCell(text);
  if (reading.kind === "gap") {
    const status = reading.text.slice(0, reading.text.indexOf(":"));
    const reason = reasonText(reading.reason);
    return status === "Not supplied" ? { kind: "gap", reason } : { kind: "gap", reason, status };
  }
  const words = readerSafe(text);
  if (words === "") return { kind: "empty" };
  return words === IN_EVIDENCE ? { kind: "evidence" } : { kind: "text", text: words };
}

/** The words of a `Said` as a table view writes them. */
export function saidText(value: Said): string {
  if (value.kind === "text") return value.text;
  if (value.kind === "gap") {
    const status = value.status ?? "Not supplied";
    return value.reason ? `${status}: ${value.reason}` : status;
  }
  return value.kind === "evidence" ? IN_EVIDENCE : "";
}

export type Located = { state: "found"; table: Table } | { state: "absent" | "duplicate" };

/** The one table of the entry carrying all these headers, or why there is none. Never by heading. */
export function locate(entry: OutputEntry, headers: readonly string[]): Located {
  const found = allTables(entry).filter(({ table }) =>
    headers.every((name) => table.headers.includes(name)),
  );
  const [only] = found;
  if (found.length > 1) return { state: "duplicate" };
  return only ? { state: "found", table: only.table } : { state: "absent" };
}

export const cellAt = (table: Table, row: Row, header: string) =>
  row.cells[table.headers.indexOf(header)];

// ---------------------------------------------------------------------------------------------
// Severity

export type Severity = {
  /** The word as the handoff wrote it (Critical, Material and Minor in their one spelling). */
  word: string;
  /** Critical, Material or Minor (or in capitals), before a ";"; any other word is drawn as written with a neutral mark. */
  known: boolean;
  /** Which of the three, for the mark. */
  level: (typeof KNOWN_SEVERITY)[number] | null;
  stated: boolean;
};

const KNOWN_SEVERITY = ["Critical", "Material", "Minor"] as const;

function severityOf(cell: string | undefined): Severity {
  const value = said(cell);
  if (value.kind !== "text")
    return { word: "Severity not stated", known: false, level: null, stated: false };
  // The word as written ("CRITICAL; Open"); only its first part picks the mark, as the module
  // spells it: Critical, or CRITICAL in capitals; any other spelling stays neutral.
  const first = value.text.split(";")[0]?.trim();
  const known = KNOWN_SEVERITY.find((word) => word === first || word.toUpperCase() === first);
  return { word: value.text, known: known !== undefined, level: known ?? null, stated: true };
}

// ---------------------------------------------------------------------------------------------
// The two issue registers

export type Issue = {
  kind: "gap" | "contradiction" | "disposition";
  severity: Severity;
  line: number;
  /** What the issue is: the gap's or the contradiction's own cell. */
  text: Said;
  /** Why it matters (gaps) or the rationale (contradictions). */
  why: Said;
  /** Gaps register only. */
  action: Said | null;
  affected: string[] | "evidence" | null;
};

type Register =
  | { state: "rows"; issues: Issue[]; line: number }
  | { state: "none"; reason: string | null; line: number }
  | { state: "unreadable"; line: number }
  | { state: "absent" | "duplicate" };

/** Dispositions the legacy mixed register states separately from its integrity exceptions. */
const PRESERVED_DISPOSITION =
  /^(?:preserved\b|existing decision restrictions preserved\b|review boundary\b)/i;

/** The headings a register is written under, and the column each part of an issue is read from. */
type Spec = {
  headers: string[];
  text: string;
  why: string;
  severity: string;
  action?: string;
  affected?: string;
  /** The affected cell is one phrase of the module's, drawn whole (not a list split at commas). */
  affectedWhole?: boolean;
};

/** The gaps register as the method's contract names it, then as the module writes it in a run. */
const GAP_SPECS: Spec[] = [
  {
    headers: ["Gap", "Why it matters", "Affected modules", "Severity", "Action"],
    text: "Gap",
    why: "Why it matters",
    severity: "Severity",
    action: "Action",
    affected: "Affected modules",
  },
  {
    headers: [
      "ID",
      "Severity or disposition",
      "Affected conclusion or decision",
      "What remains unresolved and why it matters",
      "Required correction or evidence",
    ],
    text: "Affected conclusion or decision",
    why: "What remains unresolved and why it matters",
    severity: "Severity or disposition",
    action: "Required correction or evidence",
    affected: "Affected conclusion or decision",
    affectedWhole: true,
  },
];
const CONTRADICTION_SPECS: Spec[] = [
  {
    headers: ["Contradiction", "Claims", "Nature", "Severity", "Rationale"],
    text: "Contradiction",
    why: "Rationale",
    severity: "Severity",
  },
];

const NOTHING = /^(?:none|—|-|–)$/i;

/** The handoff's own empty row: first cell `None`, every other cell `None`, a dash, a gap or empty. */
function noneRow(row: Row) {
  const [first = "", ...rest] = row.cells;
  return (
    first.trim().toLowerCase() === "none" &&
    rest.every((cell) => ["gap", "empty"].includes(said(cell).kind) || NOTHING.test(cell.trim()))
  );
}

const reasonOf = (row: Row) => {
  const gap = row.cells.map(said).find((cell) => cell.kind === "gap");
  return gap?.kind === "gap" ? gap.reason : null;
};

function affectedOf(cell: string | undefined, whole = false): Issue["affected"] {
  const text = (cell ?? "").trim();
  if (text === "" || readCell(text).kind === "gap") return null;
  const words = readerSafe(text);
  if (words === IN_EVIDENCE) return "evidence";
  if (!words) return null;
  if (whole) return [words];
  return words
    .split(/[,;]/)
    .map((part) => part.trim())
    .filter(Boolean);
}

function readRegister(entry: OutputEntry, specs: Spec[], kind: "gap" | "contradiction"): Register {
  const matching = allTables(entry).flatMap(({ table }) => {
    const spec = specs.find(({ headers }) => headers.every((name) => table.headers.includes(name)));
    return spec ? [{ spec, table }] : [];
  });
  if (matching.length > 1) return { state: "duplicate" };
  const [only] = matching;
  if (!only) return { state: "absent" };
  const { spec, table } = only;
  const rows = table.rows.filter((row) => !noneRow(row));
  const [none] = table.rows.filter(noneRow);
  if (rows.length === 0)
    return none
      ? { state: "none", reason: reasonOf(none), line: none.line }
      : { state: "unreadable", line: table.line };
  return {
    state: "rows",
    line: table.line,
    issues: rows.map((row) => {
      const severity = severityOf(cellAt(table, row, spec.severity));
      return {
        kind:
          spec.severity === "Severity or disposition" && PRESERVED_DISPOSITION.test(severity.word)
            ? "disposition"
            : kind,
        severity,
        line: row.line,
        text: said(cellAt(table, row, spec.text)),
        why: said(cellAt(table, row, spec.why)),
        action: spec.action ? said(cellAt(table, row, spec.action)) : null,
        affected: spec.affected
          ? affectedOf(cellAt(table, row, spec.affected), spec.affectedWhole)
          : null,
      };
    }),
  };
}

type Group = { severity: Severity; issues: Issue[] };

export type Issues = {
  gaps: Register;
  contradictions: Register;
  /**
   * One group per severity word as written, in the order each word first appears in the handoff
   * (the register that comes first in the handoff first, then its rows in order); the issues of a
   * group are its rows. No ranking of our own, and no count is drawn from these.
   */
  groups: Group[];
  total: number;
  /** The module wrote its map of support and contradiction (drawn on the page), whatever registers it wrote. */
  mapped: boolean;
  /** The reasons stated by a synthetic `Item | Value` register placeholder, when there is one. */
  placeholders: RegisterGap[];
};

type RegisterGap = { line: number; reason: string };

/** Placeholder registers state a gap. They do not enumerate issues or supply a count. */
function registerGaps(entry: OutputEntry) {
  const reasons = allTables(entry).flatMap(({ heading, table }) => {
    const [row] = table.rows;
    const [label, value] = table.headers;
    if (table.headers.length !== 2 || label !== "Item" || value !== "Value") return [];
    if (!/register/i.test(heading) || table.rows.length !== 1 || !row) return [];
    const stated = said(row.cells[1]);
    return stated.kind === "gap" ? [{ line: row.line, reason: stated.reason }] : [];
  });
  const first = new Map<string, RegisterGap>();
  for (const gap of reasons) {
    if (!first.has(gap.reason)) first.set(gap.reason, gap);
  }
  return [...first.values()];
}

export const SUPPORT_MAP = "support and contradiction";

const lineOf = (register: Register) => ("line" in register ? register.line : Infinity);

export function gapRegister(entry: OutputEntry) {
  return { gaps: readRegister(entry, GAP_SPECS, "gap"), placeholders: registerGaps(entry) };
}

export function issues(entry: OutputEntry): Issues {
  const { gaps, placeholders } = gapRegister(entry);
  const contradictions = readRegister(entry, CONTRADICTION_SPECS, "contradiction");
  // The handoff's own order: the register written first comes first, then each severity word where
  // it first appears. No ranking of our own.
  const listed = [gaps, contradictions]
    .sort((a, b) => Number(lineOf(a) > lineOf(b)) - Number(lineOf(a) < lineOf(b)))
    .flatMap((register) => (register.state === "rows" ? register.issues : []));
  const words = new Map<string, Group>();
  for (const issue of listed) {
    const key = issue.severity.word;
    const group = words.get(key) ?? { severity: issue.severity, issues: [] };
    group.issues.push(issue);
    words.set(key, group);
  }
  return {
    gaps,
    contradictions,
    groups: [...words.values()],
    total: listed.length,
    mapped: mapOf(entry, SUPPORT_MAP).state !== "absent",
    placeholders,
  };
}

// ---------------------------------------------------------------------------------------------
// Clearance verdict

export type Shape = "filled" | "half" | "slash" | "ring";

type ClearanceDetail = { text: string; line: number };

export type Clearance = {
  /** The status as the verdict row wrote it, without the "over the evaluated set" scope. */
  status: string | null;
  scope: string | null;
  evaluated: ClearanceDetail | null;
  notEvaluated: ClearanceDetail | null;
  limit: ClearanceDetail | null;
  /** The paragraph the module wrote directly under its decision sentence, as written. */
  after: ClearanceDetail | null;
  shape: Shape | null;
  decisionSentence?: true;
  source: "verdict" | "bottom line";
  line: number;
};

const SCOPE_SUFFIX = /\s+over the evaluated set\s*\.?$/i;

/** Only the module's own status words get a mark; any other wording is drawn as written, neutral. */
function shapeOf(status: string): Shape {
  const word = status.trim().toLowerCase();
  if (word === "accepted" || word === "cleared" || word === "passed") return "filled";
  if (word === "restricted") return "half";
  if (["blocked", "rejected", "refused", "fail", "failed"].includes(word)) return "slash";
  return "ring";
}

/** The verdict table: `Item | Value` carrying a `Status` row. More than one such table: none. */
function verdictRows(entry: OutputEntry) {
  const found = allTables(entry).filter(
    ({ table }) =>
      table.headers.length === 2 &&
      table.headers[0] === "Item" &&
      table.headers[1] === "Value" &&
      table.rows.some((row) => (row.cells[0] ?? "").trim() === "Status"),
  );
  const [only] = found;
  return found.length === 1 && only ? only.table : null;
}

export function clearanceGap(entry: OutputEntry) {
  const verdict = verdictRows(entry);
  const status = verdict && rowLabelled(verdict, "Status");
  if (!status) return null;
  const value = said(status.cells[1]);
  return value.kind === "gap" ? { line: status.line, reason: saidText(value) } : null;
}

/** One count: "Critical Issues: 1" plus its own parenthetical (one nested level). */
const COUNT =
  "(?:critical|material|minor|scope[- ]limit)(?:\\s+(?:issues?|gaps?))?\\s*:\\s*(?:\\d+|none|zero|one|two|three|four|five|six|seven|eight|nine|ten)(?:\\s*\\((?:[^()]|\\([^()]*\\))*\\))?";
/** Counts joined by commas, bare or wholly wrapped in one bracket pair. */
const COUNTS = `${COUNT}(?:\\s*,\\s*${COUNT})*`;

/**
 * A clause stating severity counts ("Critical Issues: 1.", "Material Issues: 1 (covenant);",
 * "Critical Issues: 1, Material Issues: 2.", "(Critical Issues: 1 (blocking))"): module-written, never drawn (O-6).
 * A clause ends at "." or ";" not followed by a digit, so "1.5x" and "1.2025" stay whole: a digit after the
 * point cannot be told from a decimal, and an unread figure is kept rather than guessed. A bare clause also ends at the
 * end of the text. A bracketed one ends there too, or before whitespace and a capital letter (case-sensitive despite the
 * "i" flag), so "(Material: 2) remain open" and "(Material: 2), of which" run on into a sentence and are kept whole.
 */
const COUNT_CLAUSE = new RegExp(
  `(?<=^|\\.\\s+|;\\s*)(?:\\(\\s*${COUNTS}\\s*\\)(?:\\s*[.;](?!\\d)|\\s*$|(?=\\s+([A-Z])))|${COUNTS}\\s*(?:[.;](?!\\d)|$))\\s*`,
  "gi",
);

/** The module's words after its status with each count clause cut out by span; every other character as written. */
export function withoutCounts(clauses: string) {
  // The bracketed clause's lookahead captures the next letter: only a capital ends it ("i" ignores case).
  const kept = clauses.replace(COUNT_CLAUSE, (clause, next?: string) =>
    typeof next === "string" && !/[A-Z]/.test(next) ? clause : "",
  );
  return kept === clauses ? clauses : kept.trimEnd();
}

const DECISION = /^CLEARANCE DECISION:\s*([^.]+)\.\s*(.*)$/is;

/** The module's one-sentence verdict ("CLEARANCE DECISION: Fail. Critical Issues: 1. …"), as written. */
function clearanceSentence(entry: OutputEntry): Clearance | null {
  for (const { blocks } of entry.sections)
    for (const [at, block] of blocks.entries()) {
      if (block.type !== "text") continue;
      const match = DECISION.exec(readParagraph(block.text).body.trim());
      const status = match?.[1] ? safeText(match[1].trim()) : null;
      if (!match || !status) continue;
      const limit = safeText(withoutCounts(match[2] ?? ""));
      const next = blocks[at + 1];
      const after = next?.type === "text" ? safeText(readParagraph(next.text).body) : null;
      return {
        after: after && next ? { text: after, line: next.line } : null,
        status,
        scope: null,
        evaluated: null,
        notEvaluated: null,
        limit: limit ? { text: limit, line: block.line } : null,
        shape: shapeOf(status),
        decisionSentence: true,
        source: "verdict",
        line: block.line,
      };
    }
  return null;
}

/** The clearance as the verdict states it; else the module's first bottom-line sentence; else null. */
export function clearance(entry: OutputEntry): Clearance | null {
  const verdict = verdictRows(entry);
  const status = verdict && rowLabelled(verdict, "Status");
  const stated = status && said(status.cells[1]);
  if (verdict && status && stated?.kind === "text") {
    const word = stated.text.replace(SCOPE_SUFFIX, "").trim();
    const detail = (label: string) => {
      const row = rowLabelled(verdict, label);
      const value = said(row?.cells[1]);
      return row && value.kind === "text" ? { text: value.text, line: row.line } : null;
    };
    const outside = detail("Not evaluated");
    return {
      status: word === "" ? stated.text : word,
      scope: SCOPE_SUFFIX.test(stated.text) ? "over the evaluated set" : null,
      evaluated: detail("Evaluated set"),
      notEvaluated: outside !== null && outside.text.toLowerCase() !== "none" ? outside : null,
      limit: detail("Scope"),
      after: null,
      shape: shapeOf(word),
      source: "verdict",
      line: status.line,
    };
  }
  const sentence = clearanceSentence(entry);
  if (sentence) return sentence;
  const [first] = bottomLine(entry);
  const opening = first?.text ? safeText(first.text) : null;
  if (first && opening) {
    // The paragraph whole: sentences are never cut ("the U.S. notes" is not a sentence end).
    return {
      status: opening,
      scope: null,
      evaluated: null,
      notEvaluated: null,
      limit: null,
      after: null,
      shape: null,
      source: "bottom line",
      line: first.line,
    };
  }
  return null;
}

// ---------------------------------------------------------------------------------------------
// Module integrity

export type ModuleIntegrity = {
  name: string;
  head: string | null;
  result: string;
  shape: Shape;
  line: number;
};

/** The three results the module writes get a mark; any other wording is drawn as written, neutral. */
function resultShape(result: string): Shape {
  const word = result.trim().toLowerCase();
  if (word === "evaluated: no finding") return "filled";
  if (word === "evaluated with findings") return "half";
  if (word === "blocked upstream: not evaluated") return "slash";
  return "ring";
}

/** "blocked (up the input chain)" as a phrase: the inner brackets read as words, never nested. */
const unbracket = (text: string) =>
  text
    .replace(/\s*[([]([^()[\]]*)[)\]]/g, " $1")
    .replace(/\s{2,}/g, " ")
    .trim();

export function moduleIntegrity(entry: OutputEntry): ModuleIntegrity[] | null {
  const found = locate(entry, ["Module", "Head status", "CP-5 findings", "Result"]);
  if (found.state !== "found" || found.table.rows.length === 0) return null;
  const { table } = found;
  return table.rows.map((item) => {
    const result = said(cellAt(table, item, "Result"));
    const head = said(cellAt(table, item, "Head status"));
    const written = result.kind === "text" ? result.text : saidText(result) || "Not stated";
    return {
      name: saidText(said(cellAt(table, item, "Module"))) || "A module",
      head: head.kind === "text" ? unbracket(head.text) : null,
      result: written,
      shape: result.kind === "text" ? resultShape(written) : "ring",
      line: item.line,
    };
  });
}
