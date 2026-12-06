import { useCallback, useMemo } from "react";
import type { PaletteDestination } from "../../clean-sheet/CommandPalette";
import { LIBRARY_ADDRESS } from "./ahead";
import { groupIssuers } from "./libraryRows/group";
import { libraryQuickItems } from "./libraryTable/quickItems";
import type { LibraryIndex } from "./publishedReport";
import { useResource } from "./useResource";
import { availableColumnsForMode, SCREENER_PACKS } from "./workbench/screenerPacks";

const WATCHLISTS_ADDRESS = "/connected/watchlists";
const SIGNAL_SNAPSHOT_ADDRESS = "/signal/api/snapshot?format=2";
const SAVED_VIEWS_ADDRESS = "/connected/screens?schema=2";
const NO_ITEMS: readonly PaletteDestination[] = [];

const COVERAGE_ITEMS: readonly PaletteDestination[] = [
  {
    id: "coverage-screener",
    label: "Screener",
    href: "/coverage?lens=screener",
    group: "Coverage",
  },
  ...SCREENER_PACKS.map((pack) => ({
    id: `coverage-preset-${pack.id}`,
    label: pack.label,
    href: `/coverage?pack=${encodeURIComponent(pack.id)}`,
    group: "Coverage" as const,
    detail: "Coverage preset · Screener columns",
    keywords: `coverage preset screener ${pack.label}`,
  })),
  ...availableColumnsForMode("issuers")
    .filter((col) => col.group !== "Issuer" && !col.id.startsWith("cp2.factor."))
    .map((col) => ({
      id: `coverage-metric-${col.id}`,
      label: col.label,
      href: `/coverage?metric=${encodeURIComponent(col.id)}`,
      group: "Coverage" as const,
      detail: `Coverage metric · ${col.group}${col.unit ? ` (${col.unit})` : ""}`,
      keywords: `coverage metric screener ${col.group} ${col.unit ?? ""}`.trim(),
    })),
];

function readSavedViewItems(payload: unknown): PaletteDestination[] {
  if (!isRecord(payload) || !Array.isArray(payload.screens)) return [];
  const screens: readonly unknown[] = payload.screens;
  return screens.flatMap((view) =>
    isRecord(view) && typeof view.id === "string" && typeof view.name === "string"
      ? [
          {
            id: `saved-view-${view.id}`,
            label: view.name,
            href: `/coverage?view=${encodeURIComponent(view.id)}`,
            group: "Saved Views",
            keywords: "saved view coverage",
          },
        ]
      : [],
  );
}

const EVIDENCE_ITEM: PaletteDestination = {
  id: "evidence-hub-search",
  label: "Search sources & filings",
  href: "/?tab=evidence",
  group: "Evidence",
  detail: "Library Evidence Hub · Filter ingested source documents",
  keywords: "source filing document evidence hub provenance pdf",
};

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

async function fetchItems(
  url: string,
  label: string,
  signal: AbortSignal,
  parse: (payload: unknown) => PaletteDestination[],
): Promise<readonly PaletteDestination[]> {
  try {
    const response = await fetch(url, { cache: "no-store", signal });
    if (response.status === 404) return NO_ITEMS;
    if (!response.ok) throw new Error(`HTTP ${String(response.status)}`);
    const payload: unknown = await response.json();
    return signal.aborted ? NO_ITEMS : parse(payload);
  } catch (error: unknown) {
    // Fail-open isolated: a transient bridge failure keeps shell navigation and static search working.
    if (!signal.aborted) console.warn(`CommandPalette failed to load ${label}`, error);
    return NO_ITEMS;
  }
}

function readWatchlistItems(payload: unknown): PaletteDestination[] {
  if (!isRecord(payload) || !Array.isArray(payload.watchlists)) return [];
  const watchlists: readonly unknown[] = payload.watchlists;
  const items: PaletteDestination[] = [];
  for (const entry of watchlists) {
    if (
      !isRecord(entry) ||
      typeof entry.id !== "string" ||
      typeof entry.name !== "string" ||
      !Array.isArray(entry.items)
    ) {
      continue;
    }
    const kindLabel = entry.kind === "instruments" ? "Instruments" : "Issuers";
    const count = entry.items.length;
    items.push({
      id: `watchlist-${entry.id}`,
      label: entry.name,
      href: `/coverage?watchlist=${encodeURIComponent(entry.id)}`,
      group: "Watchlists",
      detail: `${kindLabel} watchlist · ${String(count)} ${count === 1 ? "item" : "items"}`,
      keywords: [
        "watchlist",
        kindLabel,
        entry.deskDefault === true ? "desk default" : "",
        entry.shared === true ? "shared" : "personal",
        entry.preset === true ? "preset" : "",
      ]
        .filter(Boolean)
        .join(" "),
    });
  }
  return items;
}

