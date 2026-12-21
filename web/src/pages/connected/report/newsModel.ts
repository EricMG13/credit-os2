import { periodLabel } from "@/utils/periodLabel";
import { drawnEntry, withoutProseInstrumentCodes } from "../drawnNames";
import {
  APPROVED_PORTAL_HOSTS,
  containsReference,
  identifiesEachRow,
  passages,
  publishedNewsPack,
  readParagraph,
  readerText,
  UNIDENTIFIED_EVENT_ROWS,
  withoutEmailHeaders,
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
import { withheldReason } from "./calendarRows";
import { carriesUnreadId } from "./overview/reason";

export type TextBlock = Extract<Block, { type: "text" }>;

const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
const STATED_GAP =
  /^\s*(?:Not (?:supplied|calculable|calculated|applicable|assessable|available)|Withheld)(?::|[.]?$)/i;
const INLINE_OPAQUE_CITATION =
  /(?:news_pack:[A-Za-z0-9_-](?:[A-Za-z0-9._-]*[A-Za-z0-9_-])?|web-[0-9a-f]{8,}|https?:\/\/[^\s)>\]]+)/i;
const INLINE_OPAQUE_CITE = String.raw`\x60?${INLINE_OPAQUE_CITATION.source}\x60?`;
/** A run of citations takes its lead-in word (see/per/from/in) with it. */
const INLINE_OPAQUE_PATTERN = new RegExp(
  String.raw`(?:\b(?:per|from|in|see)\b:?\s*)?${INLINE_OPAQUE_CITE}(?:\s*[,;]\s*${INLINE_OPAQUE_CITE})*`,
  "gi",
);
const PORTAL_HOST = new RegExp(
  String.raw`(?<![\w.-])(?:[\w-]+\.)*(?:${Array.from(APPROVED_PORTAL_HOSTS, (host) => host.replaceAll(".", "\\.")).join("|")})(?![\w-]|\.[\w.-])(?::\d+)?(?:/[^\s)>,;\]]*)?`,
  "gi",
);
const WINDOW_PATTERN =
  /\b(Trailing \d+[MY](?:\s*\([^()]+\))?|Since prior run(?: ?\([^()]+\))?|Since \d{4}-\d{2}-\d{2}|\d{4}-\d{2}-\d{2}\s+(?:to|through)\s+\d{4}-\d{2}-\d{2})(?=$|[\s.,;])/i;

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

type StatedGap = { text: string; line: number };
type NewsRows<Item> = { items: Item[]; statedGaps: StatedGap[] };

export type NewsModel = {
  entry: OutputEntry;
  windowLabel: string | null;
  effectiveAsOf: string | null;
  frozenDate: string | null;
  bottomLine: TextBlock[];
  keyFindings: TextBlock[];
  contrary: TextBlock[];
  limitations: TextBlock[];
  timeline: NewsRows<NewsTimelineEvent>;
  catalysts: NewsRows<NewsCatalystItem>;
  coverage: NewsCoverageLane[];
  gaps: NewsGapItem[];
};

/** Valid YYYY-MM-DD calendar date check (prevents rollover dates like 2026-02-31). */
function isIsoDay(value: string | null | undefined): value is string {
  if (!value || !ISO_DAY.test(value)) return false;
  const timestamp = Date.parse(`${value}T00:00:00Z`);
  return Number.isFinite(timestamp) && new Date(timestamp).toISOString().slice(0, 10) === value;
}

const ISO_SPAN_RE = /\b(\d{4}-\d{2}-\d{2})\s*(?:(to|through)|([–—→-]))\s*(\d{4}-\d{2}-\d{2})\b/gi;
const ISO_DATE_RE = /\b(\d{4}-\d{2}-\d{2})\b/g;
const POLICY_REFUSAL_RE =
  /\b(?:policy|compliance|withheld|restricted|prohibited|forbidden|allowlist|cutoff|licensing|blocked by)\b/i;
const SEARCH_UNCONFIGURED_RE = new RegExp(
  [
    "search_api_unconfigured|TAVILY_API_KEY|CREDIT_OS_SEARCH_API_KEY",
    "CREDIT_OS_SEARCH_PROVIDER|CREDIT_OS_TAVILY_SEARCH_DEPTH",
    String.raw`(?:search|api)\s*key\s*(?:is\s*)?(?:not\s+(?:set|configured)|missing|absent)`,
    String.raw`not\s+configured\s+for\s+this\s+run`,
  ].join("|"),
  "i",
);
const BARE_REFUSED_RE = /\bevery query was refused\b/i;
const SEARCH_TOOL_FALLBACK_RE = /;\s*use\s+sec_[a-z0-9_,\sor]+/gi;

function formatNewsDates(text: string): string {
  return text
    .replace(
      ISO_SPAN_RE,
      (_, start: string, word: string | undefined, dash: string | undefined, end: string) => {
        const from = periodLabel(start, { kind: "as-of" });
        const to = periodLabel(end, { kind: "as-of" });
        return word ? `${from} ${word.toLowerCase()} ${to}` : `${from}${dash ?? "–"}${to}`;
      },
    )
    .replace(ISO_DATE_RE, (iso) => periodLabel(iso, { kind: "as-of" }));
}

