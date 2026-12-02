import type { Filters, RatingBasis } from "./model";

/**
 * A saved screen: exactly the record R17-2 defines (`.superpowers/sdd/redo-r17/BRIEF.md`). The
 * service rejects unknown keys, so a record is written and read with these keys only.
 */
export type ScreenRecord = {
  id: string;
  name: string;
  owner: string;
  shared: boolean;
  deskDefault: boolean;
  view: "grid" | "scatter" | "trend";
  periodGroup: string | null;
  columns: string[];
  sort: { field: string; dir: "asc" | "desc" } | null;
  filters: {
    rating: { basis: RatingBasis; values: string[] } | null;
    sector: string[];
    /** Absent in a record stored before S6-C9; read as empty. */
    sectorL1?: string[];
    sectorL2?: string[];
    tenor: string[];
    /** `unit` is the unit the bounds are in, for a money or percent range (R16-10, R17-27). */
    ranges: Record<string, { min: string | null; max: string | null; unit?: string }>;
    trend: { field: string; span: "YoY" | "QoQ"; word: "better" | "worse" | "no change" } | null;
    pathway: string[];
    state: string[];
    news7d: boolean;
  };
  /**
   * The owner's alerts. A shared screen read by anyone else has no `notify` key at all (R17), so the
   * page never assumes one. A level's `field` is a numeric typed field id only, never dm, spread,
   * yield or liquidity.
   */
  notify?: {
    membership: boolean;
    levels: { field: string; op: "above" | "below"; level: string }[];
    news: boolean;
  };
};

export type ScreenView = {
  view: ScreenRecord["view"];
  periodGroup: string | null;
  columns: readonly string[];
  sort: ScreenRecord["sort"];
  filters: Filters;
};

const SCREENS_ADDRESS = "/connected/screens";

/** The saved screens the signed-in account may see; null when the service has none to offer (404). */
export async function listScreens(signal: AbortSignal): Promise<ScreenRecord[] | null> {
  const response = await fetch(SCREENS_ADDRESS, { cache: "no-store", signal });
  if (response.status === 404) {
    await response.body?.cancel();
    return null;
  }
  if (!response.ok) {
    await response.body?.cancel();
    throw new Error("Saved screens could not be loaded.");
  }
  const body = (await response.json()) as unknown;
  // R17a answers `{"screens": [...]}` (react_frontend/screens.py).
  const list = (body as { screens?: unknown } | null)?.screens;
  if (!Array.isArray(list)) throw new Error("Saved screens could not be read.");
  return list as ScreenRecord[];
}

/** The record for a screen the reader is looking at (no id or owner: the service gives them). */
export function recordOf(name: string, now: ScreenView): Omit<ScreenRecord, "id" | "owner"> {
  const { filters } = now;
  return {
    name,
    shared: false,
    deskDefault: false,
    view: now.view,
    periodGroup: now.periodGroup,
    columns: [...now.columns],
    sort: now.sort,
    filters: {
      rating: filters.ratings.length
        ? { basis: filters.ratingBasis, values: [...filters.ratings] }
        : null,
      sector: [...filters.sectors],
      sectorL1: [...filters.sectorL1],
      sectorL2: [...filters.sectorL2],
      tenor: [...filters.tenors],
      ranges: Object.fromEntries(
        Object.entries(filters.ranges).map(([key, range]) => [
          key,
          {
            min: range.min.trim() || null,
            max: range.max.trim() || null,
            ...(range.unit === undefined ? {} : { unit: range.unit }),
          },
        ]),
      ),
      trend: filters.trend,
      pathway: [...filters.pathways],
      state: [...filters.states],
      news7d: filters.news7d,
    },
    notify: { membership: false, levels: [], news: false },
  };
}

/** The filters a record stores, back as the page holds them (the search box is not stored). */
export function filtersOf(record: ScreenRecord, query: string): Filters {
  const { filters } = record;
  return {
    query,
    ratingBasis: filters.rating?.basis ?? "composite",
    ratings: filters.rating?.values ?? [],
    sectors: filters.sector,
    // A record stored before S6-C9 has no such key: the only permitted default.
    sectorL1: filters.sectorL1 ?? [],
    sectorL2: filters.sectorL2 ?? [],
    tenors: filters.tenor,
    ranges: Object.fromEntries(
      Object.entries(filters.ranges).map(([key, range]) => [
        key,
        {
          min: range.min ?? "",
          max: range.max ?? "",
          ...(range.unit === undefined ? {} : { unit: range.unit }),
        },
      ]),
    ),
    trend: filters.trend,
    pathways: filters.pathway,
    states: filters.state,
    news7d: filters.news7d,
  };
}

export async function saveScreen(
  record: Omit<ScreenRecord, "id" | "owner">,
): Promise<ScreenRecord> {
  const response = await fetch(SCREENS_ADDRESS, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(record),
  });
  if (!response.ok) {
    await response.body?.cancel();
    throw new Error("The screen could not be saved.");
  }
  return (await response.json()) as ScreenRecord;
}
