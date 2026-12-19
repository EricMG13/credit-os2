import {
  isSourceReference,
  type SourcedTrace,
  type TraceCitation,
  type TraceNotes,
  type WrittenGap,
} from "@/pages/library/parts/TraceParts";
import { handoffBlockAt, traceDetails } from "../ReportContent";
import { citedSourcePages, sourceCitationNote } from "../sourceFiles";
import { displayColumns, readParagraph, type OutputEntry, type Snapshot } from "../publishedReport";

const STATED_GAP =
  /^\s*(?:Not (?:supplied|calculable|calculated|applicable|assessable|available)|Withheld)(?::|[.]?$)/i;
const QUALIFIED_BASIS =
  /\b(?:adjusted|mismatched basis|different bas(?:is|es)|not comparable|pro forma|run[- ]rate|not read|not stated|exclud(?:es|ing))\b/i;
const BASIS = /^basis(?: (?:and|\/) limitation)?$/i;
const LIMITATION = /^(?:limitations?|qualification)$/i;
const MIXED_LIMITATION = /^sources?\s*\/\s*limitation$/i;
const TABLE_LOCATOR =
  /^(?:sources?|source\(s\)|evidence|references?|citations?|locators?|sha256)$/i;

/** Read explicit missing cells and qualifications, without treating a written zero as a gap. */
export function lineTraceNotes(
  trace: SourcedTrace,
  { section, block }: NonNullable<ReturnType<typeof handoffBlockAt>>,
  line: number,
  subject?: string,
  showWrittenRows = false,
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
  const chart = /^Chart data:/i.test(section.heading);
  const notes = tableTraceNotes(block, line, subject, chart || showWrittenRows);
  if (line === block.line && chart)
    addChartNotes(notes, section.blocks.slice(section.blocks.indexOf(block) + 1));
  return {
    ...trace,
    statement:
      (notes.recorded?.length || notes.recordedRows?.length) &&
      section.heading !== "Forecast inputs (machine-readable)"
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

function role(header: string, cell: string, visible: boolean) {
  if (LIMITATION.test(header) || (MIXED_LIMITATION.test(header) && !isSourceReference(cell)))
    return "limitation";
  if (BASIS.test(header)) return QUALIFIED_BASIS.test(cell) ? "limitation" : "basis";
  if (!visible || TABLE_LOCATOR.test(header) || MIXED_LIMITATION.test(header)) return "reference";
  return STATED_GAP.test(cell) ? "gap" : "written";
}

function tableTraceNotes(
  block: Extract<NonNullable<ReturnType<typeof handoffBlockAt>>["block"], { type: "table" }>,
  line: number,
  subject?: string,
  showWrittenRows = false,
): TraceNotes {
  const whole = line === block.line;
  const rows = whole ? block.rows : block.rows.filter((row) => row.line === line);
  const gaps: WrittenGap[] = [];
  const limitations: string[] = [];
  const basis: string[] = [];
  const references: string[] = [];
  const records: { label: string; value: string }[][] = [];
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
  const rowLabelAt =
    retained.find((at) => /^period$/i.test(block.headers[at]?.trim() ?? "")) ?? retained[0];
  for (const { cells } of rows) {
    const recorded: { label: string; value: string }[] = [];
    for (const at of fields) {
      const label = block.headers[at] ?? "";
      const header = label.trim();
      const cell = cells[at];
      if (!cell?.trim()) continue;
      switch (role(header, cell, visible.has(at))) {
        case "gap": {
          if (field !== undefined && at !== field) break;
          const rowLabel = rowLabelAt === undefined || rowLabelAt === at ? "" : cells[rowLabelAt];
          gaps.push({
            label: [rowLabel, label].filter(Boolean).join(" · "),
            value: cell,
            rowLabel,
          });
          break;
        }
        case "limitation":
          limitations.push(cell);
          break;
        case "basis":
          basis.push(cell);
          break;
        case "reference":
          references.push(cell);
          break;
        case "written":
          if (at === field) recorded.unshift({ label, value: cell });
          else recorded.push({ label, value: cell });
          break;
      }
    }
    if (recorded.length) records.push(recorded);
  }
  return {
    gaps,
    limitations,
    basis,
    references,
    recorded: whole ? undefined : records[0],
    recordedRows: whole && showWrittenRows ? records : undefined,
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