const UNCONFIGURED_SEARCH_NOTE = "Live news search was not configured for this run.";

function isUnconfiguredSearchReason(text: string): boolean {
  if (SEARCH_UNCONFIGURED_RE.test(text)) return true;
  if (POLICY_REFUSAL_RE.test(text)) return false;
  return BARE_REFUSED_RE.test(text);
}

function normalizeSearchText(text: string): string {
  const scrubbed = text.replace(SEARCH_TOOL_FALLBACK_RE, "").trim();
  if (!SEARCH_UNCONFIGURED_RE.test(scrubbed) && !BARE_REFUSED_RE.test(scrubbed)) {
    return scrubbed;
  }
  const sentences = scrubbed.split(/(?<=[.!?])\s+/);
  const kept: string[] = [];
  for (const sentence of sentences) {
    if (isUnconfiguredSearchReason(sentence)) {
      if (!kept.includes(UNCONFIGURED_SEARCH_NOTE)) kept.push(UNCONFIGURED_SEARCH_NOTE);
    } else if (sentence) {
      kept.push(sentence);
    }
  }
  return kept.join(" ");
}

/** Strips opaque news_pack / web IDs, URLs, closing Bloomberg codes, and methodology codes. */
function cleanNewsText(raw: string, pathway?: string | null, fallback = "See Evidence"): string {
  const cleaned = formatNewsDates(normalizeSearchText(stripOpaqueTokens(raw)));
  const read = readerText(withoutProseInstrumentCodes(cleaned), pathway).trim();
  if (!read) return fallback;
  if (!containsReference(read) && !carriesUnreadId(read)) return read;
  const safeWords = withoutReferences(read).trim();
  if (safeWords && !containsReference(safeWords) && !carriesUnreadId(safeWords)) return safeWords;
  return fallback;
}

/** Strips inline opaque citations while keeping surrounding prose grammatical. */
function stripOpaqueTokens(raw: string): string {
  const compact = withoutEmailHeaders(raw)
    .replace(INLINE_OPAQUE_PATTERN, "")
    .replace(PORTAL_HOST, "")
    .replace(/\s+/g, " ")
    .replace(/\[ *(?:[,;] *)*\]|\( *(?:[,;] *)*\)/g, "")
    .replace(/ +/g, " ")
    .replace(/ +([,.;:)\]])/g, "$1")
    .replace(/([([]) +/g, "$1")
    .replace(/[,;] *(?=[,;])/g, "")
    .replace(/[,;:]+(?=\.)/g, "");
  let end = compact.length;
  while (end > 0 && " ,;:(".includes(compact.charAt(end - 1))) end -= 1;
  return compact.slice(0, end).trimStart();
}

/** Cleans a narrative paragraph or lead line for non-Evidence reader views. */
function cleanNewsProse(raw: string, pathway?: string | null): string | null {
  const stripped = stripOpaqueTokens(raw).replaceAll("**", "").replaceAll("`", "").trim();
  if (!stripped) return null;
  const cleaned = formatNewsDates(normalizeSearchText(stripped));
  const read = readerText(withoutProseInstrumentCodes(cleaned), pathway).trim();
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
    const match = WINDOW_PATTERN.exec((row.cells[notesAt] ?? "").replace(/\s+/g, " "));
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
      const match = WINDOW_PATTERN.exec(block.text.replace(/\s+/g, " "));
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
  const fromEvidence = publishedNewsPack(run)?.windowLabel.trim();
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

function statedRowGap(event: string, date: string): string | null {
  if (STATED_GAP.test(event)) return event;
  return STATED_GAP.test(date) ? date : null;
}

function parseTimeline(entry: OutputEntry, pathway?: string | null): NewsRows<NewsTimelineEvent> {
  const section = sectionByHeading(entry.sections, /^Credit event timeline$/i);
  const table = tableInSection(section);
  if (!table || table.rows.length === 0) return { items: [], statedGaps: [] };
  const dateAt = columnIndex(table.headers, /^date$/i);
  const pillarAt = columnIndex(table.headers, /^pillar$/i);
  const eventAt = columnIndex(table.headers, /^event$/i);
  const dirAt = columnIndex(table.headers, /^direction$/i);
  const corrAt = columnIndex(table.headers, /^corroboration$/i);
  const items: NewsTimelineEvent[] = [];
  const statedGaps: StatedGap[] = [];
  for (const row of table.rows) {
    const rawDate = (dateAt >= 0 ? row.cells[dateAt] : row.cells[0])?.trim() ?? "";
    const rawEvent = (eventAt >= 0 ? row.cells[eventAt] : row.cells[2])?.trim() ?? "";
    const gap = statedRowGap(rawEvent, rawDate);
    if (gap) {
      statedGaps.push({ text: cleanNewsText(gap, pathway), line: row.line });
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
        "Not stated",
      ),
      corroboration: cleanNewsText(
        (corrAt >= 0 ? row.cells[corrAt] : row.cells[4]) ?? "",
        pathway,
        "Not stated",
      ),
      line: row.line,
    });
  }
  return { items, statedGaps };
}

