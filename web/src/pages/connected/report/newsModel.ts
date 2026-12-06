import { periodLabel } from "@/utils/periodLabel";
import { drawnEntry, withoutInstrumentCode } from "../drawnNames";
import {
  containsReference,
  passages,
  readParagraph,
  readerText,
  withoutReferences,
  type Block,
  type OutputEntry,
  type PublishedRun,
  type Section,
  type Table,
} from "../publishedReport";
import { readFinding } from "../ReportContent";
import type { ReportView } from "../reportView";
import { shortAsOfDate } from "../runFigures";
import { carriesUnreadId } from "./overview/reason";

export type TextBlock = Extract<Block, { type: "text" }>;

const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
const STATED_GAP =
  /^\s*(?:Not (?:supplied|calculable|calculated|assessable|available)|Withheld)(?::|[.]?$)/i;
const INLINE_OPAQUE_CITATION =
  /(?:news_pack:[A-Za-z0-9._-]+|web-[0-9a-f]{8,}|https?:\/\/[^\s)>\]]+)/i;
const INLINE_OPAQUE_PATTERN = new RegExp(
  String.raw`\x60?${INLINE_OPAQUE_CITATION.source}\x60?`,
  "gi",
);
const WINDOW_PATTERN = /\b(Trailing\s+\d+[MY]|Since prior run(?:\s*\([^)]+\))?)(?=$|[\s.,;])/i;

export type NewsTimelineEvent = {
  isoDate: string | null;
  dateLabel: string;
  pillar: string;
  event: string;
  direction: string;
  corroboration: string;
  line: number;
};

export type NewsCatalystItem = {
  dateLabel: string;
  precision: string;
  event: string;
  status: string;
  relevance: string;
  line: number;
};

export type NewsCoverageLane = {
  lane: string;
  status: string;
  admitted: string;
  notes: string;
  line: number;
};

export type NewsGapItem = {
  severity: string;
  gap: string;
  impact: string;
  line: number;
};

export type NewsModel = {
  entry: OutputEntry;
  windowLabel: string | null;
  frozenDate: string | null;
  bottomLine: TextBlock[];
  keyFindings: TextBlock[];
  contrary: TextBlock[];
  limitations: TextBlock[];
  timeline: { items: NewsTimelineEvent[]; statedGap: string | null };
  catalysts: { items: NewsCatalystItem[]; statedGap: string | null };
  coverage: NewsCoverageLane[];
  gaps: NewsGapItem[];
};

/** Valid YYYY-MM-DD calendar date check (prevents rollover dates like 2026-02-31). */
export function isIsoDay(value: string | null | undefined): value is string {
  if (!value || !ISO_DAY.test(value)) return false;
  const timestamp = Date.parse(`${value}T00:00:00Z`);
  return Number.isFinite(timestamp) && new Date(timestamp).toISOString().slice(0, 10) === value;
}

/** Strips opaque news_pack / web IDs, URLs, closing Bloomberg codes, and methodology codes. */
export function cleanNewsText(
  raw: string,
  pathway?: string | null,
  fallback = "See Evidence",
): string {
  const cleaned = stripOpaqueTokens(raw);
  const read = readerText(withoutInstrumentCode(cleaned), pathway).trim();
  if (!read) return fallback;
  if (!containsReference(read) && !carriesUnreadId(read)) return read;
  const safeWords = withoutReferences(read).trim();
  if (safeWords && !containsReference(safeWords) && !carriesUnreadId(safeWords)) return safeWords;
  return fallback;
}

