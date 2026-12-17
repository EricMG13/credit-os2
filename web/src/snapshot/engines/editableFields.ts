// Pure override state helpers and slot key builders for editable Credit Snapshot text/term fields.
import type { SnapshotPayload } from "../types";

export interface ResolvedField {
  readonly value: string;
  readonly effective: string | null;
  readonly overridden: boolean;
}

type InputMap = Readonly<Record<string, string>>;
type RelativeValue = SnapshotPayload["relativeValue"];
type RvRow = RelativeValue["issuerRows"][number];
type CoreProfile = "company" | "sector" | "country" | "sponsors";
type RatingProfile = "moodys" | "sp" | "fitch" | "issuerFigi";

type CapField =
  | "name"
  | "currency"
  | "couponMargin"
  | "spreadBps"
  | "maturity"
  | "status"
  | "figi"
  | "rating"
  | "bid"
  | "ask";

export type RvGroup = "index" | "issuer" | "peer" | "valuation";
export type RvField = "name" | "ratings" | "maturity" | "margin" | "dm3y" | "bid" | "ask";

export interface RvLegacyMeta {
  readonly name: string;
  readonly figi: string;
  readonly legacyIndex: number;
}

interface EffectiveMid {
  readonly mid: string | null;
  readonly computed: boolean;
}

const FORBIDDEN_KEYS = new Set(["__proto__", "constructor", "prototype"]);
const LEGACY_CAP_FIELDS = new Set<string>(["figi", "rating", "bid", "ask"]);
const DECIMAL_RE = /^[+-]?(?:(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d*)?|\.\d+)$/u;
const MANAGED_PREFIXES = [
  "profile:",
  "assessment:",
  "narrative:",
  "catalyst:",
  "transaction|",
  "new-issue|",
  "cap:",
  "figi:",
  "rating:",
  "bid:",
  "ask:",
  "rv:",
  "rubric:",
] as const;

export const isForbiddenKey = (key: string): boolean => FORBIDDEN_KEYS.has(key);

export const hasForbiddenKey = (record: Readonly<Record<string, unknown>>): boolean =>
  Object.keys(record).some(isForbiddenKey);

const isManagedTextKey = (key: string): boolean =>
  MANAGED_PREFIXES.some((prefix) => key.startsWith(prefix));

function copyCanonical(entries: InputMap, omit?: (key: string) => boolean): Record<string, string> {
  const out: Record<string, string> = {};
  for (const key of Object.keys(entries).sort()) {
    const value = entries[key];
    if (!isForbiddenKey(key) && omit?.(key) !== true && value !== undefined) out[key] = value;
  }
  return out;
}

export function resolveField(
  inputs: InputMap,
  key: string,
  baseline: string | null,
): ResolvedField {
  if (isForbiddenKey(key) || !Object.hasOwn(inputs, key)) {
    return { value: baseline ?? "", effective: baseline, overridden: false };
  }
  const raw = inputs[key] ?? "";
  return { value: raw, effective: raw.trim() === "" ? null : raw, overridden: true };
}

export function setFieldOverride(
  inputs: InputMap,
  key: string,
  next: string,
  baseline: string | null,
): Record<string, string> {
  if (isForbiddenKey(key)) return copyCanonical(inputs);
  if (next === (baseline ?? "") || (baseline === null && next.trim() === "")) {
    return copyCanonical(inputs, (k) => k === key);
  }
  return copyCanonical({ ...copyCanonical(inputs), [key]: next });
}

export function resetFieldOverride(inputs: InputMap, key: string): Record<string, string> {
  return copyCanonical(inputs, (k) => k === key);
}

export const countTextOverrides = (inputs: InputMap): number =>
  Object.keys(inputs).filter((k) => isManagedTextKey(k) && !isForbiddenKey(k)).length;

export const clearManagedTextOverrides = (inputs: InputMap): Record<string, string> =>
  copyCanonical(inputs, isManagedTextKey);

export const hasEffectiveInputEdit = (inputs: InputMap): boolean =>
  Object.entries(inputs).some(
    ([k, v]) => !isForbiddenKey(k) && (isManagedTextKey(k) || v.trim() !== ""),
  );

export const profileKey = (field: CoreProfile | RatingProfile): string => `profile:${field}`;
export const shareholderKey = (index: number): string => `profile:shareholder:${String(index)}`;
export const assessmentKey = (label: string): string => `assessment:${label}`;
export const narrativeKey = (field: "businessDescription" | "recentPerformance"): string =>
  `narrative:${field}`;
export const narrativeItemKey = (kind: "strength" | "weakness", index: number): string =>
  `narrative:${kind}:${String(index)}`;
export const catalystEventKey = (index: number, field: "date" | "event" | "relevance"): string =>
  `catalyst:event:${String(index)}:${field}`;
export const catalystTriggerKey = (index: number, field: "trigger" | "signal"): string =>
  `catalyst:trigger:${String(index)}:${field}`;
export const capInstrumentKey = (id: string, field: CapField): string =>
  LEGACY_CAP_FIELDS.has(field) ? `${field}:${id}` : `cap:${id}:${field}`;
export const rvFieldKey = (group: RvGroup, index: number, field: RvField): string =>
  `rv:${group}:${String(index)}:${field}`;