function headlineHref(story: Record<string, unknown>): string {
  if (
    isRecord(story.threadRef) &&
    typeof story.threadRef.groupId === "string" &&
    typeof story.threadRef.threadId === "string"
  ) {
    return `/signal#/signal/main/group/${encodeURIComponent(story.threadRef.groupId)}/thread/${encodeURIComponent(story.threadRef.threadId)}`;
  }
  const issuers: readonly unknown[] = Array.isArray(story.issuers) ? story.issuers : [];
  const first = issuers[0];
  if (isRecord(first) && typeof first.id === "string") {
    return `/signal#/signal/main/issuer/${encodeURIComponent(first.id)}`;
  }
  return "/signal#/signal/main/feed/latest";
}

function readSignalHeadlineItems(payload: unknown): PaletteDestination[] {
  if (!isRecord(payload) || !Array.isArray(payload.scenes)) return [];
  const scenes: readonly unknown[] = payload.scenes;
  const scene = scenes.find((s) => isRecord(s) && s.id === "main");
  if (!isRecord(scene) || !isRecord(scene.snapshot) || !isRecord(scene.snapshot.feed)) return [];
  if (!Array.isArray(scene.snapshot.feed.stories)) return [];
  const stories: readonly unknown[] = scene.snapshot.feed.stories;
  const items: PaletteDestination[] = [];
  for (const story of stories) {
    if (!isRecord(story) || typeof story.id !== "string" || typeof story.headline !== "string") {
      continue;
    }
    const headline = story.headline.trim();
    if (!headline) continue;
    const sourceName =
      isRecord(story.source) && typeof story.source.name === "string" ? story.source.name : "";
    const kindLabel = typeof story.kindLabel === "string" ? story.kindLabel : "";
    const time = typeof story.time === "string" ? story.time : "";
    const rawTags: readonly unknown[] = Array.isArray(story.tags) ? story.tags : [];
    const tags = rawTags.filter((tag): tag is string => typeof tag === "string");
    const rawIssuers: readonly unknown[] = Array.isArray(story.issuers) ? story.issuers : [];
    const issuerNames = rawIssuers
      .filter(
        (iss): iss is Record<string, unknown> => isRecord(iss) && typeof iss.name === "string",
      )
      .map((iss) => String(iss.name));
    items.push({
      id: `signal-headline-${story.id}`,
      label: headline,
      href: headlineHref(story),
      group: "Signal",
      detail: [kindLabel, sourceName, time].filter(Boolean).join(" · ") || "Signal headline",
      keywords: ["signal headline news", kindLabel, sourceName, ...tags, ...issuerNames]
        .filter(Boolean)
        .join(" "),
    });
  }
  return items;
}

function readLibraryIssuerItems(payload: unknown): PaletteDestination[] {
  if (
    !isRecord(payload) ||
    !isRecord(payload.catalogue) ||
    !Array.isArray(payload.catalogue.real) ||
    !isRecord(payload.workspace) ||
    !isRecord(payload.workspace.runs)
  ) {
    return [];
  }
  return libraryQuickItems(groupIssuers(payload as LibraryIndex));
}

function usePaletteFetch(
  enabled: boolean,
  url: string,
  label: string,
  parse: (payload: unknown) => PaletteDestination[],
): readonly PaletteDestination[] {
  const load = useCallback(
    (signal: AbortSignal) =>
      enabled ? fetchItems(url, label, signal, parse) : Promise.resolve(NO_ITEMS),
    [enabled, url, label, parse],
  );
  const { value } = useResource(load);
  return enabled ? (value ?? NO_ITEMS) : NO_ITEMS;
}

/**
 * Reader-projected global search bridge for `ConnectedApp`.
 * Skips `/connected/watchlists` in `readOnly` or Preview, and reads Signal headlines only when `hasSignal && !readOnly`.
 */
export function useGlobalPaletteItems({
  open,
  routeKind,
  readOnly,
  preview,
  hasSignal,
}: {
  open: boolean;
  routeKind: string;
  readOnly: boolean;
  preview: boolean;
  hasSignal: boolean;
}): readonly PaletteDestination[] {
  const canWatchlists = !readOnly && !preview;
  const canSignal = hasSignal && !readOnly;
  const needsIssuers = routeKind !== "library";

  const watchlists = usePaletteFetch(
    open && canWatchlists,
    WATCHLISTS_ADDRESS,
    "watchlists",
    readWatchlistItems,
  );
  const views = usePaletteFetch(
    open && canWatchlists,
    SAVED_VIEWS_ADDRESS,
    "saved views",
    readSavedViewItems,
  );
  const headlines = usePaletteFetch(
    open && canSignal,
    SIGNAL_SNAPSHOT_ADDRESS,
    "Signal headlines",
    readSignalHeadlineItems,
  );
  const issuers = usePaletteFetch(
    open && needsIssuers,
    LIBRARY_ADDRESS,
    "library issuers",
    readLibraryIssuerItems,
  );

  return useMemo(
    () => [...COVERAGE_ITEMS, EVIDENCE_ITEM, ...watchlists, ...views, ...headlines, ...issuers],
    [watchlists, views, headlines, issuers],
  );
}
