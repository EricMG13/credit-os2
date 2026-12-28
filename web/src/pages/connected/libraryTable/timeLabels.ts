export const shortPathway = (label: string) =>
  label
    .replace(/ (?:credit assessment|credit snapshot|selection)$/i, "")
    .replace("Credit screening", "Screening");

export const ordinal = (n: number) => {
  const rule = new Intl.PluralRules("en", { type: "ordinal" }).select(n);
  return `${String(n)}${rule === "one" ? "st" : rule === "two" ? "nd" : rule === "few" ? "rd" : "th"}`;
};
const utcTime = (at: string | null | undefined, seconds: boolean) => {
  const ms = at ? Date.parse(at) : Number.NaN;
  return Number.isFinite(ms)
    ? `${new Date(ms).toISOString().slice(11, seconds ? 19 : 16)} UTC`
    : "";
};

export function disambiguateTimes<T>(
  items: readonly T[],
  sameGroup: (a: T, b: T) => boolean,
  publishedAtOf: (item: T) => string | null | undefined,
  extraKeyOf: (item: T, same: readonly T[], time: string) => string,
) {
  const rows = items.map((item) => {
    const same = items.filter((other) => sameGroup(item, other));
    const collides = same.length > 1;
    const withTime = same.filter((other) => Boolean(utcTime(publishedAtOf(other), false)));
    const times = new Set(withTime.map((other) => utcTime(publishedAtOf(other), false)));
    const time = collides ? utcTime(publishedAtOf(item), times.size < withTime.length) : "";
    const key = extraKeyOf(item, same, time);
    return { item, same, collides, time, key };
  });
  const seen = new Map<string, number>();
  return rows.map(({ item, same, collides, time, key }) => {
    const pos = (seen.get(key) ?? 0) + 1;
    if (collides) seen.set(key, pos);
    const dup = collides && rows.filter((r) => r.key === key).length > 1;
    return { item, same, collides, time, dup, pos };
  });
}