/** Strips inline opaque citations while keeping surrounding prose grammatical. */
function stripOpaqueTokens(raw: string): string {
  return raw
    .replace(INLINE_OPAQUE_PATTERN, "")
    .replace(/\[\s*(?:[,;]\s*)*\]/g, "")
    .replace(/\(\s*(?:[,;]\s*)*\)/g, "")
    .replace(/\s+([,.;:)\]])/g, "$1")
    .replace(/([([])\s+/g, "$1")
    .replace(/([,;])\s*(?=[,;])/g, "")
    .replace(/\s{2,}/g, " ")
    .replace(/[\s,;:(]+$/g, "")
    .trim();
}

/** Cleans a narrative paragraph or lead line for non-Evidence reader views. */
export function cleanNewsProse(raw: string, pathway?: string | null): string | null {
  const cleaned = stripOpaqueTokens(raw).replaceAll("**", "").replaceAll("`", "").trim();
  if (!cleaned) return null;
  const read = readerText(withoutInstrumentCode(cleaned), pathway).trim();
  if (!read || containsReference(read) || carriesUnreadId(read)) return null;
  return read;
}

function sectionByHeading(sections: readonly Section[], pattern: RegExp): Section | undefined {
  return sections.find((section) => pattern.test(section.heading.trim()));
}

function tableInSection(section: Section | undefined): Table | undefined {
  return section?.blocks.find((block): block is Table => block.type === "table");
}

function readableBlocks(section: Section | undefined): TextBlock[] {
  return (section?.blocks ?? []).filter(
    (block): block is TextBlock =>
      block.type === "text" && readParagraph(block.text).body.trim() !== "",
  );
}

function extractWindowFromCoverage(table: Table | undefined): string | null {
  if (!table) return null;
  const laneAt = table.headers.findIndex((header) => /^lane$/i.test(header.trim()));
  const notesAt = table.headers.findIndex((header) => /^notes$/i.test(header.trim()));
  if (laneAt < 0 || notesAt < 0) return null;
  for (const row of table.rows) {
    const lane = row.cells[laneAt]?.trim() ?? "";
    if (!/news pack/i.test(lane)) continue;
    const match = WINDOW_PATTERN.exec(row.cells[notesAt] ?? "");
    if (match?.[1]) return match[1].trim();
  }
  return null;
}

function extractWindowFromSections(sections: readonly Section[]): string | null {
  for (const heading of [/^Request$/i, /^Summary$/i]) {
    const section = sectionByHeading(sections, heading);
    if (!section) continue;
    for (const block of section.blocks) {
      if (block.type !== "text") continue;
      const match = WINDOW_PATTERN.exec(block.text);
      if (match?.[1]) return match[1].trim();
    }
  }
  return null;
}

function resolveWindowLabel(
  run: PublishedRun,
  entry: OutputEntry,
  coverageTable: Table | undefined,
): string | null {
  const fromEvidence = run.evidence.newsPack?.windowLabel.trim();
  const candidate =
    fromEvidence ||
    extractWindowFromCoverage(coverageTable) ||
    extractWindowFromSections(entry.sections);
  if (!candidate) return null;
  return cleanNewsProse(candidate, run.pathway);
}

function columnIndex(headers: readonly string[], name: RegExp): number {
  return headers.findIndex((header) => name.test(header.trim()));
}

function parseTimeline(
  entry: OutputEntry,
  pathway?: string | null,
): { items: NewsTimelineEvent[]; statedGap: string | null } {
  const section = sectionByHeading(entry.sections, /^Credit event timeline$/i);
  const table = tableInSection(section);
  if (!table || table.rows.length === 0) return { items: [], statedGap: null };
  const dateAt = columnIndex(table.headers, /^date$/i);
  const pillarAt = columnIndex(table.headers, /^pillar$/i);
  const eventAt = columnIndex(table.headers, /^event$/i);
  const dirAt = columnIndex(table.headers, /^direction$/i);
  const corrAt = columnIndex(table.headers, /^corroboration$/i);
  const items: NewsTimelineEvent[] = [];
  let statedGap: string | null = null;
  for (const row of table.rows) {
    const rawDate = (dateAt >= 0 ? row.cells[dateAt] : row.cells[0])?.trim() ?? "";
    const rawEvent = (eventAt >= 0 ? row.cells[eventAt] : row.cells[2])?.trim() ?? "";
    if (STATED_GAP.test(rawDate) || STATED_GAP.test(rawEvent)) {
      statedGap ??= cleanNewsText(rawEvent || rawDate, pathway, "No dated events recorded.");
      continue;
    }
    const isoDate = isIsoDay(rawDate) ? rawDate : null;
    items.push({
      isoDate,
      dateLabel: isoDate
        ? periodLabel(isoDate, { kind: "event" })
        : cleanNewsText(rawDate, pathway, "Undated"),
      pillar: cleanNewsText(
        (pillarAt >= 0 ? row.cells[pillarAt] : row.cells[1]) ?? "",
        pathway,
        "News",
      ),
      event: cleanNewsText(rawEvent, pathway),
      direction: cleanNewsText(
        (dirAt >= 0 ? row.cells[dirAt] : row.cells[3]) ?? "",
        pathway,
        "Neutral",
      ),
      corroboration: cleanNewsText(
        (corrAt >= 0 ? row.cells[corrAt] : row.cells[4]) ?? "",
        pathway,
        "Reported",
      ),
      line: row.line,
    });
  }
  return { items, statedGap: items.length === 0 ? statedGap : null };
}

const RELEVANCE_LABEL: Record<string, string> = {
  Wall: "Maturity wall",
  Cost: "Cost-related event",
  Rating: "Rating-related event",
};

function parseCatalysts(
  entry: OutputEntry,
  pathway?: string | null,
): { items: NewsCatalystItem[]; statedGap: string | null } {
  const eventMeta = entry.output.events?.[0];
  const statedEventGap =
    typeof eventMeta?.gap === "string" && eventMeta.gap.trim()
      ? cleanNewsText(eventMeta.gap.trim(), pathway, "No dated catalysts recorded.")
      : null;
  const section = sectionByHeading(entry.sections, /^Events:\s*Issuer news catalysts$/i);
  const table = tableInSection(section);
  if (!table || table.rows.length === 0) return { items: [], statedGap: statedEventGap };
  const items: NewsCatalystItem[] = [];
  let rowGap: string | null = statedEventGap;
  for (const row of table.rows) {
    const rawDate = (row.cells[0] ?? "").trim();
    const rawEvent = (row.cells[3] ?? "").trim();
    if (STATED_GAP.test(rawDate) || STATED_GAP.test(rawEvent)) {
      rowGap ??= cleanNewsText(rawEvent || rawDate, pathway, "No dated catalysts recorded.");
      continue;
    }
    const rawStatus = (row.cells[4] ?? "").trim();
    const rawRel = (row.cells[6] ?? "").trim();
    const relText = RELEVANCE_LABEL[rawRel] ?? rawRel;
    items.push({
      dateLabel: isIsoDay(rawDate)
        ? periodLabel(rawDate, { kind: "event" })
        : cleanNewsText(rawDate, pathway, "Undated"),
      precision: cleanNewsText(row.cells[1] ?? "", pathway, ""),
      event: cleanNewsText(rawEvent, pathway),
      status: cleanNewsText(rawStatus, pathway, "Scheduled"),
      relevance: cleanNewsText(relText, pathway, ""),
      line: row.line,
    });
  }
  return { items, statedGap: items.length === 0 ? rowGap : null };
}

function parseCoverage(table: Table | undefined, pathway?: string | null): NewsCoverageLane[] {
  if (!table) return [];
  const laneAt = columnIndex(table.headers, /^lane$/i);
  const statusAt = columnIndex(table.headers, /^status$/i);
  const admittedAt = columnIndex(table.headers, /^admitted/i);
  const notesAt = columnIndex(table.headers, /^notes$/i);
  return table.rows.map((row) => ({
    lane: cleanNewsText(
      (laneAt >= 0 ? row.cells[laneAt] : row.cells[0]) ?? "",
      pathway,
      "Source lane",
    ),
    status: cleanNewsText(
      (statusAt >= 0 ? row.cells[statusAt] : row.cells[1]) ?? "",
      pathway,
      "Unknown",
    ),
    admitted: cleanNewsText(
      (admittedAt >= 0 ? row.cells[admittedAt] : row.cells[2]) ?? "",
      pathway,
      "0",
    ),
    notes: cleanNewsText(
      (notesAt >= 0 ? row.cells[notesAt] : row.cells[3]) ?? "",
      pathway,
      "Details in Evidence.",
    ),
    line: row.line,
  }));
}

function parseGaps(entry: OutputEntry, pathway?: string | null): NewsGapItem[] {
  const section = sectionByHeading(entry.sections, /^Gaps$/i);
  const table = tableInSection(section);
  if (!table) return [];
  return table.rows.flatMap((row) => {
    const severity = (row.cells[0] ?? "").trim();
    const gap = (row.cells[1] ?? "").trim();
    const impact = (row.cells[2] ?? "").trim();
    if (!gap || /^none\.?$/i.test(gap)) return [];
    return [
      {
        severity: cleanNewsText(severity, pathway, "Minor"),
        gap: cleanNewsText(gap, pathway),
        impact: cleanNewsText(impact, pathway, ""),
        line: row.line,
      },
    ];
  });
}

export function buildNewsModel(run: PublishedRun, view: ReportView): NewsModel | null {
  const rawEntry = view.entries.find(
    (candidate) => candidate.selected && candidate.output.module === "CP-NEWS",
  );
  if (!rawEntry) return null;
  const entry = drawnEntry(rawEntry);
  const pathway = run.pathway;
  const coverageSection = sectionByHeading(entry.sections, /^Source coverage and gaps$/i);
  const coverageTable = tableInSection(coverageSection);
  const slotSections = passages(entry.sections);
  const bySlot = (heading: string) =>
    readableBlocks(slotSections.find((section) => section.heading === heading));
  const asOfRaw = run.asOf ?? run.evidence.newsPack?.asOf ?? null;
  const frozenDate = isIsoDay(asOfRaw) ? shortAsOfDate(asOfRaw) : null;
  return {
    entry,
    windowLabel: resolveWindowLabel(run, entry, coverageTable),
    frozenDate,
    bottomLine: bySlot("Bottom line"),
    keyFindings: bySlot("Key findings"),
    contrary: bySlot("Contrary evidence and what would change the view"),
    limitations: bySlot("Limitations"),
    timeline: parseTimeline(entry, pathway),
    catalysts: parseCatalysts(entry, pathway),
    coverage: parseCoverage(coverageTable, pathway),
    gaps: parseGaps(entry, pathway),
  };
}

/** At most 3 dated credit-news events <= asOf, newest first, for the Overview highlight strip. */
export function overviewNewsEvents(
  model: NewsModel,
  asOf: string | null | undefined,
): NewsTimelineEvent[] {
  const cutoff = isIsoDay(asOf) ? asOf : null;
  return model.timeline.items
    .filter((item): item is NewsTimelineEvent & { isoDate: string } => {
      if (!item.isoDate) return false;
      return cutoff === null || item.isoDate <= cutoff;
    })
    .sort((a, b) => b.isoDate.localeCompare(a.isoDate))
    .slice(0, 3);
}

export function newsParagraphParts(block: TextBlock, pathway?: string | null) {
  const finding = readFinding(block.text);
  const rawLead = "lead" in finding ? finding.lead : null;
  const lead = rawLead ? cleanNewsProse(rawLead, pathway) : null;
  const body = finding.body ? cleanNewsProse(finding.body, pathway) : null;
  return {
    lead,
    body,
    heldLead: Boolean(rawLead && !lead),
    heldBody: Boolean(finding.body.trim() && !body),
  };
}

export function directionBadgeColor(direction: string): "error" | "success" | "warning" | "gray" {
  const norm = direction.trim().toLowerCase();
  if (norm === "negative") return "error";
  if (norm === "positive") return "success";
  if (norm === "mixed") return "warning";
  return "gray";
}
