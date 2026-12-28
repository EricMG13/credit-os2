export function uniqueKey(seen: Map<string, number>, base: string): string {
  const occ = seen.get(base) ?? 0;
  seen.set(base, occ + 1);
  return `${base}|${String(occ)}`;
}
