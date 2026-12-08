import {
  blocked,
  classifySections,
  methodNote,
  readParagraph,
  type Block,
  type OutputEntry,
  type Section,
  type Table,
} from "../publishedReport";
import { plainText } from "../richText";
import { readable } from "./moduleFrameModel";
import { heldInEvidence, readableTitle } from "./moduleRecordsModel";

export const DATA_MODULES_WITHOUT_FINDINGS: ReadonlySet<string> = new Set([
  "CP-0",
  "CP-PARSE",
  "CP-1C",
]);

export type ClaimSplit = {
  headline: string | null;
  body: string;
  source: "lead" | "bold" | "sentence" | "plain";
};

export type TextBlock = Extract<Block, { type: "text" }>;
type NarrativeBlock = TextBlock | Table;

interface CounterSection {
  section: Section;
  title: string;
  blocks: NarrativeBlock[];
}

export interface ModuleNarrative {
  keyFindings: NarrativeBlock[];
  counterSections: CounterSection[];
  sectionLines: Set<number>;
  inlineTableLines: Set<number>;
}

export interface CommentarySection {
  section: Section;
  title: string;
  paragraphs: TextBlock[];
  words: number;
}

const BOLD_OPEN = /^\*\*((?:(?!\*\*).)+)\*\*(\s*[:—–-]\s*|\s+)(\S[\s\S]*)$/;
const TOKEN_BEFORE_DOT = /([A-Za-z](?:\.[A-Za-z])*|[A-Za-z]+)$/;
const SINGLE_INITIAL = /(?:^|[\s.("“‘'])[A-Za-z]$/;
const SENTENCE_AFTER = /(["'”’)]*)\s+([A-Z0-9"“‘([$£€¥*])/y;
const ABBREVIATIONS = new Set([
  "u.s",
  "u.k",
  "e.u",
  "s.a",
  "n.v",
  "b.v",
  "a.g",
  "p.l.c",
  "plc",
  "inc",
  "ltd",
  "corp",
  "co",
  "l.p",
  "llc",
  "vs",
  "approx",
  "est",
  "e.g",
  "i.e",
  "cf",
  "no",
  "sr",
  "jr",
  "mr",
  "mrs",
  "ms",
  "dr",
  "st",
  "jan",
  "feb",
  "mar",
  "apr",
  "aug",
  "sep",
  "sept",
  "oct",
  "nov",
  "dec",
  "pp",
  "p",
  "cl",
  "sec",
  "fig",
  "fy",
  "q",
  "vol",
  "al",
  "etc",
  "bps",
  "mn",
  "bn",
  "mgmt",
  "adj",
  "incl",
  "excl",
]);

function isAbbreviationOrInitial(before: string): boolean {
  const token = TOKEN_BEFORE_DOT.exec(before)?.[1]?.toLowerCase();
  if (token && ABBREVIATIONS.has(token)) return true;
  return SINGLE_INITIAL.test(before);
}

function splitOpeningBold(trimmed: string): ClaimSplit | null {
  const boldMatch = BOLD_OPEN.exec(trimmed);
  if (!boldMatch) return null;
  const span = (boldMatch[1] ?? "").trim();
  const sep = (boldMatch[2] ?? "").trim();
  const rest = (boldMatch[3] ?? "").trim();
  const spanLen = plainText(span).length;
  if (spanLen < 6 || spanLen > 180 || plainText(rest).length === 0) return null;
  const suffix = sep && !span.endsWith(sep) && !/[:—–-]$/.test(span) ? sep : "";
  return { headline: `${span}${suffix}`, body: rest, source: "bold" };
}

function sentenceSplitIndex(normalized: string, punctIndex: number): number | null {
  const ch = normalized[punctIndex];
  if (ch !== "." && ch !== "!" && ch !== "?") return null;
  SENTENCE_AFTER.lastIndex = punctIndex + 1;
  const after = SENTENCE_AFTER.exec(normalized);
  if (!after) return null;
  if (ch === ".") {
    const prefix = normalized.slice(Math.max(0, punctIndex - 12), punctIndex);
    if (isAbbreviationOrInitial(prefix)) return null;
  }
  return punctIndex + 1 + (after[1] ?? "").length;
}

function splitOpeningSentence(trimmed: string): ClaimSplit | null {
  const normalized = trimmed.replace(/\s+/g, " ");
  let depth = 0;
  let inBold = false;
  let inCode = false;
  for (let i = 0; i < normalized.length; i += 1) {
    if (!inCode && normalized.startsWith("**", i)) {
      inBold = !inBold;
      i += 1;
      continue;
    }
    const ch = normalized[i];
    if (ch === "`") {
      inCode = !inCode;
      continue;
    }
    if (inCode) continue;
    if (ch === "(") {
      depth += 1;
      continue;
    }
    if (ch === ")") {
      depth = Math.max(0, depth - 1);
      continue;
    }
    if (depth !== 0 || inBold) continue;
    const splitAt = sentenceSplitIndex(normalized, i);
    if (splitAt === null) continue;
    const headline = normalized.slice(0, splitAt).trim();
    if (plainText(headline).length > 220) return null;
    const body = normalized.slice(splitAt).trim();
    if (plainText(body).length >= 15) {
      return { headline, body, source: "sentence" };
    }
  }
  return null;
}

/**
 * Partition an existing credit narrative paragraph into a visually promoted opening claim
 * (written Lead, opening Markdown bold clause, or opening sentence) and the remaining body.
 * Zero rewriting and zero dropped words or figures.
 */
export function splitClaim(rawBody: string, explicitLead?: string | null): ClaimSplit {
  const lead = explicitLead?.trim() ?? "";
  const trimmed = rawBody.trim();
  if (lead) {
    return { headline: lead, body: trimmed, source: "lead" };
  }
  return (
    splitOpeningBold(trimmed) ??
    splitOpeningSentence(trimmed) ?? { headline: null, body: trimmed, source: "plain" }
  );
}

const KEY_FINDINGS_RE = /^key findings$/i;
const COUNTER_HEADING_RE =
  /^(?:contrary evidence and what would change the view|against the view|what would change it)$/i;
const EXCLUDED_COMMENTARY_RE = /^(?:bottom line|limitations|confidence inputs)$/i;

function isNarrativeText(block: Block): block is TextBlock {
  return (
    block.type === "text" &&
    !methodNote(block.text) &&
    !block.text.trimStart().startsWith("```") &&
    readable(block)
  );
}

function isNarrativeBlock(block: Block): block is NarrativeBlock {
  return block.type === "table" || isNarrativeText(block);
}

function wordCount(paragraphs: readonly TextBlock[]): number {
  return paragraphs.reduce((total, block) => {
    const body = readParagraph(block.text).body.trim();
    return total + (body ? body.split(/\s+/).length : 0);
  }, 0);
}

/**
 * Extract Tier 1 narrative (`Key findings` and counter-case sections) and track consumed
 * section lines and inline table lines so `ModuleRecords` never double-renders them.
 */
export function moduleNarrative(entry: OutputEntry, pathway?: string | null): ModuleNarrative {
  const keyFindings: NarrativeBlock[] = [];
  const counterSections: CounterSection[] = [];
  const sectionLines = new Set<number>();
  const inlineTableLines = new Set<number>();

  if (entry.output.parseError || blocked(entry)) {
    return { keyFindings, counterSections, sectionLines, inlineTableLines };
  }

  for (const { section, role } of classifySections(entry.sections)) {
    if (role !== "finding" && role !== "passage") continue;
    const heading = section.heading.trim();
    const isKeyFindings = KEY_FINDINGS_RE.test(heading);
    const isCounter = COUNTER_HEADING_RE.test(heading);
    if (!isKeyFindings && !isCounter) continue;

    const blocks = section.blocks.filter(isNarrativeBlock);
    if (blocks.length === 0) continue;

    sectionLines.add(section.line);
    for (const block of blocks) {
      if (block.type === "table") inlineTableLines.add(block.line);
    }

    if (isKeyFindings) {
      keyFindings.push(...blocks);
    } else {
      counterSections.push({
        section,
        title: readableTitle(section.heading, "Counter-case", pathway),
        blocks,
      });
    }
  }

  return { keyFindings, counterSections, sectionLines, inlineTableLines };
}

/**
 * Extract Tier 2 `Analytical commentary` prose sections not already consumed by Tier 1,
 * module header, or fixed slots.
 */
export function moduleCommentary(
  entry: OutputEntry,
  consumedSectionLines: ReadonlySet<number>,
  pathway?: string | null,
): CommentarySection[] {
  if (entry.output.parseError || blocked(entry)) return [];

  const result: CommentarySection[] = [];
  for (const { section, role } of classifySections(entry.sections)) {
    if (role !== "finding" && role !== "passage") continue;
    if (consumedSectionLines.has(section.line)) continue;
    if (heldInEvidence(section.heading, role)) continue;
    if (EXCLUDED_COMMENTARY_RE.test(section.heading.trim())) continue;

    const paragraphs = section.blocks.filter(isNarrativeText);
    if (paragraphs.length === 0) continue;

    result.push({
      section,
      title: readableTitle(section.heading, "Untitled section", pathway),
      paragraphs,
      words: wordCount(paragraphs),
    });
  }
  return result;
}

/**
 * Whether an assessed non-data module owes a Tier 1 narrative gap because both
 * `Key findings` and counter-case sections are absent.
 */
export function moduleNeedsNarrativeGap(entry: OutputEntry, pathway?: string | null): boolean {
  if (
    DATA_MODULES_WITHOUT_FINDINGS.has(entry.output.module) ||
    entry.output.parseError ||
    blocked(entry)
  ) {
    return false;
  }
  const { keyFindings, counterSections } = moduleNarrative(entry, pathway);
  return keyFindings.length === 0 && counterSections.length === 0;
}
