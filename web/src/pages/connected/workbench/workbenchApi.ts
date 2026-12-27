import { useMemo, useRef } from "react";
import type { SaveCapabilityReply } from "../../iq/selectionTypes";
import { requestAhead } from "../ahead";
import { sessionEndedStore } from "../api";
import type {
  ComparePayload,
  CompareRequest,
  CoverageApiError,
  CoverageEnvelope,
  IssuerDetail,
  MetaPayload,
  QueryPayload,
  QueryRow,
  QuerySpec,
  RecRefSelector,
  SavedViewV2,
  SavedViewWritePayload,
  ScopeSelector,
  SeriesPayload,
  SeriesRequest,
  TracePage,
  Watchlist,
  WatchlistWritePayload,
} from "./workbenchTypes";
export const COVERAGE_META_ADDRESS = "/connected/coverage/meta";
const schemaHeaders = { "X-Coverage-Schema": "2" };
const screens = "/connected/screens";
const screenUrl = (id?: string) => `${screens}${id ? `/${encodeURIComponent(id)}` : ""}?schema=2`;
export type SaveRevision = { revisionToken?: string };
type SavedView = SavedViewV2 & SaveRevision & { selectionCreateOperationId?: string };
export type SaveWatchlist = Watchlist & SaveRevision;
export type CopySource = { copiedFromId?: string; copiedFromRevisionToken?: string };

export function useSaveCapability(collection: "screens" | "watchlists") {
  const pending = useRef<Promise<string> | undefined>(undefined);
  return useMemo(() => {
    const issue = async () => {
      const res = await fetch(`/connected/${collection}/save-capability`, { method: "POST" });
      return (await readJson<SaveCapabilityReply>(res)).createOperationId;
    };
    const clear = () => {
      pending.current = undefined;
    };
    const get = () => {
      if (pending.current) return pending.current;
      const request = issue();
      pending.current = request;
      void request.catch(() => {
        if (pending.current === request) clear();
      });
      return request;
    };
    return { get, clear, started: () => pending.current !== undefined };
  }, [collection]);
}

