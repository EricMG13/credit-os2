import { readFinding } from "../ReportContent";
import {
  classifySections,
  methodNote,
  passages,
  readParagraph,
  readerText,
  type OutputEntry,
  type PublishedRun,
  type Section,
  type Table,
} from "../publishedReport";
import { moduleOrder, runLimitations, sameLimitation, type ReportView } from "../reportView";
import { gapRegister } from "./leads/validationData";

export type GapReaderKind = "register-gap" | "limitation" | "unfilled-slot";
/** The four words of §3.2 item 2. */
export type GapReaderSeverity = "Critical" | "Material" | "Minor" | "Scope limit";
export interface GapReaderRow {
  kind: GapReaderKind;
  module: string; // entry.output.module, a code; pages draw the module NAME
  severity: GapReaderSeverity | null; // register gap: §3.2 item 2 mapping (no word → "Minor"); else null
  reason: string; // as written
  dedupKey: string;
}

type GapRecord = {
  line: number;
  title: string;
  severity: string | null;
  details: string;
  area: string | null;
};
type GapItem = { entry: OutputEntry; section: Section; gap: GapRecord };

const LEGACY_SEVERITIES: readonly [GapReaderSeverity, RegExp][] = [
  ["Critical", /\bcritical\b/i],
  ["Material", /\b(?:material|high)\b/i],
  ["Scope limit", /\b(?:scope|use limitation|use restriction|boundary|decision limitation)\b/i],
  ["Minor", /\b(?:minor|low|medium)\b/i],
];

/** Spec 3.2(2): the first rule that matches; where none does, Minor (the written word is in the pane). */
export function gapSeverity(raw: string | null): GapReaderSeverity {
  return LEGACY_SEVERITIES.find(([, pattern]) => pattern.test(raw ?? ""))?.[0] ?? "Minor";
}

const INLINE =
  /^(Critical|Material|High|Scope limit(?:ation)?|Scope|Use limitation|Use restriction|Boundary|Decision limitation|Minor|Medium|Low)(?: severity)?:\s*/i;
const SEVERITY_FIELD = /\bSeverity:\s*([^.\n]+)(?:\.|$)/i;
const BARE_ID = /^(?:[A-Z]{1,4}-?\d+[a-z]?|[A-Z0-9]+(?:-[A-Z0-9]+)+-\d+|G[A-Z]{5,})$/;
const EMPTY = /^(?:[-–—]|none|no|nil|n\/?a|n\.a\.|not stated)\.?$/i;
const hasWords = (value: string) => Boolean(value.trim()) && !EMPTY.test(value.trim());

function tableGapRecords(block: Table) {
  const rows: GapRecord[] = [];
  const untitled: number[] = [];
  const headers = block.headers.map((header) => header.trim().toLowerCase());
  if (headers.includes("earlier ref") && headers.includes("current ref")) return { rows, untitled };
  const severity = headers.findIndex((header) => /\bseverity\b/.test(header));
  const area = headers.findIndex((header) => /^(?:area|category|type)$/.test(header));
  const explicitTitle = headers.findIndex((header) => /^(?:gap )?title$/.test(header));
  const title =
    explicitTitle >= 0
      ? explicitTitle
      : headers.findIndex((header) =>
          /^(?:gap(?: or restriction| description)?|issue|item|shortfall|risk|missing(?: item)?)$/.test(
            header,
          ),
        );
  const description = headers.findIndex(
    (header, index) =>
      index !== title &&
      /^(?:what (?:is|was|could|cannot|remains) |description$|gap description$|(?:missing|unresolved) (?:data|evidence|item)$)/.test(
        header,
      ),
  );
  // Comparison and contextual tables may sit in Gaps without containing gap records.
  if (title < 0 && severity < 0 && description < 0) return { rows, untitled };
  for (const row of block.rows) {
    const cell = (index: number) => row.cells[index]?.trim() ?? "";
    const own = cell(title);
    const hasId = BARE_ID.test(own);
    const titleIndex = hasId || title < 0 ? description : title;
    const authored = cell(titleIndex);
    const rawSeverity = cell(severity) || null;
    // A published no-gap sentinel can still carry explanatory text in its other cells.
    if (/^(?:none|no|nil)\.?$/i.test(own) && !rawSeverity) continue;
    const prefix = rawSeverity === null ? INLINE.exec(authored) : null;
    const words = prefix ? authored.slice(prefix[0].length) : authored;
    if (!hasWords(words) || BARE_ID.test(words)) {
      if (row.cells.some(hasWords)) untitled.push(row.line);
      continue;
    }
    const typedArea =
      cell(area) ||
      (headers[severity] === "type / severity"
        ? rawSeverity?.match(/^(.+?)\s+[/]\s+/)?.[1]
        : undefined);
    rows.push({
      line: row.line,
      title: hasId ? `${own} · ${words}` : words,
      severity: rawSeverity ?? prefix?.[1] ?? null,
      area: hasWords(typedArea ?? "") ? (typedArea ?? null) : null,
      details: block.headers
        .flatMap((header, index) =>
          index !== titleIndex && index !== title && index !== severity && cell(index)
            ? [`${header}: ${cell(index)}`]
            : [],
        )
        .join("\n"),
    });
  }
  return { rows, untitled };
}

