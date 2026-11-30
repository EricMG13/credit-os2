import type { SourcedTrace, TraceCitation, TraceNotes } from "@/pages/library/parts/TraceParts";
import { handoffBlockAt, traceDetails } from "../ReportContent";
import { citedSourcePages, sourceCitationNote } from "../sourceFiles";
import { displayColumns, readParagraph, type OutputEntry, type Snapshot } from "../publishedReport";

const STATED_GAP =
  /^\s*(?:Not (?:supplied|calculable|calculated|assessable|available)|Withheld)(?::|[.]?$)/i;
const QUALIFIED_BASIS =
  /\b(?:adjusted|mismatched basis|different bas(?:is|es)|not comparable|pro forma|run[- ]rate|not read|not stated|exclud(?:es|ing))\b/i;
const BASIS = /^basis(?: (?:and|\/) limitation)?$/i;
const LIMITATION = /^(?:limitations?|qualification)$/i;
const TABLE_LOCATOR =
  /^(?:sources?|source\(s\)|evidence|references?|citations?|locators?|sha256)$/i;
const SOURCE_ONLY =
  /^(?:\[[A-Z]\d+(?:\.\d+)*\]|[\w./()-]+\.(?:pdf|jsonl?|xlsx?|html?)(?:[ ,]+(?:pp?\.|pages?)\s*[\d–-]+)?)\.?$/i;

/** Read explicit missing cells and qualifications, without treating a written zero as a gap. */
export function lineTraceNotes(
  trace: SourcedTrace,
  { section, block }: NonNullable<ReturnType<typeof handoffBlockAt>>,
  line: number,
  subject?: string,
): SourcedTrace {
  if (block.type === "text") {
    const missing = STATED_GAP.test(trace.statement) || /^Gaps?\b/i.test(section.heading);
    if (missing || /^Limitations?\b/i.test(section.heading)) {
      return {
        ...trace,
        statement: "",
        notes: {
          ...trace.notes,
          ...(missing ? { gaps: [trace.statement] } : { limitations: [trace.statement] }),
        },
      };
    }
    return trace;
  }
  if (block.type !== "table") return trace;
  const notes = tableTraceNotes(block, line, subject);
  if (line === block.line && /^Chart data:/i.test(section.heading))
    addChartNotes(notes, section.blocks.slice(section.blocks.indexOf(block) + 1));
  return {
    ...trace,
    statement:
      notes.recorded?.length && section.heading !== "Forecast inputs (machine-readable)"
        ? ""
        : trace.statement,
    notes: { ...trace.notes, ...notes },
  };
}

function addChartNotes(notes: TraceNotes, following: OutputEntry["sections"][number]["blocks"]) {
  const limitations = [...(notes.limitations ?? [])];
  const bases = [...(notes.basis ?? [])];
  for (const item of following) {
    if (item.type === "table") break;
    if (item.type !== "text") continue;
    const { body, basis } = readParagraph(item.text);
    if (body) limitations.push(body);
    if (basis) bases.push(basis);
  }
  notes.limitations = limitations;
  notes.basis = bases;
}

function tableTraceNotes(
  block: Extract<NonNullable<ReturnType<typeof handoffBlockAt>>["block"], { type: "table" }>,
  line: number,
  subject?: string,
): TraceNotes {
  const whole = line === block.line;
  const rows = whole ? block.rows : block.rows.filter((row) => row.line === line);
  const gaps: string[] = [];
  const limitations: string[] = [];
  const basis: string[] = [];
  const references: string[] = [];
  const recorded: { label: string; value: string }[] = [];
  const retained = displayColumns(block.headers, true, block.rows);
  const visible = new Set(displayColumns(block.headers, false, block.rows));
  const matching = retained.filter(
    (at) => block.headers[at]?.trim().toLowerCase() === subject?.trim().toLowerCase(),
  );
  const field = whole || matching.length !== 1 ? undefined : matching[0];
  const writtenFirst = (at: number) =>
    at === field || /^(?:period|reporting unit|unit)$/i.test(block.headers[at]?.trim() ?? "");
  const fields =
    field === undefined
      ? retained
      : [...retained.filter(writtenFirst), ...retained.filter((at) => !writtenFirst(at))];
  for (const { cells } of rows) {
    for (const at of fields) {
      const label = block.headers[at] ?? "";
      const header = label.trim();
      const cell = cells[at];
      if (!cell?.trim()) continue;
      if (STATED_GAP.test(cell)) {
        if (field === undefined || at === field) gaps.push(cell);
      } else if (LIMITATION.test(header)) limitations.push(cell);
      else if (BASIS.test(header) && QUALIFIED_BASIS.test(cell)) limitations.push(cell);
      else if (BASIS.test(header) && !SOURCE_ONLY.test(cell)) basis.push(cell);
      else if (!visible.has(at) || TABLE_LOCATOR.test(header) || BASIS.test(header))
        references.push(cell);
      else if (!whole) {
        if (at === field) recorded.unshift({ label, value: cell });
        else recorded.push({ label, value: cell });
      }
    }
  }
  return {
    gaps,
    limitations,
    basis,
    references,
    recorded,
    basisSeparated: Boolean(basis.length || limitations.length || references.length),
  };
}

/**
 * The citations a handoff line carries, one per recorded source chip: file, attested pages, the
 * quoted passage and the chip's own reason. Generated placeholders that cite nothing are left out.
 * Empty when the line carries none; the line must exist in the handoff.
 */
export function citationsAt(
  snapshot: Snapshot,
  entry: OutputEntry,
  line: number,
  details?: ReturnType<typeof traceDetails>,
): TraceCitation[] {
  const found = details ? null : handoffBlockAt(entry, line);
  const chips =
    details?.chips ??
    (found ? traceDetails(snapshot, entry, found.section, found.block, line).chips : []);
  const folder = entry.output.id.split("/")[0] ?? "";
  return chips
    .filter(
      (chip) =>
        !(chip.label === "no page" && !chip.file && !chip.sha256 && !chip.quote && !chip.excerpt),
    )
    .map((chip) => ({
      label: chip.label ?? chip.source ?? chip.file ?? "Citation",
      file: chip.file ?? chip.source,
      pages: citedSourcePages(folder, chip),
      quote: chip.excerpt ?? chip.quote,
      reason: sourceCitationNote(chip),
      sha256: chip.sha256,
    }));
}
