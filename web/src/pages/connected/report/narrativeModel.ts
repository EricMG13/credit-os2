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
import { readable, type TextBlock } from "./moduleFrameModel";
import { heldInEvidence, readableTitle } from "./moduleRecordsModel";

export { splitClaim } from "./claimSplit";

export const DATA_MODULES_WITHOUT_FINDINGS: ReadonlySet<string> = new Set([
  "CP-0",
  "CP-PARSE",
  "CP-1C",
]);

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
