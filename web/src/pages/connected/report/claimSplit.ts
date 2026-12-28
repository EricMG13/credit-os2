import { plainText } from "../richText";

export type ClaimSplit = {
  headline: string | null;
  body: string;
  source: "lead" | "bold" | "sentence" | "plain";
};

// A dash is a separator only when it does not open a signed figure (`-$45m`, `–120bps`, `-(5)`).
const BOLD_OPEN = /^\*\*((?:(?!\*\*).)+)\*\*(\s*(?::|[—–-](?!\s*[\d$£€¥(]))\s*|\s+)(\S[\s\S]*)$/;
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
  // A dash set off by a space is a separator, not part of the headline; it is not left trailing.
  const spacedDash = /^\s+[—–-]/.test(boldMatch[2] ?? "");
  const suffix = sep && !spacedDash && !span.endsWith(sep) && !/[:—–-]$/.test(span) ? sep : "";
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