const RELEVANCE_LABEL: Record<string, string> = {
  Wall: "Maturity wall",
  Cost: "Cost-related event",
  Rating: "Rating-related event",
};

function parseCatalysts(entry: OutputEntry, pathway?: string | null): NewsRows<NewsCatalystItem> {
  const section = sectionByHeading(entry.sections, /^Events:\s*Issuer news catalysts$/i);
  const table = tableInSection(section);
  if (!table) return { items: [], statedGaps: [] };
  const eventMeta = entry.output.events?.find(({ table: line }) => line === table.line);
  const statedGaps: StatedGap[] = [];
  const withheld = withheldReason(entry);
  if (withheld) statedGaps.push({ text: withheld, line: table.line });
  if (typeof eventMeta?.gap === "string" && eventMeta.gap.trim()) {
    statedGaps.push({ text: cleanNewsText(eventMeta.gap, pathway), line: table.line });
  }
  if (!identifiesEachRow(table)) {
    statedGaps.push({ text: UNIDENTIFIED_EVENT_ROWS, line: table.line });
    return { items: [], statedGaps };
  }
  const items: NewsCatalystItem[] = [];
  for (const row of table.rows) {
    const rawDate = (row.cells[0] ?? "").trim();
    const rawEvent = (row.cells[3] ?? "").trim();
    const gap = statedRowGap(rawEvent, rawDate);
    if (gap) statedGaps.push({ text: cleanNewsText(gap, pathway), line: row.line });
    if (gap || withheld) continue;
    const rawStatus = (row.cells[4] ?? "").trim();
    const rawRel = (row.cells[6] ?? "").trim();
    const relText = RELEVANCE_LABEL[rawRel] ?? rawRel;
    items.push({
      dateLabel: isIsoDay(rawDate)
        ? periodLabel(rawDate, { kind: "event" })
        : cleanNewsText(rawDate, pathway, "Undated"),
      precision: cleanNewsText(row.cells[1] ?? "", pathway, ""),
      event: cleanNewsText(rawEvent, pathway),
      status: cleanNewsText(rawStatus, pathway, "Not stated"),
      relevance: cleanNewsText(relText, pathway, ""),
      line: row.line,
    });
  }
  return { items, statedGaps };
}

function parseCoverage(table: Table | undefined, pathway?: string | null): NewsCoverageLane[] {
  if (!table) return [];
  const laneAt = columnIndex(table.headers, /^lane$/i);
  const statusAt = columnIndex(table.headers, /^status$/i);
  const admittedAt = columnIndex(table.headers, /^admitted/i);
  const notesAt = columnIndex(table.headers, /^notes$/i);
  return table.rows.map((row) => {
    const rawStatusCell = (statusAt >= 0 ? row.cells[statusAt] : row.cells[1]) ?? "";
    const rawNotesCell = (notesAt >= 0 ? row.cells[notesAt] : row.cells[3]) ?? "";
    const rawCombined = `${rawStatusCell} ${rawNotesCell}`;
    const unconfigured = isUnconfiguredSearchReason(rawCombined);
    const rawStatus = cleanNewsText(rawStatusCell, pathway, "Unknown");
    const notes = cleanNewsText(rawNotesCell, pathway, "Details in Evidence.");
    const policyRefused =
      !unconfigured &&
      POLICY_REFUSAL_RE.test(rawCombined) &&
      /refus|block|withheld/i.test(rawCombined);
    const status = unconfigured
      ? "Not configured"
      : policyRefused && /^refused$/i.test(rawStatus.trim())
        ? "Policy refusal"
        : rawStatus;
    return {
      lane: cleanNewsText(
        (laneAt >= 0 ? row.cells[laneAt] : row.cells[0]) ?? "",
        pathway,
        "Source lane",
      ),
      status,
      admitted: cleanNewsText(
        (admittedAt >= 0 ? row.cells[admittedAt] : row.cells[2]) ?? "",
        pathway,
        "",
      ),
      notes,
      line: row.line,
    };
  });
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
        severity: cleanNewsText(severity, pathway, ""),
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
  const asOfRaw = run.asOf ?? publishedNewsPack(run)?.asOf ?? null;
  const effectiveAsOf = isIsoDay(asOfRaw) ? asOfRaw : null;
  return {
    entry,
    windowLabel: resolveWindowLabel(run, entry, coverageTable),
    effectiveAsOf,
    frozenDate: effectiveAsOf ? shortAsOfDate(effectiveAsOf) : null,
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
export function overviewNewsEvents(model: NewsModel): NewsTimelineEvent[] {
  const cutoff = model.effectiveAsOf;
  if (cutoff === null) return [];
  return model.timeline.items
    .filter(
      (item): item is NewsTimelineEvent & { isoDate: string } =>
        item.isoDate !== null && item.isoDate <= cutoff,
    )
    .sort((a, b) => b.isoDate.localeCompare(a.isoDate))
    .slice(0, 3);
}

export function newsParagraphParts(block: TextBlock, pathway?: string | null) {
  const finding = readFinding(withoutEmailHeaders(block.text));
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
