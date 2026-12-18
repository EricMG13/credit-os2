import { moduleName } from "../api";
import {
  evidencePath,
  readerText,
  type Block,
  type OutputEntry,
  type PublishedRun,
  type Section,
  type Snapshot,
  type Table,
} from "../publishedReport";
import { handoffBlockAt, traceDetails } from "../ReportContent";
import { citationsAt } from "./traceCitations";
import { readGaps, registerGapRows } from "./gapReader";
import { drawnSections } from "./evidenceDrawn";
import { citationsByFile } from "./EvidenceSources";
import { handoffName } from "./evidenceLabels";

export type SearchHit = {
  key: string;
  title: string;
  detail: string;
  href: string;
  location?: { module: string; line: number; period?: string; sources: string[] };
  trace?: boolean;
};

const MARKS = /\*\*|`/g;
// Reader text: a module code reads as the module's name, so a hit shows and matches the name.
const cleanText = (text: string, pathway?: string | null) =>
  readerText(text.replace(MARKS, ""), pathway).replace(/\s+/g, " ").trim();

/** The Sources address that lands on one file's row: its place across the three groups, in order. */
const sourceRowHref = (index: number) => `#evidence/sources/-/file-${String(index)}`;

/**
 * Where a lowercase word sits in the text, ignoring case, as offsets into the text itself. A
 * letter such as "İ" lowercases to two code units, so offsets found in `text.toLowerCase()` would
 * drift from the original; each lowercased unit is mapped back to the character it came from.
 */
export function wordSpans(text: string, word: string): [number, number][] {
  if (!word) return [];
  let lower = "";
  const starts: number[] = [];
  const ends: number[] = [];
  let index = 0;
  for (const char of text) {
    const folded = char.toLowerCase();
    for (let unit = 0; unit < folded.length; unit += 1) {
      starts.push(index);
      ends.push(index + char.length);
    }
    lower += folded;
    index += char.length;
  }
  const spans: [number, number][] = [];
  for (let at = lower.indexOf(word); at !== -1; at = lower.indexOf(word, at + word.length)) {
    const start = starts[at];
    const end = ends[at + word.length - 1];
    if (start !== undefined && end !== undefined) spans.push([start, end]);
  }
  return spans;
}

/** A hit's own words around the first typed word, so the reader sees why it matched. */
function snippet(text: string, words: string[]) {
  const plain = text;
  const at = wordSpans(plain, words[0] ?? "")[0]?.[0] ?? 0;
  const from = Math.max(0, at - 60);
  return `${from > 0 ? "…" : ""}${plain.slice(from, from + 200)}${plain.length > from + 200 ? "…" : ""}`;
}

const keyFor = (entry: OutputEntry, line: number) => `${entry.output.id}:${String(line)}`;
const periodColumn = (table: Table) =>
  table.headers.findIndex((header) =>
    /^(?:period|reporting period|period coverage|period end(?:ed| date)?|as of)$/i.test(
      header.trim(),
    ),
  );

function citedSources(
  snapshot: Snapshot | undefined,
  entry: OutputEntry,
  section: Section,
  block: Block | undefined,
  line: number,
) {
  return snapshot && block
    ? [
        ...new Set(
          citationsAt(
            snapshot,
            entry,
            line,
            traceDetails(snapshot, entry, section, block, line),
          ).flatMap(({ file, pages }) => (file ? [[file, pages].filter(Boolean).join(" · ")] : [])),
        ),
      ]
    : [];
}

/**
 * Whether a source is listed under a module filter: the module's own source references name it,
 * either its handoff's Sources section (`readBy`) or a citation on a line of its designated
 * handoff. A citation that names no file is not matched to one by its label. No filter, every source.
 */
function moduleCites(
  run: PublishedRun,
  entries: OutputEntry[],
  snapshot: Snapshot | undefined,
  module: string | undefined,
) {
  if (!module) return () => true;
  const { sources, unused, unrecorded } = run.evidence;
  const cited =
    snapshot &&
    citationsByFile(
      snapshot,
      entries.filter((entry) => entry.selected && entry.output.module === module),
      new Set([...sources, ...unused, ...unrecorded].map(({ name }) => name)),
    ).byFile;
  return (source: PublishedRun["evidence"]["sources"][number]) =>
    source.readBy.includes(module) || Boolean(cited?.has(source.name));
}

/**
 * The run's handoff lines (designated handoffs only), source files and recorded gaps whose text
 * holds every typed word as a case-insensitive substring. Document order, no ranking, no fuzzy
 * matching. A table row matches on its cells together; a word is not looked for across a cell edge.
 * Text is matched as the reader sees it: a module is found by its name, not by its code.
 * With a module filter, only the source files that module cites are listed.
 */
