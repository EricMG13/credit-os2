import { postJson, request, RequestError } from "../../connected/api";

const STORE_ZONES = {
  "accounts.db": "Private",
  "watchlists.db": "Private",
  "screens.db": "Private",
  "iq.db": "Private",
  "host_private.db": "Private",
  "library.db": "Shared",
  "market.sqlite": "Shared",
  "signal.db": "Shared",
  "shared_catalog.db": "Shared",
} as const;

const STORE_STATUSES = ["healthy", "unavailable", "not_configured", "degraded"] as const;
type StoreStatus = (typeof STORE_STATUSES)[number];

export type StoreDiagnostic = {
  store: string;
  zone: (typeof STORE_ZONES)[keyof typeof STORE_ZONES];
  status: StoreStatus;
};

export type MaintenanceAction =
  "backup" | "integrity-check" | "restore-drill" | "wal-checkpoint" | "gc" | "doctor";

export type MaintenanceReceipt = { message?: string; status?: string; log?: string };

type ScheduledJob = { name: string; schedule: string; next_run_at?: string };
type JobLog = { name: string; at: string; status: string; message?: string };
export type MaintenanceJobs = { schedule: ScheduledJob[]; logs: JobLog[] };

export type MaintenanceReply<T> = { kind: "ready"; value: T } | { kind: "unavailable" };

const BASE = "/admin/api/maintenance";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readStores(body: unknown): StoreDiagnostic[] {
  const stores = isRecord(body) ? body.stores : undefined;
  const invalid = "The server did not return the nine expected store statuses.";
  if (!isRecord(stores)) throw new Error(invalid);

  return Object.entries(STORE_ZONES).map(([store, zone]) => {
    const value = stores[store];
    const status = STORE_STATUSES.find((candidate) => candidate === value);
    if (status === undefined) throw new Error(invalid);
    return { store, zone, status };
  });
}

function readText(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value : undefined;
}

function readReceipt(body: unknown): MaintenanceReceipt {
  if (!isRecord(body)) throw new Error("The server returned no maintenance receipt.");
  const { ok } = body;
  const message = readText(body.message);
  const status = readText(body.status);
  const log = readText(body.log);
  if ((typeof ok === "boolean" && !ok) || status === "failed" || status === "error") {
    throw new Error(message ?? "The server reported that the operation failed.");
  }
  if (!message && !status && !log) throw new Error("The server returned no maintenance receipt.");
  return { message, status, log };
}

function readScheduleRow(value: unknown): ScheduledJob {
  if (isRecord(value) && typeof value.name === "string" && typeof value.schedule === "string") {
    return { name: value.name, schedule: value.schedule, next_run_at: readText(value.next_run_at) };
  }
  throw new Error("The server returned an unreadable job schedule.");
}

function readLogRow(value: unknown): JobLog {
  if (
    isRecord(value) &&
    typeof value.name === "string" &&
    typeof value.at === "string" &&
    typeof value.status === "string"
  ) {
    return {
      name: value.name,
      at: value.at,
      status: value.status,
      message: readText(value.message),
    };
  }
  throw new Error("The server returned an unreadable job log.");
}

function readRows<T>(value: unknown, readRow: (row: unknown) => T): T[] {
  if (value == null) return [];
  if (!Array.isArray(value)) throw new Error("The server returned unreadable maintenance jobs.");
  return (value as unknown[]).map(readRow);
}

function readJobs(body: unknown): MaintenanceJobs {
  if (!isRecord(body)) throw new Error("The server returned unreadable maintenance jobs.");
  return {
    schedule: readRows(body.schedule, readScheduleRow),
    logs: readRows(body.logs, readLogRow),
  };
}

async function callMaintenance<T>(
  endpoint: string,
  read: (body: unknown) => T,
  init?: RequestInit,
): Promise<MaintenanceReply<T>> {
  try {
    const body = await request<unknown>(`${BASE}/${endpoint}`, init);
    return { kind: "ready", value: read(body) };
  } catch (failure) {
    if (failure instanceof RequestError && (failure.status === 404 || failure.status === 501)) {
      return { kind: "unavailable" };
    }
    throw failure;
  }
}

export function getMaintenanceStatus() {
  return callMaintenance("status", readStores);
}

export function getMaintenanceJobs() {
  return callMaintenance("jobs", readJobs);
}

export function runMaintenanceAction(action: MaintenanceAction) {
  return callMaintenance(action, readReceipt, action === "doctor" ? undefined : postJson({}));
}
