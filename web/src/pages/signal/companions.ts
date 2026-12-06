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
export function scopedEntries(
  entries: FeedEntries,
  scope: string[] | null | undefined,
  covenant: ReadonlySet<string> | null,
  linked?: ReadonlyMap<string, string>,
): FeedEntries {
  if (scope == null && covenant === null) return entries;
  const scopeKeys = scope == null ? null : new Set(scope);
  const keep = (list: FeedEntry[]) =>
    list.filter(
      (entry) =>
        entry.kind === "story" &&
        entry.story.issuers.some((issuer) => {
          const key = linked?.get(normalizeKey(issuer.name)) ?? issuer.id;
          return (!scopeKeys || scopeKeys.has(key)) && (!covenant || covenant.has(key));
        }),
    );
  const waiting = entries.waiting && keep(entries.waiting.entries);
  return {
    ...entries,
    top: keep(entries.top),
    latest: keep(entries.latest),
    older: keep(entries.older),
    waiting: waiting?.length ? { label: "New stories", entries: waiting } : null,
  };
}
