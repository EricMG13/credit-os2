/**
 * Structured list helpers for Signal issuer aliases and topic keywords. Each entry is kept verbatim
 * (commas included) instead of joining and re-splitting on commas.
 */
export function addListEntry(items: readonly string[], draft: string): string[] {
  const entry = draft.trim();
  if (entry === "" || items.includes(entry)) return [...items];
  return [...items, entry];
}

export function removeListEntry(items: readonly string[], index: number): string[] {
  return items.filter((_, at) => at !== index);
}

export function commitListDraft(items: readonly string[], draft: string): string[] {
  return addListEntry(items, draft);
}
