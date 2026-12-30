import { postJson, request, RequestError } from "../../connected/api";
import { opsText } from "./overviewHealthApi";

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

type BackupSnapshot = { id: string; createdAt: string; verified: boolean };

export type MaintenanceMetadata = {
  backups?: BackupSnapshot[];
  lastVerifiedBackup?: { id: string; verifiedAt: string } | null;
  authorityState?: { complete: boolean; revision?: string | null } | null;
};

export type MaintenanceStatus = MaintenanceMetadata & { stores: StoreDiagnostic[] };

export type MaintenanceAction =
  "backup" | "integrity-check" | "restore-drill" | "wal-checkpoint" | "gc" | "doctor";

export type MaintenanceReceipt = { message?: string; status?: string; log?: string };

type ScheduledJob = { name: string; schedule: string; next_run_at?: string };
type JobLog = { name: string; at: string; status: string; message?: string };
export type MaintenanceJobs = MaintenanceMetadata & { schedule: ScheduledJob[]; logs: JobLog[] };

export type MaintenanceReply<T> = { kind: "ready"; value: T } | { kind: "unavailable" };

const BASE = "/admin/api/maintenance";
const BACKUP_ID = /^backup-(?!.*\.\.)[A-Za-z0-9._-]+$/u;
const BACKUP_TIMESTAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/u;
const UNREADABLE_BACKUP_METADATA = "The server returned unreadable backup metadata.";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readStores(stores: unknown): StoreDiagnostic[] {
  const invalid = "The server did not return the nine expected store statuses.";
  if (!isRecord(stores)) throw new Error(invalid);

  return Object.entries(STORE_ZONES).map(([store, zone]) => {
    const value = stores[store];
    const status = STORE_STATUSES.find((candidate) => candidate === value);
    if (status === undefined) throw new Error(invalid);
    return { store, zone, status };
  });
}

function readBackupId(value: unknown): string | null {
  return typeof value === "string" && BACKUP_ID.test(value) ? value : null;
}

export function backupDisplayLabel(id: string): string {
  return opsText(id) ?? "Verified backup (identifier hidden)";
}

function readBackupTimestamp(value: unknown): string | null {
  if (typeof value !== "string" || !BACKUP_TIMESTAMP.test(value)) return null;
  return Number.isFinite(Date.parse(value)) ? value : null;
}

function readBackup(value: unknown): BackupSnapshot {
  if (!isRecord(value) || typeof value.verified !== "boolean") {
    throw new Error(UNREADABLE_BACKUP_METADATA);
  }
  const id = readBackupId(value.id);
  const createdAt = readBackupTimestamp(value.createdAt);
  if (id === null || createdAt === null) throw new Error(UNREADABLE_BACKUP_METADATA);
  return { id, createdAt, verified: value.verified };
}

function readMetadata(body: Record<string, unknown>): MaintenanceMetadata {
  const { backups, lastVerifiedBackup, authorityState } = body;
  const metadata: MaintenanceMetadata = {};
  if (backups !== undefined) {
    if (!Array.isArray(backups)) throw new Error(UNREADABLE_BACKUP_METADATA);
    const rows: unknown[] = backups;
    metadata.backups = rows.map(readBackup);
  }
  if (lastVerifiedBackup === null) {
    metadata.lastVerifiedBackup = null;
  } else if (lastVerifiedBackup !== undefined) {
    if (!isRecord(lastVerifiedBackup)) throw new Error(UNREADABLE_BACKUP_METADATA);
    const id = readBackupId(lastVerifiedBackup.id);
    const verifiedAt = readBackupTimestamp(lastVerifiedBackup.verifiedAt);
    if (id === null || verifiedAt === null) throw new Error(UNREADABLE_BACKUP_METADATA);
    metadata.lastVerifiedBackup = { id, verifiedAt };
  }
  if (authorityState !== undefined) {
    metadata.authorityState =
      isRecord(authorityState) && typeof authorityState.complete === "boolean"
        ? { complete: authorityState.complete, revision: opsText(authorityState.revision) }
        : null;
  }
  return metadata;
}

function readStatus(body: unknown): MaintenanceStatus {
  const record = isRecord(body) ? body : {};
  return { stores: readStores(record.stores), ...readMetadata(record) };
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
    ...readMetadata(body),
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
    if (failure instanceof RequestError) {
      if (failure.status === 404 || failure.status === 501) return { kind: "unavailable" };
      if (
        endpoint === "restore-drill" &&
        failure.status === 500 &&
        failure.message === "restore_drill_audit_failed"
      ) {
        throw new Error(
          "The restore drill completed, but its audit record could not be saved. Reconcile the maintenance history before retrying.",
        );
      }
    }
    throw failure;
  }
}

export function getMaintenanceStatus(signal: AbortSignal) {
  return callMaintenance("status", readStatus, { signal });
}

export function getMaintenanceJobs(signal: AbortSignal) {
  return callMaintenance("jobs", readJobs, { signal });
}

export function runMaintenanceAction(
  action: MaintenanceAction,
  signal: AbortSignal,
  payload?: { reason?: string; backupId?: string },
) {
  if (action === "doctor") return callMaintenance(action, readReceipt, { signal });
  const body = payload
    ? {
        reason: payload.reason?.trim(),
        ...(payload.backupId ? { backup_id: payload.backupId } : {}),
      }
    : {};
  return callMaintenance(action, readReceipt, { ...postJson(body), signal });
}