function proseGap(text: string, line: number): GapRecord | null {
  const { body } = readFinding(text);
  const written = body.trim().replace(/^[-*]\s+/, "");
  if (!hasWords(written)) return null;
  const prefix = INLINE.exec(written);
  const field = SEVERITY_FIELD.exec(written);
  const title = prefix
    ? written.slice(prefix[0].length)
    : field
      ? written.slice(0, field.index).trimEnd()
      : written;
  return hasWords(title)
    ? {
        line,
        title,
        details: written,
        severity: prefix?.[1] ?? field?.[1]?.trim() ?? null,
        area: null,
      }
    : null;
}

function gapRecords(blocks: Section["blocks"]) {
  const rows: GapRecord[] = [];
  const untitled: number[] = [];
  for (const block of blocks) {
    if (block.type === "text") {
      const gap = proseGap(block.text, block.line);
      if (gap) rows.push(gap);
    } else if (block.type === "table") {
      const parsed = tableGapRecords(block);
      for (const gap of parsed.rows) rows.push(gap);
      for (const line of parsed.untitled) untitled.push(line);
    }
  }
  return { rows, untitled };
}

export function hasRecordedGap(blocks: Section["blocks"]) {
  return gapRecords(blocks).rows.length > 0;
}

function gapSections(entry: OutputEntry) {
  return classifySections(entry.sections)
    .filter(({ role }) => role === "gaps")
    .map(({ section }) => ({ entry, section, parsed: gapRecords(section.blocks) }));
}

/** Every authored gap row, including alternate saved handoffs. */
export function collectGaps(entries: OutputEntry[], module?: string): GapItem[] {
  return entries
    .filter(({ output }) => !module || output.module === module)
    .flatMap(gapSections)
    .flatMap(({ entry, section, parsed }) => parsed.rows.map((gap) => ({ entry, section, gap })));
}

/** One gap, limitation or unfilled slot as the reader returns it; the extra fields are not frozen. */
interface GapRow extends GapReaderRow {
  /** The handoff holding the row; null for an unfilled slot the caller supplied. */
  entry: OutputEntry | null;
  /** The handoff line of the row (a register gap's row; a limitation's paragraph). */
  line: number | null;
  /** The heading of the section holding the row. */
  section: string | null;
  /** The severity words as written; null where none were. */
  written: string | null;
  /** The written affected modules or conclusion (a register's own column). */
  affected: string | null;
  /** The written area, category or type column. */
  area: string | null;
}

export interface RegisterGapRow extends GapRow {
  kind: "register-gap";
  severity: GapReaderSeverity;
  entry: OutputEntry;
  line: number;
  section: string;
}

export const registerGapRows = (rows: readonly GapRow[]) =>
  rows.filter((row): row is RegisterGapRow => row.kind === "register-gap");

