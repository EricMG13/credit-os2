import { createContext } from "react";
import type { FeedEntries, FeedEntry } from "./FeedPage";
import { normalizeKey } from "./live/libraryBridge";

export type RunChangeItem = {
  runFolder: string;
  issuerKey: string;
  issuerName: string;
  runAsOf: string | null;
  pathwayLabel: string;
  bottomLine: string | null;
  qualifiers: string[];
  reportHref: string;
};

export type CovenantQuickFilterId = "all_flagged" | "breached" | "tight_headroom" | "waiver";
export type CovenantQuickFilter = {
  id: CovenantQuickFilterId;
  label: string;
  issuerKeys: string[];
};
export type SignalCompanionsData = {
  runChanges: RunChangeItem[];
  covenantQuickFilters: CovenantQuickFilter[];
  scopeIssuerKeys?: string[] | null;
  scope: string;
  options: { value: string; label: string }[];
  onScopeChange: (scope: string) => void;
  status?: string;
};

export const SignalCompanionsContext = createContext<SignalCompanionsData | null>(null);
export function feedScope(
  scope: readonly string[] | null,
  covenant: readonly string[] | null,
  linked?: ReadonlyMap<string, string>,
): ((entry: FeedEntry) => boolean) | null {
  if (scope === null && covenant === null) return null;
  const scopeKeys = scope === null ? null : new Set(scope);
  const covenantKeys = covenant === null ? null : new Set(covenant);
  return (entry) =>
    entry.kind === "story" &&
    entry.story.issuers.some((issuer) => {
      const key = linked?.get(normalizeKey(issuer.name)) ?? issuer.id;
      return (!scopeKeys || scopeKeys.has(key)) && (!covenantKeys || covenantKeys.has(key));
    });
}

export function scopedEntries(entries: FeedEntries, matches: ReturnType<typeof feedScope>) {
  if (matches === null) return entries;
  const keep = (list: FeedEntry[]) => list.filter(matches);
  const waiting = entries.waiting && keep(entries.waiting.entries);
  return {
    ...entries,
    top: keep(entries.top),
    latest: keep(entries.latest),
    older: keep(entries.older),
    waiting: waiting?.length ? { label: "New stories", entries: waiting } : null,
  };
}
