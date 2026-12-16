// Pure override state helpers and slot key builders for editable Credit Snapshot text/term fields.
export interface ResolvedField {
  readonly value: string;
  readonly effective: string | null;
  readonly overridden: boolean;
}

type InputMap = Readonly<Record<string, string>>;
type CoreProfile = "company" | "sector" | "country" | "sponsors";
type RatingProfile = "moodys" | "sp" | "fitch" | "issuerFigi";

const FORBIDDEN_KEYS = new Set(["__proto__", "constructor", "prototype"]);
const MANAGED_PREFIXES = [
  "profile:",
  "assessment:",
  "narrative:",
  "catalyst:",
  "transaction|",
  "new-issue|",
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

export const canonicalInputs = (map: InputMap): Record<string, string> => copyCanonical(map);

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
export const catalystEventKey = (
  index: number,
  field: "date" | "event" | "relevance",
): string => `catalyst:event:${String(index)}:${field}`;
export const catalystTriggerKey = (index: number, field: "trigger" | "signal"): string =>
  `catalyst:trigger:${String(index)}:${field}`;