export async function listViewsCollection(
  signal?: AbortSignal,
): Promise<{ views: SavedView[]; saveAuthority: boolean } | null> {
  const res = await fetch(screenUrl(), { headers: schemaHeaders, signal, cache: "no-store" });
  if (res.status === 404) return null;
  const reply = await readJson<{ screens: SavedView[]; saveAuthority?: boolean }>(res, signal);
  if (!Array.isArray(reply.screens)) throw new Error("Invalid saved views response.");
  return { views: reply.screens, saveAuthority: Boolean(reply.saveAuthority) };
}
export async function listViews(signal?: AbortSignal) {
  return (await listViewsCollection(signal))?.views ?? null;
}
export async function saveView(
  view: SavedViewWritePayload & CopySource,
  edit?: SavedView,
  createOperationId?: string,
  saveAuthority = false,
) {
  const base = { ...view, revisionToken: undefined, selectionCreateOperationId: undefined };
  let payload: object;
  if (saveAuthority) {
    payload = edit
      ? { ...base, revision: undefined, expectedSourceRevision: edit.revisionToken }
      : { ...base, createOperationId };
  } else {
    const cleanBody = {
      ...base,
      copiedFromId: undefined,
      copiedFromRevisionToken: undefined,
    };
    payload = edit ? { ...cleanBody, revision: edit.revision } : cleanBody;
  }
  const res = await fetch(screenUrl(edit?.id), {
    method: edit ? "PUT" : "POST",
    headers: { ...schemaHeaders, "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return readJson<SavedView>(res);
}
export async function deleteView(id: string) {
  const res = await fetch(screenUrl(id), { method: "DELETE", headers: schemaHeaders });
  return readJson<{ deleted: string }>(res);
}
const watchlists = "/connected/watchlists";
const watchlistItem = (id: string) => `${watchlists}/${encodeURIComponent(id)}`;
export const watchlistBody = (
  body: WatchlistWritePayload & CopySource,
  revisionOrToken?: number | string,
  displayedView?: object,
) => {
  if (typeof revisionOrToken === "number") {
    return JSON.stringify({
      ...body,
      copiedFromId: undefined,
      copiedFromRevisionToken: undefined,
      revision: revisionOrToken,
    });
  }
  if (typeof revisionOrToken === "string") {
    return JSON.stringify({ ...body, expectedSourceRevision: revisionOrToken, displayedView });
  }
  return JSON.stringify({ ...body, displayedView });
};
export const watchlistsApi = {
  listCollection: async (
    signal?: AbortSignal,
  ): Promise<{ items: SaveWatchlist[]; saveAuthority: boolean } | null> => {
    const res = await fetch(watchlists, { cache: "no-store", signal });
    if (res.status === 404) {
      await res.body?.cancel();
      return null;
    }
    const reply = await readJson<{ watchlists: SaveWatchlist[]; saveAuthority?: boolean }>(
      res,
      signal,
    );
    if (!Array.isArray(reply.watchlists)) throw new Error("Invalid watchlist collection.");
    return { items: reply.watchlists, saveAuthority: Boolean(reply.saveAuthority) };
  },
  async save(body: string, id?: string, createOperationId?: string) {
    if (!id && createOperationId !== undefined) {
      body = JSON.stringify({
        ...(JSON.parse(body) as Record<string, unknown>),
        createOperationId,
      });
    }
    const res = await fetch(id ? watchlistItem(id) : watchlists, {
      method: id ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body,
    });
    return readJson<SaveWatchlist>(res);
  },
  async remove(id: string) {
    const res = await fetch(watchlistItem(id), { method: "DELETE" });
    return readJson<{ deleted: string }>(res);
  },
};
export const isEligibleRun = (row: QueryRow) =>
  !["Unverified", "Test preview"].includes(row.runState ?? "");

export function monitorSector(row: QueryRow, rvLoaded: boolean) {
  const sector = row.taxonomy?.l1?.trim();
  return (
    (rvLoaded && sector && sector !== "Unclassified" ? sector : row.runSector?.trim()) ||
    "Unclassified"
  );
}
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
async function readError(response: Response): Promise<never> {
  const body = (await response.json().catch((error: unknown) => {
    if (error instanceof SyntaxError) return null;
    throw error;
  })) as Partial<CoverageApiError> | null;
  const msgs: Record<number, string> = {
    410: "Coverage snapshot expired. Refresh to continue.",
    503: "Coverage is busy. Retry shortly.",
  };
  throw new CoverageHttpError(
    response.status,
    body?.error ?? "",
    msgs[response.status] ?? body?.message ?? "Coverage could not be loaded.",
    body?.currentRevision ?? undefined,
    response.headers.get("Retry-After") ?? undefined,
  );
}
async function readJson<T>(response: Response, signal?: AbortSignal): Promise<T> {
  signal?.throwIfAborted();
  if (response.ok) return (await response.json()) as T;
  return readError(response);
}
const read = <T>(res: Response, signal?: AbortSignal) => readJson<CoverageEnvelope<T>>(res, signal);
async function readMeta(signal: AbortSignal) {
  return read<MetaPayload>(await requestAhead(COVERAGE_META_ADDRESS, signal), signal);
}

export async function fetchCoverageMeta(signal = new AbortController().signal) {
  signal.throwIfAborted();
  const preparation = preparedMonitor;
  if (!preparation?.meta) return readMeta(signal);
  const early = preparation.meta;
  preparation.meta = undefined;
  try {
    const meta = await early;
    signal.throwIfAborted();
    return meta;
  } catch (error) {
    if (!signal.aborted && preparedMonitor === preparation) preparation.cancel();
    throw error;
  }
}

async function postCoverageBody(
  path: "query" | "export" | "series" | "compare",
  body: string,
  signal?: AbortSignal,
) {
  return fetch(`/connected/coverage/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
    cache: "no-store",
    signal,
  });
}
const postCoverage = (
  path: "query" | "export" | "series" | "compare",
  spec: object,
  signal?: AbortSignal,
) => postCoverageBody(path, JSON.stringify(spec), signal);

export const ALL_COVERAGE = { kind: "all" } as const;
export const NO_REC_REFERENCE = { kind: "none" } as const;

type MonitorSelection = Pick<
  QuerySpec,
  "scope" | "recommendationReference" | "periodKey" | "mode" | "sort" | "filter"
>;

export function monitorQuerySpec(
  snapshotRevision: string,
  {
    scope = ALL_COVERAGE,
    recommendationReference = NO_REC_REFERENCE,
    periodKey = null,
    mode,
    sort,
    filter = null,
  }: MonitorSelection = {},
): QuerySpec {
  return {
    snapshotRevision,
    scope,
    recommendationReference,
    periodKey,
    mode,
    sort,
    cohortMetric: periodKey ? "net_debt_to_ebitda" : undefined,
    filter,
  };
}

const monitorPage = { limit: 200 };
const firstMonitorSpec = (spec: QuerySpec): QuerySpec => ({ ...spec, page: monitorPage });
const readQuery = (body: string, signal?: AbortSignal) =>
  postCoverageBody("query", body, signal).then((res) => read<QueryPayload>(res, signal));

type PreparedMonitor = {
  meta: ReturnType<typeof readMeta> | undefined;
  firstPage: Promise<{ body: string; reply: ReturnType<typeof readQuery> } | undefined>;
  cancel: () => void;
  stopWatching: () => void;
};
let preparedMonitor: PreparedMonitor | undefined;

/** The plain Coverage route can start its first read while the workbench code loads. */
export function prepareCoverageMonitor() {
  preparedMonitor?.cancel();
  const controller = new AbortController();
  const meta = readMeta(controller.signal);
  const firstPage = meta.then(
    (envelope) => {
      if (!envelope.snapshotRevision || controller.signal.aborted) return undefined;
      const body = JSON.stringify(firstMonitorSpec(monitorQuerySpec(envelope.snapshotRevision)));
      const reply = readQuery(body, controller.signal);
      // A matching query takes this same promise and handles its error normally.
      void reply.catch(() => undefined);
      return { body, reply };
    },
    // The first metadata reader still receives this failure. There is no revision to query.
    () => undefined,
  );
  // If preparation never reaches the Monitor, there is no awaiting consumer.
  void firstPage.catch(() => undefined);
  const stopWatching = sessionEndedStore.subscribe(() => {
    if (sessionEndedStore.snapshot()) cancel();
  });
  const preparation: PreparedMonitor = { meta, firstPage, cancel, stopWatching };
  function cancel() {
    if (preparedMonitor === preparation) preparedMonitor = undefined;
    controller.abort();
    stopWatching();
  }
  preparedMonitor = preparation;
  return cancel;
}

async function runCoverageQuery(spec: QuerySpec, signal?: AbortSignal) {
  const body = JSON.stringify(spec);
  const preparation = preparedMonitor;
  if (!preparation) return readQuery(body, signal);
  preparedMonitor = undefined;
  const { cancel, firstPage, stopWatching } = preparation;
  if (signal?.aborted) cancel();
  signal?.addEventListener("abort", cancel, { once: true });
  try {
    signal?.throwIfAborted();
    const early = await firstPage;
    signal?.throwIfAborted();
    if (early?.body !== body) {
      cancel();
      return await readQuery(body, signal);
    }
    const reply = await early.reply;
    signal?.throwIfAborted();
    return reply;
  } finally {
    signal?.removeEventListener("abort", cancel);
    stopWatching();
  }
}

const fetchSeries = (spec: SeriesRequest, signal?: AbortSignal) =>
  postCoverage("series", spec, signal).then((r) => read<SeriesPayload>(r, signal));
type Refresh = (revision: string, meta?: CoverageEnvelope<MetaPayload>) => boolean;
async function refreshRev(error: unknown, refresh: Refresh, signal?: AbortSignal) {
  if (!(error instanceof CoverageHttpError && error.expired)) throw error;
  const meta = error.currentRevision ? undefined : await fetchCoverageMeta(signal);
  const revision = meta?.snapshotRevision ?? error.currentRevision;
  signal?.throwIfAborted();
  if (!revision) throw error;
  return refresh(revision, meta) ? revision : null;
}

export async function seriesWithRevisionRecovery(
  spec: SeriesRequest,
  refresh: Refresh,
  signal?: AbortSignal,
) {
  try {
    return await fetchSeries(spec, signal);
  } catch (error) {
    const snapshotRevision = await refreshRev(error, refresh, signal);
    if (!snapshotRevision) throw error;
    return fetchSeries({ ...spec, snapshotRevision }, signal);
  }
}

export async function fetchCompare(spec: CompareRequest, refresh: Refresh, signal: AbortSignal) {
  try {
    return await read<ComparePayload>(await postCoverage("compare", spec, signal), signal);
  } catch (error) {
    const revision = await refreshRev(error, refresh, signal);
    if (!revision || revision === spec.snapshotRevision) throw error;
  }
}
async function allMonitorRows(spec: QuerySpec, signal?: AbortSignal) {
  const first = await runCoverageQuery(firstMonitorSpec(spec), signal);
  const rows = [...first.data.rows];
  while (rows.length < first.data.totalCount) {
    const next = await runCoverageQuery(
      {
        ...spec,
        snapshotRevision: first.snapshotRevision,
        page: { ...monitorPage, offset: rows.length },
      },
      signal,
    );
    if (
      !next.data.rows.length ||
      next.data.totalCount !== first.data.totalCount ||
      next.snapshotRevision !== first.snapshotRevision
    )
      throw new Error("Coverage changed while reading the cohort.");
    rows.push(...next.data.rows);
  }
  return { ...first, data: { ...first.data, rows } };
}

export async function queryWithRevisionRecovery(
  spec: QuerySpec,
  cellFilter: QuerySpec["filter"],
  onRevisionRefresh: Refresh,
  signal?: AbortSignal,
) {
  const load = async (pinned: QuerySpec) => {
    const base = await allMonitorRows(pinned, signal);
    const result = cellFilter
      ? await allMonitorRows(
          { ...pinned, snapshotRevision: base.snapshotRevision, filter: cellFilter },
          signal,
        )
      : base;
    return { ...result, heatmapRows: base.data.rows };
  };
  try {
    return await load(spec);
  } catch (error) {
    const snapshotRevision = await refreshRev(error, onRevisionRefresh, signal);
    if (!snapshotRevision) throw error;
    return load({ ...spec, snapshotRevision });
  }
}
function putSel(p: URLSearchParams, pre: string, s: ScopeSelector | RecRefSelector) {
  if (s.kind === "all" || s.kind === "none") return;
  p.set(`${pre}Kind`, s.kind);
  const k = s.kind === "sector" ? (s.values[0] ?? "") : "key" in s ? s.key : "";
  const wk = pre === "scope" ? "watchlistId" : `${pre}WatchlistId`;
  p.set(s.kind === "watchlist" ? wk : `${pre}Key`, s.kind === "watchlist" ? s.watchlistId : k);
  if (s.kind === "portfolio") p.set("portfolioScope", s.portfolioScope);
  if ("runFolder" in s) p.set(s.kind === "run" ? "recRefRunFolder" : "runFolder", s.runFolder);
}
type Opts = { snapshotRevision: string; scope: ScopeSelector; recRef: RecRefSelector };
export function issuerWithRevisionRecovery(k: string, o: Opts, onRefresh: Refresh, s: AbortSignal) {
  const p = new URLSearchParams({ snapshotRevision: o.snapshotRevision });
  if (k.includes("/")) p.set("issuerKey", k);
  putSel(p, "scope", o.scope);
  putSel(p, "recRef", o.recRef);
  const base = "/connected/coverage/issuer";
  const addr = p.has("issuerKey") ? base : `${base}/${encodeURIComponent(k)}`;
  return fetch(`${addr}?${p}`, { cache: "no-store", signal: s })
    .then((r) => read<IssuerDetail>(r, s))
    .catch(async (err: unknown) => {
      if (await refreshRev(err, onRefresh, s)) return undefined;
      throw err;
    });
}
const MSG: Record<string, string> = {
  export_too_large: "Export exceeds size or row limit — narrow filters and retry.",
  snapshot_expired: "Coverage snapshot expired — refresh coverage and retry.",
  selection_stale: "Snapshot refreshed — re-select instruments and export again.",
  service_busy: "Coverage is busy — retry CSV export shortly.",
};
export type ExportSpec = Omit<QuerySpec, "limit" | "offset"> & { columns: readonly string[] };
export async function exportCoverageCsv(
  spec: ExportSpec,
  signal?: AbortSignal,
  onRefresh?: Refresh,
  selectedOnly = false,
) {
  const send = async (b: ExportSpec) => {
    signal?.throwIfAborted();
    const res = await postCoverage("export", b, signal);
    signal?.throwIfAborted();
    if (!res.ok) return readError(res);
    const header = res.headers.get("Content-Disposition") ?? "";
    const m = /filename="([^"]+)"|filename=([^;\s]+)/i.exec(header);
    const f = (m?.[1] ?? m?.[2] ?? "").replace(/[/\\]/g, "").trim();
    return { blob: await res.blob(), filename: f || `coverage-${b.mode ?? "issuers"}.csv` };
  };
  try {
    return await send(spec);
  } catch (e) {
    if (!onRefresh) throw e;
    const rev = await refreshRev(e, onRefresh, signal);
    if (!rev) throw e;
    if (spec.mode === "instruments" && selectedOnly)
      throw new CoverageHttpError(410, "selection_stale", "selection_stale", rev);
    return send({ ...spec, snapshotRevision: rev });
  }
}
export function exportAlertInfo(e: unknown): { tone: "warning" | "error"; title: string } {
  const c = e instanceof CoverageHttpError ? e : null;
  const t = c ? (MSG[c.code] ?? (c.status === 413 ? MSG.export_too_large : "")) : "";
  return { tone: t ? "warning" : "error", title: t || "CSV export failed — retry shortly." };
}
export function triggerCsvDownload({ blob, filename }: { blob: Blob; filename: string }) {
  if (typeof URL.createObjectURL !== "function") return;
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.append(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
export function fetchCoverageTracePage(id: string, rev: string, offset: number, s: AbortSignal) {
  const q = new URLSearchParams({ snapshotRevision: rev, offset: String(offset), limit: "50" });
  return fetch(`/connected/coverage/trace/${encodeURIComponent(id)}?${q}`, {
    cache: "no-store",
    signal: s,
  }).then((r) => (r.status === 410 ? null : read<TracePage>(r, s)));
}