type Found = {
  line: number;
  title: string;
  written: string | null;
  area: string | null;
  affected: string | null;
  section: string;
};

const sectionAt = (entry: OutputEntry, line: number) =>
  entry.sections.reduce<string>(
    (found, section) => (section.line <= line ? section.heading : found),
    "",
  );

const NONE_SENTENCE = (blocks: Section["blocks"]) =>
  blocks.length > 0 &&
  blocks.every(
    (block) => block.type === "text" && !hasWords(block.text.trim().replace(/^[-*]\s+/, "")),
  );

/**
 * What one handoff's gap lists read, as one set of source rows: the `Gaps` sections
 * (`collectGaps`) and every table the header reader of the clearance card reads (`gapRegister`),
 * a row both read being one row. Rows with no title are returned by line; a titled
 * disposition row is a gap, as the gap lists read it.
 */
function readEntry(entry: OutputEntry) {
  const byLine = new Map<number, Found>();
  const untitled = new Set<number>();
  let stated = false;
  for (const { section, parsed } of gapSections(entry)) {
    for (const gap of parsed.rows)
      byLine.set(gap.line, {
        line: gap.line,
        title: gap.title,
        written: gap.severity,
        area: gap.area,
        affected: null,
        section: section.heading,
      });
    for (const line of parsed.untitled) untitled.add(line);
    if (NONE_SENTENCE(section.blocks)) stated = true;
  }
  const { gaps } = gapRegister(entry);
  if (gaps.state === "none") stated = true;
  if (gaps.state === "rows") {
    for (const issue of gaps.issues) {
      const affected = Array.isArray(issue.affected) ? issue.affected.join(", ") : null;
      const known = byLine.get(issue.line);
      if (known) {
        known.affected = affected;
      } else if (issue.text.kind === "text") {
        byLine.set(issue.line, {
          line: issue.line,
          title: issue.text.text,
          written: issue.severity.stated ? issue.severity.word : null,
          area: null,
          affected,
          section: sectionAt(entry, issue.line),
        });
      } else untitled.add(issue.line);
    }
  }
  return {
    rows: [...byLine.values()].sort((a, b) => a.line - b.line),
    untitled: [...untitled].sort((a, b) => a - b),
    stated,
  };
}

/** Untitled gap rows of every handoff, which stay among the run's checks. */
export function untitledGaps(entries: readonly OutputEntry[], module?: string) {
  return entries
    .filter(({ output }) => !module || output.module === module)
    .flatMap((entry) => readEntry(entry).untitled.map((line) => ({ entry, line })));
}

/**
 * The handoff wrote a gap source the reader read: titled rows, or an explicit "None." (or a
 * register stating none) with no untitled row. Without one, a count is missing, not zero.
 */
export function wroteGapSource(entry: OutputEntry) {
  const { rows, untitled, stated } = readEntry(entry);
  return rows.length > 0 || (stated && untitled.length === 0);
}

export type GapReadOptions = {
  module?: string;
  /** S2's unfilled-slot rows, returned among the reader's own; the reader builds none. */
  unfilled?: readonly GapReaderRow[];
  /** The run's view and run, to read limitations as `runLimitations` does; none without it. */
  limitations?: { view: ReportView; run: PublishedRun };
  /**
   * Read the Limitations passage of each entry passed, selected or not, blocked or not, CP-8 or not
   * (the module page and its Evidence section count their own handoffs). Rows are read as
   * `runLimitations` reads one (§1.9.9); the run's pathway words the text.
   */
  ownLimitations?: { pathway: string | null | undefined };
};

const keyOf = (module: string, kind: GapReaderKind, words: string) =>
  [module, kind, words].join("|");

function limitationRows(
  { view, run }: NonNullable<GapReadOptions["limitations"]>,
  module?: string,
): GapRow[] {
  const ids = moduleOrder(run);
  return ids
    .filter((id) => !module || id === module)
    .flatMap((id) =>
      runLimitations(
        view,
        run,
        ids.filter((other) => other !== id),
      ).map(({ entry, text, line }) => ({
        kind: "limitation" as const,
        module: id,
        severity: null,
        reason: text,
        dedupKey: keyOf(id, "limitation", text),
        entry,
        line,
        section: "Limitations",
        written: null,
        affected: null,
        area: null,
      })),
    );
}