export const rubricBasisKey = (factor: string): string => `rubric:basis:${factor}`;
const rvLegacyQuoteKey = (side: "bid" | "ask", meta: RvLegacyMeta): string =>
  `${side}:${meta.name}:${meta.figi}:${String(meta.legacyIndex)}`;

const legacyKey = (side: "bid" | "ask", meta: RvLegacyMeta | null): string | null =>
  meta === null ? null : rvLegacyQuoteKey(side, meta);

export const rvLegacyMeta = (row: RvRow, legacyIndex: number): RvLegacyMeta => ({
  name: row.name,
  figi: row.figures["FIGI"] ?? "",
  legacyIndex,
});

const isInertLegacyQuote = (saved: string | undefined, baseline: string | null): boolean =>
  saved !== undefined && saved.trim() === "" && (baseline ?? "").trim() === "";

export function canonicalInputs(
  inputs: InputMap,
  rv?: Pick<RelativeValue, "issuerRows" | "peerRows">,
): Record<string, string> {
  if (rv === undefined) return copyCanonical(inputs);
  const inert = new Set<string>();
  // Old RV keys used a shared issuer/peer ordinal. Keep a blank that cleared a run quote.
  [...rv.issuerRows, ...rv.peerRows].forEach((row, index) => {
    const meta = rvLegacyMeta(row, index);
    for (const side of ["bid", "ask"] as const) {
      const key = rvLegacyQuoteKey(side, meta);
      if (isInertLegacyQuote(inputs[key], row[side])) inert.add(key);
    }
  });
  return copyCanonical(inputs, (key) => inert.has(key));
}

export function resolveRvQuote(
  inputs: InputMap,
  group: RvGroup,
  index: number,
  side: "bid" | "ask",
  baseline: string | null,
  legacyMeta: RvLegacyMeta | null,
): ResolvedField {
  const key = rvFieldKey(group, index, side);
  const legacy = legacyKey(side, legacyMeta);
  if (!Object.hasOwn(inputs, key) && legacy !== null && Object.hasOwn(inputs, legacy)) {
    if (!isInertLegacyQuote(inputs[legacy], baseline)) {
      return resolveField(inputs, legacy, baseline);
    }
  }
  return resolveField(inputs, key, baseline);
}

export function setRvQuoteOverride(
  inputs: InputMap,
  group: RvGroup,
  index: number,
  side: "bid" | "ask",
  next: string,
  baseline: string | null,
  legacyMeta: RvLegacyMeta | null,
): Record<string, string> {
  const legacy = legacyKey(side, legacyMeta);
  const base = legacy === null ? inputs : copyCanonical(inputs, (k) => k === legacy);
  return setFieldOverride(base, rvFieldKey(group, index, side), next, baseline);
}

export function resetRvQuoteOverride(
  inputs: InputMap,
  group: RvGroup,
  index: number,
  side: "bid" | "ask",
  legacyMeta: RvLegacyMeta | null,
): Record<string, string> {
  const key = rvFieldKey(group, index, side);
  const legacy = legacyKey(side, legacyMeta);
  return copyCanonical(inputs, (k) => k === key || k === legacy);
}

function parseScaled(raw: string): { readonly scaled: bigint; readonly scale: number } | null {
  const trimmed = raw.trim();
  if (!DECIMAL_RE.test(trimmed)) return null;
  const clean = trimmed.replaceAll(",", "");
  const sign = clean.startsWith("-") ? -1n : 1n;
  const body = clean.startsWith("-") || clean.startsWith("+") ? clean.slice(1) : clean;
  const dot = body.indexOf(".");
  const intPart = dot === -1 ? body : body.slice(0, dot);
  const fracPart = dot === -1 ? "" : body.slice(dot + 1);
  return { scaled: sign * BigInt(`${intPart}${fracPart}`), scale: fracPart.length };
}

function formatScaled(quot: bigint, scale: number): string {
  const sign = quot < 0n ? "-" : "";
  const raw = (quot < 0n ? -quot : quot).toString();
  if (scale === 0) return `${sign}${raw}`;
  const padded = raw.padStart(scale + 1, "0");
  const split = padded.length - scale;
  return `${sign}${padded.slice(0, split)}.${padded.slice(split)}`;
}

export function computeEffectiveMid(
  bidEffective: string | null,
  askEffective: string | null,
  baselineMid: string | null,
  quoteOverridden: boolean,
): EffectiveMid {
  if (!quoteOverridden) return { mid: baselineMid, computed: false };
  if (bidEffective === null || askEffective === null) return { mid: null, computed: false };
  const bid = parseScaled(bidEffective);
  const ask = parseScaled(askEffective);
  if (bid === null || ask === null) return { mid: null, computed: false };
  const scale = Math.max(bid.scale, ask.scale);
  const sum =
    bid.scaled * 10n ** BigInt(scale - bid.scale) + ask.scaled * 10n ** BigInt(scale - ask.scale);
  const even = sum % 2n === 0n;
  const quot = even ? sum / 2n : (sum * 10n) / 2n;
  return { mid: formatScaled(quot, even ? scale : scale + 1), computed: true };
}
