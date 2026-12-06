import { useCallback, useMemo } from "react";
import type { PaletteDestination } from "../../clean-sheet/CommandPalette";
import { LIBRARY_ADDRESS } from "./ahead";
import { groupIssuers } from "./libraryRows/group";
import { libraryQuickItems } from "./libraryTable/quickItems";
import type { LibraryIndex } from "./publishedReport";
import { useResource } from "./useResource";
import { availableColumnsForMode, SCREENER_PACKS } from "./workbench/screenerPacks";

type PaletteRead = { items: readonly PaletteDestination[]; failed?: string };
const EMPTY_READ: PaletteRead = { items: [] };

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
  return records(field(payload, "screens")).flatMap(({ id, name }) => {
    if (typeof id !== "string" || typeof name !== "string") return [];
    return [
      {
        id: `saved-view-${id}`,
        label: name,
        href: `/coverage?view=${encodeURIComponent(id)}`,
        group: "Saved Views",
        keywords: "saved view coverage",
      },
    ];
  });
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

const field = (value: unknown, key: string): unknown => (isRecord(value) ? value[key] : undefined);
const records = (value: unknown): Record<string, unknown>[] =>
  Array.isArray(value) ? value.filter(isRecord) : [];

async function fetchItems(
  url: string,
  label: string,
  parse: (payload: unknown) => PaletteDestination[],
  signal: AbortSignal,
): Promise<PaletteRead> {
  try {
    const response = await fetch(url, { cache: "no-store", signal });
    if (response.status === 404) return EMPTY_READ;
    if (!response.ok) throw new Error(`HTTP ${String(response.status)}`);
    const payload: unknown = await response.json();
    return signal.aborted ? EMPTY_READ : { items: parse(payload) };
  } catch (error: unknown) {
    // Fail-open isolated: a transient bridge failure keeps shell navigation and static search working.
    if (signal.aborted) return EMPTY_READ;
    console.warn(`CommandPalette failed to load ${label}`, error);
    return { items: EMPTY_READ.items, failed: label };
  }
}

function readWatchlistItems(payload: unknown): PaletteDestination[] {
  const items: PaletteDestination[] = [];
  for (const entry of records(field(payload, "watchlists"))) {
    if (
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
  const first: unknown = Array.isArray(story.issuers) ? story.issuers[0] : undefined;
  if (isRecord(first) && typeof first.id === "string") {
    return `/signal#/signal/main/issuer/${encodeURIComponent(first.id)}`;
  }
  return "/signal#/signal/main/feed/latest";
}

function readSignalHeadlineItems(payload: unknown): PaletteDestination[] {
  const scene = records(field(payload, "scenes")).find((scene) => scene.id === "main");
  const feed = field(scene?.snapshot, "feed");
  const items: PaletteDestination[] = [];
  for (const story of records(field(feed, "stories"))) {
    if (typeof story.id !== "string" || typeof story.headline !== "string") continue;
    const headline = story.headline.trim();
    if (!headline) continue;
    const sourceName =
      isRecord(story.source) && typeof story.source.name === "string" ? story.source.name : "";
    const kindLabel = typeof story.kindLabel === "string" ? story.kindLabel : "";
    const time = typeof story.time === "string" ? story.time : "";
    const rawTags: readonly unknown[] = Array.isArray(story.tags) ? story.tags : [];
    const tags = rawTags.filter((tag): tag is string => typeof tag === "string");
    const issuerNames = records(story.issuers).flatMap(({ name }) =>
      typeof name === "string" ? [name] : [],
    );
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

type PaletteSource = readonly [
  url: string,
  label: string,
  parse: (payload: unknown) => PaletteDestination[],
];
const WATCHLISTS = ["/connected/watchlists", "watchlists", readWatchlistItems] as const;
const VIEWS = ["/connected/screens?schema=2", "saved views", readSavedViewItems] as const;
const SIGNAL = [
  "/signal/api/snapshot?format=2",
  "Signal headlines",
  readSignalHeadlineItems,
] as const;
const ISSUERS = [LIBRARY_ADDRESS, "library issuers", readLibraryIssuerItems] as const;

function usePaletteFetch(enabled: boolean, source: PaletteSource): PaletteRead {
  const load = useCallback(
    (signal: AbortSignal) =>
      enabled ? fetchItems(...source, signal) : Promise.resolve(EMPTY_READ),
    [enabled, source],
  );
  const { value } = useResource(load);
  return enabled ? (value ?? EMPTY_READ) : EMPTY_READ;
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
}) {
  const canWatchlists = !readOnly && !preview;
  const canSignal = hasSignal && !readOnly;
  const onEvidenceTab =
    routeKind === "library" &&
    new URLSearchParams(window.location.search).get("tab") === "evidence";
  const needsIssuers = routeKind !== "library" || onEvidenceTab;

  const watchlists = usePaletteFetch(open && canWatchlists, WATCHLISTS);
  const views = usePaletteFetch(open && canWatchlists, VIEWS);
  const headlines = usePaletteFetch(open && canSignal, SIGNAL);
  const issuers = usePaletteFetch(open && needsIssuers, ISSUERS);

  return useMemo(() => {
    const reads = [watchlists, views, headlines, issuers];
    const failed = reads.flatMap(({ failed }) => (failed ? [failed] : []));
    return {
      items: [...COVERAGE_ITEMS, EVIDENCE_ITEM, ...reads.flatMap(({ items }) => items)],
      notice: failed.length
        ? `Some search results could not be loaded (${failed.join(", ")}).`
        : undefined,
    };
  }, [watchlists, views, headlines, issuers]);
}
