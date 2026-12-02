import type { PeriodGroups } from "./model";

const NO_END_DATE = "end date not stated";

/** Distinct issuers left out for "end date not stated" and in no group, by name then key. */
export function noEndDateIssuers(
  groups: PeriodGroups | undefined,
): { key: string; name: string }[] {
  if (!groups) return [];
  const members = new Set(
    groups.groups.flatMap((group) => group.members.map((member) => member.issuer)),
  );
  const found = new Map<string, string>();
  for (const entry of groups.leftOut) {
    if (entry.reason === NO_END_DATE && !members.has(entry.issuer))
      found.set(entry.issuer, entry.name);
  }
  const compare = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);
  return [...found]
    .map(([key, name]) => ({ key, name }))
    .sort((a, b) => compare(a.name, b.name) || compare(a.key, b.key));
}