export function searchEvidence(
  query: string,
  entries: OutputEntry[],
  run: PublishedRun,
  snapshot?: Snapshot,
  moduleFilter?: string,
) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const none = {
    lines: [] as SearchHit[],
    sources: [] as SearchHit[],
    gaps: [] as SearchHit[],
    words,
  };
  if (words.length === 0) return none;
  const clean = (text: string) => cleanText(text, run.pathway);
  const holds = (text: string) => {
    const lower = text.toLowerCase();
    return words.every((word) => lower.includes(word));
  };
  const gaps: SearchHit[] = entries
    .flatMap((each) => registerGapRows(readGaps([each])))
    .flatMap((gap) => {
      const { entry } = gap;
      const module = moduleName(entry.output.module, run.pathway);
      const title = clean(gap.reason);
      if (!holds(`${title} ${module}`)) return [];
      const found = handoffBlockAt(entry, gap.line);
      if (!found) return [];
      const { section, block } = found;
      const period =
        block.type === "table"
          ? block.rows.find(({ line }) => line === gap.line)?.cells[periodColumn(block)]?.trim() ||
            undefined
          : undefined;
      return [
        {
          key: keyFor(entry, gap.line),
          title,
          detail: handoffName(entry, run.pathway),
          href: evidencePath(run.folder, entry, gap.line),
          location: {
            module,
            line: gap.line,
            period,
            sources: citedSources(snapshot, entry, section, block, gap.line),
          },
          trace: true,
        },
      ];
    });
  const gapHrefs = new Set(gaps.map(({ href }) => href));
  const lines: SearchHit[] = [];
  for (const entry of entries.filter((item) => item.selected)) {
    const module = moduleName(entry.output.module, run.pathway);
    for (const section of drawnSections(entry)) {
      const heading = clean(section.heading);
      const add = (line: number, title: string, text: string, block?: Block, period?: string) => {
        const href = evidencePath(run.folder, entry, line);
        if (gapHrefs.has(href)) return;
        const sources = citedSources(snapshot, entry, section, block, line);
        lines.push({
          key: keyFor(entry, line),
          title,
          detail: `${module} · ${snippet(text, words)}`,
          href,
          location: { module, line, period, sources },
          trace: block !== undefined,
        });
      };
      if (holds(heading)) add(section.line, heading, heading);
      for (const block of section.blocks) {
        if (block.type === "table") {
          const column = (pattern: RegExp) =>
            block.headers.findIndex((header) => pattern.test(header.trim()));
          const periodAt = periodColumn(block);
          const unitAt = column(/^(?:reporting unit|unit)$/i);
          const context = clean([heading, ...block.headers].join(" "));
          for (const row of block.rows) {
            const text = clean(row.cells.join(" "));
            const unit = row.cells[unitAt]?.trim();
            // Match compact finance notation without altering the authored value or unit shown.
            const compact =
              unit && /^(?:x|%)$/i.test(unit)
                ? row.cells
                    .filter((cell) => /^[+-]?\d[\d,.]*$/.test(cell.trim()))
                    .map((cell) => `${cell.trim()}${unit}`)
                : [];
            const period = row.cells[periodAt]?.trim() || undefined;
            if (holds([context, text, ...compact].join(" ")))
              add(row.line, `${heading} · ${clean(row.cells[0] ?? "")}`, text, block, period);
          }
        } else if ("text" in block && block.text !== undefined && holds(clean(block.text)))
          add(block.line, heading, clean(block.text), block.type === "text" ? block : undefined);
      }
    }
  }
  const listed = moduleCites(run, entries, snapshot, moduleFilter);
  let row = -1;
  const sources: SearchHit[] = [
    { label: "Used by a module", rows: run.evidence.sources },
    { label: "Supplied, not used", rows: run.evidence.unused },
    { label: "Not recorded as used", rows: run.evidence.unrecorded },
  ].flatMap(({ label, rows }) =>
    rows.flatMap((source) => {
      row += 1;
      const text = [
        source.name,
        source.type ?? "",
        source.documentDate ?? "",
        source.sha256 ?? "",
        label,
      ].join(" ");
      return listed(source) && holds(text)
        ? [
            {
              key: `${label}:${source.name}`,
              title: source.name,
              detail: `${label}${source.type ? ` · ${source.type}` : ""}`,
              href: sourceRowHref(row),
            },
          ]
        : [];
    }),
  );
  return { lines, sources, gaps, words };
}
