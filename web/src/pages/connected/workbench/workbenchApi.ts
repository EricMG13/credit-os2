import { requestAhead } from "../ahead";
import type {
  CoverageApiError,
  CoverageEnvelope,
  MetaPayload,
  QueryPayload,
  QuerySpec,
} from "./workbenchTypes";
export const COVERAGE_META_ADDRESS = "/connected/coverage/meta";
export class CoverageHttpError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly currentRevision?: string,
    readonly retryAfter?: string,
  ) {
    super(message);
  }

  get expired() {
    return this.status === 410 && this.code === "snapshot_expired";
  }
  get busy() {
    return this.status === 503 && this.code === "service_busy";
  }
}
async function read<T>(response: Response, signal?: AbortSignal): Promise<CoverageEnvelope<T>> {
  signal?.throwIfAborted();
  if (response.ok) return (await response.json()) as CoverageEnvelope<T>;
  const body = (await response.json().catch((error: unknown) => {
    if (error instanceof SyntaxError) return null;
    throw error;
  })) as Partial<CoverageApiError> | null;
  throw new CoverageHttpError(
    response.status,
    body?.error ?? "",
    body?.message ?? "Coverage could not be loaded.",
    body?.currentRevision ?? undefined,
    response.headers.get("Retry-After") ?? undefined,
  );
}
export async function fetchCoverageMeta(signal = new AbortController().signal) {
  signal.throwIfAborted();
  return read<MetaPayload>(await requestAhead(COVERAGE_META_ADDRESS, signal), signal);
}
async function runCoverageQuery(spec: QuerySpec, signal?: AbortSignal) {
  const response = await fetch("/connected/coverage/query", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(spec),
    cache: "no-store",
    signal,
  });
  return read<QueryPayload>(response, signal);
}
export async function queryWithRevisionRecovery(
  spec: QuerySpec,
  onRevisionRefresh: (revision: string, meta?: CoverageEnvelope<MetaPayload>) => void,
  signal?: AbortSignal,
) {
  try {
    return await runCoverageQuery(spec, signal);
  } catch (error) {
    if (!(error instanceof CoverageHttpError && error.expired)) throw error;
    const meta = error.currentRevision ? undefined : await fetchCoverageMeta(signal);
    const revision = meta?.snapshotRevision ?? error.currentRevision;
    signal?.throwIfAborted();
    if (!revision) throw error;
    onRevisionRefresh(revision, meta);
    return runCoverageQuery({ ...spec, snapshotRevision: revision }, signal);
  }
}
