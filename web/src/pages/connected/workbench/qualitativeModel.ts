import { serviceText } from "../api";
import { plainText } from "../richText";
import type { QueryPayload, QueryRow } from "./workbenchTypes";

export const MAX_SEARCH = 200;
const WITHHELD_RE = /\b(?:withheld|excluded|not disclosed|not assessable(?=:))\b/i;
const EVENT_GAP_RE = /\b(?:withheld|not assessable(?=:))\b|^(?:excluded|not disclosed)\b/i;
const GAP_RE = /^(?:not supplied|not stated|not disclosed|unknown|tbd|n\/a)\b/i;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const clean = (t: string | null | undefined, pw?: string | null) =>
  t?.trim() ? serviceText(t.trim(), pw) : "";
const evCell = (row: Record<string, unknown>, key: string) => {
  const val = Object.entries(row).find(
    ([k]) => k.replaceAll(/[*_`]/g, "").trim().toLowerCase() === key,
  )?.[1];
  return typeof val === "string" ? val.trim() : "";
};
const countWord = (n: number, one: string, many = `${one}s`) =>
  `${String(n)} ${n === 1 ? one : many}`;
const cmpText = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

function compareDates(a: string, b: string): number {
  const [aIso, bIso] = [ISO_DATE_RE.test(a), ISO_DATE_RE.test(b)];
  if (aIso && bIso) return cmpText(a, b);
  if (aIso !== bIso) return aIso ? -1 : 1;
  const [ta, tb] = [Date.parse(a), Date.parse(b)];
  if (!Number.isNaN(ta) && !Number.isNaN(tb) && ta !== tb) return ta - tb;
  return cmpText(a, b);
}

function foldWithMap(text: string): { folded: string; starts: number[]; ends: number[] } {
  let folded = "";
  const starts: number[] = [];
  const ends: number[] = [];
  for (let i = 0; i < text.length;) {
    const cp = text.codePointAt(i) ?? 0;
    const step = cp > 0xffff ? 2 : 1;
    const ch = text.slice(i, i + step);
    const out = ch === "\u00df" || ch === "\u1e9e" ? "ss" : ch.toLowerCase();
    for (let j = 0; j < out.length; j++) {
      starts.push(i);
      ends.push(i + step);
    }
    folded += out;
    i += step;
  }
  return { folded, starts, ends };
}

export function matchSpans(text: string, terms: readonly string[]): [number, number][] {
  if (!text || !terms.length) return [];
  const { folded, starts, ends } = foldWithMap(text);
  const raw: [number, number][] = [];
  for (const term of terms) {
    const needle = foldWithMap(term).folded;
    if (!needle) continue;
    for (let p = folded.indexOf(needle); p !== -1; p = folded.indexOf(needle, p + needle.length)) {
      const [s, e] = [starts[p], ends[p + needle.length - 1]];
      if (s !== undefined && e !== undefined) raw.push([s, e]);
    }
  }
  raw.sort((a, b) => a[0] - b[0] || b[1] - a[1]);
  const out: [number, number][] = [];
  for (const [s, e] of raw) {
    const last = out.at(-1);
    if (!last || s > last[1]) out.push([s, e]);
    else if (e > last[1]) last[1] = e;
  }
  return out;
}

function toEntry(row: QueryRow, showRec: boolean) {
  const pw = row.pathway;
  const passages: string[] = [];
  const seen = new Set<string>();
  const add = (raw: string | null | undefined) => {
    const v = plainText(clean(raw, pw)).trim();
    if (v && !seen.has(v)) {
      seen.add(v);
      passages.push(v);
    }
  };
  for (const line of (row.qualitativeText ?? "").split(/\n+/)) add(line);
  const rc = row.runChanges;
  for (const t of [rc?.bottomLine, ...(rc?.keyFindings ?? []), ...(rc?.limitations ?? [])]) add(t);
  const rec = showRec && row.status === "proposed" ? row.finalRecommendation : null;
  const tag = (k: string, v: string | null | undefined): [string, string][] => {
    const val = clean(v, pw);
    return val ? [[k, val]] : [];
  };
  const tags = [
    ...tag("Posture", row.postureStatus),
    ...tag("Clearance", row.clearanceStatus),
    ...tag("Proposed", rec),
  ];
  const sec = clean(row.runSector ?? row.taxonomy?.l1 ?? row.taxonomy?.l2, pw);
  const unverified = row.runState === "Unverified";
  const stateLabel = clean(row.runState, pw);
  const meta = [sec, unverified ? "" : stateLabel].filter(Boolean).join(" · ");
  const name = clean(row.name, pw) || "–";
  const fields = [name, sec, stateLabel, ...tags.map(([, v]) => v), ...passages]
    .filter(Boolean)
    .map(plainText);
  const [key, traceId, haystack] = [
    row.issuerKey ?? row.key,
    row.traceId ?? null,
    foldWithMap(fields.join("\n")).folded,
  ];
  const runFolder = row.runFolder ?? null;
  return { key, name, runFolder, meta, unverified, tags, passages, fields, traceId, haystack };
}

function readEvent(ev: Record<string, unknown>) {
  const d = evCell(ev, "event date") || evCell(ev, "published");
  const [s, lbl, rel] = [evCell(ev, "status"), evCell(ev, "event"), evCell(ev, "credit relevance")];
  const withheld = WITHHELD_RE.test(s) || EVENT_GAP_RE.test(d) || EVENT_GAP_RE.test(lbl);
  const undated = !d || GAP_RE.test(d);
  return { d, s, lbl, rel: rel || "Catalyst", skip: withheld || undated, withheld };
}

type Item = Record<"id" | "date" | "issuerKey" | "issuerName" | "category" | "summary", string> & {
  runFolder: string | null;
};

function rowMilestones(
  r: QueryRow,
  stories: QueryPayload["signalStories"],
  showRec: boolean,
): Item[] {
  const [key, issuerName, pw] = [r.issuerKey ?? r.key, clean(r.name, r.pathway) || "–", r.pathway];
  const out: Item[] = [];
  const push = (id: string, dt: string | null | undefined, category: string, raw: string) => {
    const [date, summary] = [clean(dt, pw), clean(raw, pw)];
    if (date && !GAP_RE.test(date) && summary)
      out.push({
        id: `${key}:${id}`,
        date,
        issuerKey: key,
        issuerName,
        runFolder: r.runFolder ?? null,
        category,
        summary,
      });
  };
  const rec = showRec && r.status === "proposed" && r.finalRecommendation;
  const dec = [
    r.postureStatus && `Posture: ${r.postureStatus}`,
    r.clearanceStatus && `Clearance: ${r.clearanceStatus}`,
    rec && `Proposed: ${rec}`,
  ].filter(Boolean);
  const decTxt = dec.join(" · ") || `${r.runState || "Published"} review`;
  if (r.runAsOf) push("dec", r.runAsOf, dec.length ? "Decision" : "Review", decTxt);
  (r.events ?? []).forEach((ev, i) => {
    const { d, s, lbl, rel, skip } = readEvent(ev);
    if (lbl && !skip) push(`ev:${String(i)}`, d, clean(rel, pw) || rel, s ? `${lbl} · ${s}` : lbl);
  });
  (r.ratings ?? []).forEach((rt, i) => {
    const w = rt.watch ? ` (${rt.watch})` : "";
    push(`rt:${String(i)}`, rt.date, "Rating", `${rt.agency} ${rt.symbol}${w}`);
  });
  (r.covenants?.tests ?? []).forEach((t, i) => {
    const w = t.waiver_status ? ` · ${t.waiver_status}` : "";
    push(`cov:${String(i)}`, t.test_date, "Covenant", `${t.name || "Covenant test"}${w}`);
  });
  (stories?.[key]?.stories ?? []).forEach((s, i) => {
    push(`sig:${String(s.id ?? i)}`, s.date?.slice(0, 10), "Signal", s.headline || s.title || "");
  });
  return out;
}

export function buildQualitativeView(data: QueryPayload, search: string, showRec: boolean) {
  const rawTerms = foldWithMap(search.slice(0, MAX_SEARCH).trim())
    .folded.split(/\s+/)
    .filter(Boolean);
  const terms = Array.from(new Set(rawTerms));
  const all = data.rows.map((row) => ({ row, entry: toEntry(row, showRec) }));
  const shown = terms.length
    ? all.filter((x) => terms.every((t) => x.entry.haystack.includes(t)))
    : all;
  const totalPassages = all.reduce((n, { entry }) => n + entry.passages.length, 0);
  const countHits = (f: string) => matchSpans(f, terms).length;
  const hits = terms.length
    ? shown.reduce((s, { entry }) => s + entry.passages.filter((p) => countHits(p) > 0).length, 0)
    : 0;
  const hitLabel = countWord(hits, "matching passage");
  const status = terms.length
    ? [`${String(shown.length)} of ${String(all.length)} issuers`, hits > 0 && hitLabel]
        .filter(Boolean)
        .join(" · ")
    : `${countWord(all.length, "issuer")} · ${countWord(totalPassages, "passage")}`;
  const items = shown.flatMap(({ row }) => rowMilestones(row, data.signalStories, showRec));
  items.sort(
    (a, b) =>
      compareDates(a.date, b.date) || cmpText(a.issuerName, b.issuerName) || cmpText(a.id, b.id),
  );
  let [withheld, excludedSources, gaps] = [0, 0, 0];
  const restricted = new Set<string>();
  for (const r of data.rows) {
    const skipped = (r.events ?? []).map(readEvent).filter((e) => e.skip);
    withheld +=
      r.withheldEventCount != null
        ? r.withheldEventCount + skipped.filter((e) => !e.withheld).length
        : skipped.length;
    excludedSources += r.excludedSourceBearingCount ?? 0;
    const covGaps = (r.covenants?.tests ?? []).filter((t) => Boolean(t.gap_reason)).length;
    gaps +=
      Number(Boolean(r.scorecardGap)) + Number(Boolean(r.maturities?.coverage_24m_gap)) + covGaps;
    const reasons: string[] = [];
    if (r.runState === "Unverified" || r.runState === "Test preview")
      reasons.push(clean(r.runState, r.pathway));
    if (r.clearanceStatus && /restricted|fail/i.test(r.clearanceStatus))
      reasons.push(clean(r.clearanceStatus, r.pathway));
    if (reasons.length)
      restricted.add(`${clean(r.name, r.pathway) || "–"} (${reasons.join(" · ")})`);
  }
  const { unverified: u, preview: p, missing: m } = data.excludedCounts;
  const disclosures = [
    u + p + m > 0 &&
      `Excluded from default cohort metrics: ${String(u)} unverified, ${String(p)} preview, ${String(m)} missing.`,
    withheld > 0 &&
      `${countWord(withheld, "withheld, excluded, or undated catalyst event")} omitted from timeline.`,
    excludedSources > 0 &&
      `${countWord(excludedSources, "source-bearing passage")} withheld from reader prose (available in Trace).`,
    restricted.size > 0 &&
      `Restricted or unverified runs in scope: ${Array.from(restricted).join(", ")}.`,
    gaps > 0 &&
      `${countWord(gaps, "stated analytical gap")} where figures or schedules were withheld.`,
  ].filter((line): line is string => Boolean(line));
  const milestoneCount = countWord(items.length, "milestone");
  return { terms, shown, status, items, disclosures, milestoneCount };
}
