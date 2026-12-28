/**
 * Structured list helpers for Signal issuer aliases and topic keywords. Each entry is kept verbatim
 * (commas included) instead of joining and re-splitting on commas.
 */
export function cleanListEntry(draft: string): string | null {
  const entry = draft.trim();
  return /[\p{L}\p{N}]/u.test(entry) ? entry : null;
}

export function addListEntry(items: readonly string[], draft: string): string[] {
  const entry = cleanListEntry(draft);
  if (entry === null || items.includes(entry)) return [...items];
  return [...items, entry];
}

export function removeListEntry(items: readonly string[], index: number): string[] {
  return items.filter((_, at) => at !== index);
}

export function commitListDraft(items: readonly string[], draft: string): string[] {
  return addListEntry(items, draft);
}
