import { requestAhead } from "../ahead";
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
export async function listViews(signal?: AbortSignal) {
  const res = await fetch(screenUrl(), { headers: schemaHeaders, signal, cache: "no-store" });
  if (res.status === 404) return null;
  const { screens: views } = await readJson<{ screens: SavedViewV2[] }>(res, signal);
  if (!Array.isArray(views)) throw new Error("Invalid saved views response.");
  return views;
}
export async function saveView(view: SavedViewWritePayload, edit?: SavedViewV2) {
  const res = await fetch(screenUrl(edit?.id), {
    method: edit ? "PUT" : "POST",
    headers: { ...schemaHeaders, "Content-Type": "application/json" },
    body: JSON.stringify(edit ? { ...view, revision: edit.revision } : view),
  });
  return readJson<SavedViewV2>(res);
}
export async function deleteView(id: string) {
  const res = await fetch(screenUrl(id), { method: "DELETE", headers: schemaHeaders });
  return readJson<{ deleted: string }>(res);
}
const watchlists = "/connected/watchlists";
const watchlistItem = (id: string) => `${watchlists}/${encodeURIComponent(id)}`;
export const watchlistBody = (body: WatchlistWritePayload, revision?: number) =>
  JSON.stringify(revision === undefined ? body : { ...body, revision });
export const watchlistsApi = {
  list: async (signal?: AbortSignal) => {
    const res = await fetch(watchlists, { cache: "no-store", signal });
    if (res.status === 404) {
      await res.body?.cancel();
      return null;
    }
    const { watchlists: items } = await readJson<{ watchlists: Watchlist[] }>(res, signal);
    if (!Array.isArray(items)) throw new Error("Invalid watchlist collection.");
    return items;
  },
  async save(body: string, id?: string) {
    const res = await fetch(id ? watchlistItem(id) : watchlists, {
      method: id ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body,
    });
    return readJson<Watchlist>(res);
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
export async function fetchCoverageMeta(signal = new AbortController().signal) {
  signal.throwIfAborted();
  return read<MetaPayload>(await requestAhead(COVERAGE_META_ADDRESS, signal), signal);
}
async function postCoverage(
  path: "query" | "export" | "series" | "compare",
  spec: object,
  signal?: AbortSignal,
) {
  return fetch(`/connected/coverage/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(spec),
    cache: "no-store",
    signal,
  });
}
const runCoverageQuery = (spec: QuerySpec, signal?: AbortSignal) =>
  postCoverage("query", spec, signal).then((r) => read<QueryPayload>(r, signal));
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
const MONITOR_PAGE_SIZE = 200;

async function allMonitorRows(spec: QuerySpec, signal?: AbortSignal) {
  const page = { limit: MONITOR_PAGE_SIZE };
  const first = await runCoverageQuery({ ...spec, page }, signal);
  const rows = [...first.data.rows];
  while (rows.length < first.data.totalCount) {
    const next = await runCoverageQuery(
      { ...spec, snapshotRevision: first.snapshotRevision, page: { ...page, offset: rows.length } },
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
