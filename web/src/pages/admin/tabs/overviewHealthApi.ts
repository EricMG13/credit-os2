import { request, RequestError } from "../../connected/api";

const STORES = [
  "accounts.db",
  "watchlists.db",
  "screens.db",
  "iq.db",
  "host_private.db",
  "library.db",
  "market.sqlite",
  "signal.db",
  "shared_catalog.db",
] as const;

const STORE_STATUSES = ["healthy", "unavailable", "not_configured", "degraded"] as const;
type ReportedStatus = (typeof STORE_STATUSES)[number];
type StoreStatus = ReportedStatus | "not_reported";
type StoreHealth = { name: (typeof STORES)[number]; status: StoreStatus };

export type K12HealthSummary = {
  status: "healthy" | "degraded" | "unhealthy";
  authorityComplete?: boolean;
  authorityRevision?: string | null;
  schemaMismatches: { store: string; reason: string }[];
  missingEditions: { revisionId: string; reason: string }[];
  ftsLag: { index: string; reason: string }[];
  pendingMarkers: { store: string; kind: string; count: number | null; reason?: string }[];
};

export type OverviewHealth = {
  stores: StoreHealth[];
  attention: StoreHealth[];
  release: { commit: string | null; profile: string | null };
  missingEndpoint: "overview" | "maintenance" | null;
  k12Health: K12HealthSummary | null;
};

const FORBIDDEN_COPY = /USD|Spend(?:s|ing)?|spent|\b(?:caps?|prices?)\b|cost-capped/i;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function opsText(value: unknown): string | null {
  if (typeof value !== "string" || FORBIDDEN_COPY.test(value)) return null;
  return value.trim() ? value : null;
}

function detailRows(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) return [];
  const entries: unknown[] = value;
  return entries.filter(isRecord);
}

function detailText(value: unknown): string {
  return opsText(value) ?? "Unavailable";
}

function readK12Health(value: unknown): K12HealthSummary | null {
  if (!isRecord(value)) return null;
  const { status, authorityComplete, authorityRevision } = value;
  if (status !== "healthy" && status !== "degraded" && status !== "unhealthy") return null;

  return {
    status,
    authorityComplete: typeof authorityComplete === "boolean" ? authorityComplete : undefined,
    authorityRevision: authorityRevision === undefined ? undefined : opsText(authorityRevision),
    schemaMismatches: detailRows(value.schemaMismatches).map(({ store, reason }) => ({
      store: detailText(store),
      reason: detailText(reason),
    })),
    missingEditions: detailRows(value.missingEditions).map(({ revisionId, reason }) => ({
      revisionId: detailText(revisionId),
      reason: detailText(reason),
    })),
    ftsLag: detailRows(value.ftsLag).map(({ index, reason }) => ({
      index: detailText(index),
      reason: detailText(reason),
    })),
    pendingMarkers: detailRows(value.pendingMarkers).flatMap(({ store, kind, count, reason }) => {
      if (
        count !== null &&
        !(typeof count === "number" && Number.isSafeInteger(count) && count >= 0)
      ) {
        return [];
      }
      return [
        {
          store: detailText(store),
          kind: detailText(kind),
          count,
          reason: count === null ? (opsText(reason) ?? undefined) : undefined,
        },
      ];
    }),
  };
}

function overviewStatuses(value: unknown): Map<string, unknown> {
  const statuses = new Map<string, unknown>();
  if (!Array.isArray(value)) return statuses;
  const entries: readonly unknown[] = value;
  for (const entry of entries) {
    if (isRecord(entry) && typeof entry.name === "string") statuses.set(entry.name, entry.status);
  }
  return statuses;
}

function reportedStatus(value: unknown): ReportedStatus | undefined {
  return STORE_STATUSES.find((status) => status === value);
}

export function isMissingHealthEndpoint(error: unknown): boolean {
  return error instanceof RequestError && (error.status === 404 || error.status === 501);
}

type HealthEndpointResult =
  { data: Record<string, unknown>; error: null } | { data: null; error: Error };

async function readEndpoint(path: string): Promise<HealthEndpointResult> {
  try {
    const data = await request<unknown>(path);
    if (!isRecord(data)) throw new Error("Invalid health response");
    return { data, error: null };
  } catch (error) {
    if (error instanceof RequestError && (error.status === 401 || error.status === 403)) {
      throw error;
    }
    // Keep the other endpoint's data and mark this one missing in the health panel.
    return {
      data: null,
      error: error instanceof Error ? error : new Error("Health request failed", { cause: error }),
    };
  }
}

async function load(): Promise<OverviewHealth | null> {
  const [overviewResult, maintenanceResult] = await Promise.all([
    readEndpoint("/admin/api/overview"),
    readEndpoint("/admin/api/maintenance/status"),
  ]);
  if (overviewResult.error && maintenanceResult.error) {
    throw isMissingHealthEndpoint(overviewResult.error)
      ? maintenanceResult.error
      : overviewResult.error;
  }

  const overview = overviewResult.data;
  const maintenance = maintenanceResult.data;
  const missingEndpoint =
    overview === null ? "overview" : maintenance === null ? "maintenance" : null;
  const primary = overviewStatuses(overview?.stores);
  const fallback = isRecord(maintenance?.stores) ? maintenance.stores : null;
  const stores: StoreHealth[] = STORES.map((name) => ({
    name,
    status: reportedStatus(primary.get(name)) ?? reportedStatus(fallback?.[name]) ?? "not_reported",
  }));
  const details = isRecord(overview?.release) ? overview.release : null;
  const release = {
    commit: opsText(details?.commit)?.trim() ?? null,
    profile: opsText(details?.profile)?.trim() ?? null,
  };
  const k12Health = readK12Health(overview?.k12Health);
  const hasChecks = stores.some(({ status }) => status !== "not_reported");
  if (!missingEndpoint && !release.commit && !release.profile && !hasChecks && !k12Health)
    return null;

  return {
    stores,
    attention: stores.filter(({ status }) => status === "unavailable" || status === "degraded"),
    release,
    missingEndpoint,
    k12Health,
  };
}

export const overviewHealthApi = { load };