/**
 * One handoff's own limitations, parsed as `runLimitations` parses a selected one: its
 * `Limitations` paragraphs, or an earlier-format handoff's summary limitation; method notes and
 * repeats dropped. No run or view is needed, and the handoff need not be selected.
 */
function ownLimitationRows(entry: OutputEntry, pathway: string | null | undefined): GapRow[] {
  const module = entry.output.module;
  const sections = passages(entry.sections);
  const items = sections.some((section) => section.heading === "Limitations")
    ? sections
        .filter((section) => section.heading === "Limitations")
        .flatMap(({ blocks }) => blocks)
        .filter((block) => block.type === "text")
        .map((block) => ({ text: block.text, line: block.line }))
    : entry.output.summary
      ? [{ text: entry.output.summary.limitation, line: entry.output.summary.line }]
      : [];
  const seen = new Set<string>();
  return items.flatMap(({ text, line }) => {
    const { body } = readParagraph(text);
    const key = sameLimitation(body);
    if (!body || methodNote(text) || seen.has(key)) return [];
    seen.add(key);
    const reason = readerText(body, pathway);
    return [
      {
        kind: "limitation" as const,
        module,
        severity: null,
        reason,
        dedupKey: entry.selected
          ? keyOf(module, "limitation", reason)
          : [module, "limitation", entry.output.id, reason].join("|"),
        entry,
        line,
        section: "Limitations",
        written: null,
        affected: null,
        area: null,
      },
    ];
  });
}

/**
 * Every register gap, limitation and unfilled slot, one row per `dedupKey`, first kept. Rows
 * follow the order of `entries` (a limitation's module, the run's order), and a module's rows
 * stay together.
 */
export function readGaps(entries: readonly OutputEntry[], options: GapReadOptions = {}): GapRow[] {
  const { module, unfilled = [], limitations, ownLimitations } = options;
  const gaps: GapRow[] = entries
    .filter(({ output }) => !module || output.module === module)
    .flatMap((entry) =>
      readEntry(entry).rows.map(({ line, title, written, area, affected, section }) => ({
        kind: "register-gap" as const,
        module: entry.output.module,
        severity: gapSeverity(written),
        reason: title,
        dedupKey: keyOf(entry.output.module, "register-gap", title),
        entry,
        line,
        section,
        written,
        affected,
        area,
      })),
    );
  const slots: GapRow[] = unfilled.map((row) => ({
    ...row,
    entry: null,
    line: null,
    section: null,
    written: null,
    affected: null,
    area: null,
  }));
  const own = ownLimitations
    ? entries
        .filter(({ output }) => !module || output.module === module)
        .flatMap((entry) => ownLimitationRows(entry, ownLimitations.pathway))
    : [];
  const rows = [
    ...gaps,
    ...(limitations ? limitationRows(limitations, module) : []),
    ...own,
    ...slots,
  ];
  const order = [
    ...(limitations ? moduleOrder(limitations.run) : []),
    ...entries.map(({ output }) => output.module),
    ...rows.map((row) => row.module),
  ];
  const rank = (row: GapRow) => order.indexOf(row.module);
  const seen = new Set<string>();
  return rows
    .map((row, at) => ({ row, at }))
    .sort((a, b) => rank(a.row) - rank(b.row) || a.at - b.at)
    .map(({ row }) => row)
    .filter(({ dedupKey }) => !seen.has(dedupKey) && !!seen.add(dedupKey));
}

/** Register gaps by severity: the one count every page draws. */
export function gapCounts(rows: readonly GapReaderRow[]) {
  const counts: Record<GapReaderSeverity, number> = {
    Critical: 0,
    Material: 0,
    Minor: 0,
    "Scope limit": 0,
  };
  for (const { kind, severity } of rows)
    if (kind === "register-gap" && severity) counts[severity] += 1;
  return counts;
}
