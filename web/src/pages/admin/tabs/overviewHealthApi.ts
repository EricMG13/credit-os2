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

export type OverviewHealth = {
  stores: StoreHealth[];
  attention: StoreHealth[];
  release: { commit: string | null; profile: string | null };
  missingEndpoint: "overview" | "maintenance" | null;
};

const FORBIDDEN_COPY = /USD|Spend(?:s|ing)?|spent|\b(?:caps?|prices?)\b|cost-capped/i;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function releaseText(value: unknown): string | null {
  if (typeof value !== "string" || FORBIDDEN_COPY.test(value)) return null;
  return value.trim() || null;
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
  const release = { commit: releaseText(details?.commit), profile: releaseText(details?.profile) };
  const hasChecks = stores.some(({ status }) => status !== "not_reported");
  if (!missingEndpoint && !release.commit && !release.profile && !hasChecks) return null;

  return {
    stores,
    attention: stores.filter(({ status }) => status === "unavailable" || status === "degraded"),
    release,
    missingEndpoint,
  };
}

export const overviewHealthApi = { load };
