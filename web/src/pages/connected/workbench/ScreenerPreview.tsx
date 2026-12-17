import { Download01 } from "@untitledui/icons";
import { useContext, useState } from "react";
import { Alert } from "@/components/alert/Alert";
import { Tab, TabList, Tabs } from "@/components/application/tabs/tabs";
import { cx } from "@/utils/cx";
import { ReportBands } from "@/utils/creditColour";
import { serviceText } from "../api";
import { IssuerNameLink } from "../IssuerNameLink";
import { IssuerDetailsButton } from "./IssuerDetailsButton";
import { AgencyMark } from "../coverage/AgencyMark";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { DivGrid, GridCell, GridGroup, GridRow, GridSpacer } from "./grid/DivGrid";
import { medianMark, toggleKey } from "./MonitorLens";
import { BTN, FOCUS, ScreenerControls } from "./ScreenerControls";
import * as P from "./screenerPacks";
import type { ScreenerColumn, ScreenerMode, ScreenerPackId } from "./screenerPacks";
import { useVirtualRows } from "./useVirtualRows";
import * as A from "./workbenchApi";
import type { QueryPayload, QueryRow, SortSpec } from "./workbenchTypes";

type Pending = { from: ScreenerMode; ids: string[]; issuers: string[] };
const ROW_HEIGHT = 46;
const TH = `inline-flex min-h-8 min-w-8 w-full items-center gap-1 rounded-ds-xs font-semibold ${FOCUS}`;
const ACT = `${BTN} cursor-pointer border-border-control bg-surface-card text-text-primary hover:bg-surface-subtle disabled:cursor-not-allowed disabled:border-border-subtle disabled:bg-surface-subtle disabled:text-text-disabled disabled:hover:bg-surface-subtle`;
const BAR = "flex items-center justify-between gap-2 rounded-ds-sm border px-3 text-small";
const TOAST = `${BAR} border-border-hairline bg-surface-subtle py-1.5 text-text-primary`;
const SEL = `${BAR} sticky bottom-2 z-20 flex-wrap border-border-strong bg-surface-card py-2 shadow-2`;
const DIS = `min-h-8 min-w-8 rounded-ds-xs px-2 text-caption text-text-small-strong hover:bg-surface-card ${FOCUS}`;
const clean = (s?: string | null) => (s ? serviceText(s) : null);
function instrumentLabel(row: QueryRow) {
  const id = [row.rv?.FIGI, row.rv?.Bloomberg].find(
    (value) => typeof value === "string" && value.trim(),
  );
  return [row.currency, id ?? row.key].filter(Boolean).join(" · ");
}
type Tap = (e: { currentTarget: Element }) => void;
function btn(label: string, onClick: Tap, disabled = false) {
  return (
    <button key={label} type="button" {...{ disabled, onClick, className: ACT }}>
      {label}
    </button>
  );
}
const ag = (a: NonNullable<QueryRow["ratings"]>[number]) => ({
  ...a,
  symbol: serviceText(a.symbol),
  date: clean(a.date),
  watch: clean(a.watch),
});
function mapSel(p: Pending, rows: readonly QueryRow[]) {
  const pl = (n: number, s: string) => `${String(n)} ${s}${n === 1 ? "" : "s"}`;
  const inst = p.from === "instruments";
  const keys = inst ? rows.map((r) => r.issuerKey ?? r.key) : p.issuers;
  const ks = new Set(keys.length || inst ? keys : p.ids);
  const ids = inst
    ? p.issuers.filter((k) => ks.has(k))
    : rows.filter((r) => ks.has(r.issuerKey ?? r.key)).map((r) => r.key);
  return {
    ids,
    toast: inst
      ? `Mapped ${pl(p.ids.length, "selected instrument")} to ${pl(ids.length, "issuer")}`
      : `Selected ${pl(ids.length, "tranche")} for ${pl(ks.size, "issuer")}`,
  };
}
const okPt = (v: number | null | undefined): v is number => v != null && Number.isFinite(v);
function Sparkline({ points, label }: { points: readonly (number | null)[]; label: string }) {
  const vs = points.filter(okPt);
  const [lo, hi] = [Math.min(...vs), Math.max(...vs)];
  const span = hi - lo || 1;
  const path: string[] = [];
  const dots = [];
  for (const [i, v] of points.entries()) {
    if (!okPt(v)) continue;
    const x = (2 + (40 * i) / Math.max(1, points.length - 1)).toFixed(1);
    const y = (14 - (12 * (v - lo)) / span).toFixed(1);
    const joinsPrevious = okPt(points[i - 1]);
    path.push(`${joinsPrevious ? "L" : "M"}${x} ${y}`);
    if (!joinsPrevious && !okPt(points[i + 1]))
      dots.push(<circle key={i} cx={x} cy={y} r={1.8} fill="currentColor" />);
  }
  return (
    <svg
      width={44}
      height={16}
      viewBox="0 0 44 16"
      role="img"
      aria-label={label}
      className="inline-block shrink-0 text-pastel-blue-ink"
    >
      <path fill="none" stroke="currentColor" strokeWidth={1.5} d={path.join(" ")} />
      {dots}
    </svg>
  );
}
export function ScreenerLens(
  p: Omit<A.ExportSpec, "mode" | "sort" | "columns"> & {
    rows: readonly QueryRow[];
    totalCount: number;
    cohortStats?: QueryPayload["cohortStats"];
    unavailableFields?: QueryPayload["unavailableFields"];
    loading?: boolean;
    mode: ScreenerMode;
    columns: string[] | null;
    initialPack?: ScreenerPackId;
    sort: SortSpec[];
    selectedIssuer?: string | null;
    onRevisionRefresh?: Parameters<typeof A.exportCoverageCsv>[2];
    onModeChange: (m: ScreenerMode) => void;
    onViewStateChange: (columns: string[], sort: SortSpec[]) => void;
    onIssuer: (k: string, e: { target: Element }) => void;
  },
) {
  const bands = useContext(ReportBands);
  const [packId, setPackId] = useState<ScreenerPackId>(p.initialPack ?? "credit_overview");
  const [customIds, setCustomIds] = useState(p.columns);
  const [flags, setFlags] = useState({ spark: false, pastel: false });
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [pending, setPending] = useState<Pending | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [prevRev, setPrevRev] = useState(p.snapshotRevision);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ReturnType<typeof A.exportAlertInfo> | null>(null);
  const { sort, onViewStateChange } = p;
  if (p.snapshotRevision !== prevRev) {
    setPrevRev(p.snapshotRevision);
    setSelectedIds(new Set());
    setPending(null);
    setToast(null);
  } else if (pending && p.mode !== pending.from && !p.loading) {
    const next = mapSel(pending, p.rows);
    setSelectedIds(new Set(next.ids));
    setToast(next.toast);
    setPending(null);
  }
  const off = Boolean(p.loading) || pending !== null;
  const cols = P.resolveColumns(customIds, packId, p.mode);
  const activeIds = cols.map((c) => c.id);
  const unavailable = new Set(p.unavailableFields?.map((field) => field.id));
  const exportColumns = activeIds.filter((id) => !unavailable.has(id));
  const exportDisabled = off || busy || exportColumns.length === 0;
  const usableSort = sort.filter(({ field }) => !unavailable.has(field));
  const { field: sId, dir: sDir } = usableSort[0] ?? {
    field: exportColumns[0] ?? "issuer.name",
    dir: "asc",
  };
  const periodKey = p.periodKey ?? null;
  const sorted = P.sortScreenerRows(p.rows, usableSort, periodKey);
  const { containerRef, visibleStart, visibleEnd, paddingTop, paddingBottom, scrollToIndex } =
    useVirtualRows({ count: sorted.length, rowHeight: ROW_HEIGHT });
  const sync = (custom: string[] | null, ids: readonly string[], pack = packId) => {
    setPackId(pack);
    setCustomIds(custom);
    const kept = usableSort.filter(({ field }) => ids.includes(field));
    onViewStateChange(
      [...ids],
      kept.length
        ? kept
        : [{ field: ids.find((id) => !unavailable.has(id)) ?? "issuer.name", dir: "asc" }],
    );
    scrollToIndex(0);
  };
  const switchMode = (m: ScreenerMode) => {
    if (m === p.mode) return;
    const ids = P.resolveColumns(customIds, packId, m).map((c) => c.id);
    sync(customIds ? ids : null, ids);
    const issuers = sorted.filter((r) => selectedIds.has(r.key)).map((r) => r.issuerKey ?? r.key);
    if (selectedIds.size)
      setPending({ from: p.mode, ids: [...selectedIds], issuers: [...new Set(issuers)] });
    else setToast(null);
    p.onModeChange(m);
  };
  const toggleCol = (id: string) => {
    const ids = P.toggleCustomColumn(activeIds, id, p.mode);
    sync(ids, ids);
  };
  const onSelect = (ks: readonly string[] | string) => {
    setSelectedIds((s) => {
      if (typeof ks === "string") return toggleKey(s, ks);
      return ks.every((k) => s.has(k)) ? new Set() : new Set(ks);
    });
  };
  const chk = (label: string, checked: boolean, target: readonly string[] | string) => (
    <label className="inline-flex min-h-8 min-w-8 items-center justify-center">
      <input
        type="checkbox"
        aria-label={label}
        className="size-4 accent-current"
        checked={checked}
        disabled={off}
        onChange={onSelect.bind(null, target)}
      />
    </label>
  );
  const goExport = (sub: boolean) => () => {
    if (exportDisabled) return;
    setBusy(true);
    setErr(null);
    const sel: A.ExportSpec["filter"] = sub
      ? {
          op: "in",
          field: p.mode === "instruments" ? "tranche.key" : "issuer.key",
          values: [...selectedIds],
        }
      : null;
    const filter =
      p.filter && sel ? { op: "and" as const, children: [p.filter, sel] } : (sel ?? p.filter);
    const spec: A.ExportSpec = {
      snapshotRevision: p.snapshotRevision,
      scope: p.scope,
      recommendationReference: p.recommendationReference,
      periodKey,
      filter,
      mode: p.mode,
      sort: usableSort.length ? usableSort : [{ field: sId, dir: sDir }],
      columns: exportColumns,
    };
    void A.exportCoverageCsv(spec, undefined, p.onRevisionRefresh, sub)
      .then(A.triggerCsvDownload)
      .catch((e: unknown) => {
        if (e instanceof A.CoverageHttpError && e.code === "selection_stale")
          setSelectedIds(new Set());
        setErr(A.exportAlertInfo(e));
      })
      .finally(setBusy.bind(null, false));
  };
  const inspect: Tap = (e) => {
    const hit = sorted.find((r) => selectedIds.has(r.key));
    const key = hit ? (hit.issuerKey ?? hit.key) : [...selectedIds][0];
    if (key) p.onIssuer(key, { target: e.currentTarget });
  };
  const flip = (k: keyof typeof flags) => () => {
    setFlags((f) => ({ ...f, [k]: !f[k] }));
  };
  const al = (c: ScreenerColumn) => (c.align === "right" ? "text-right" : undefined);
  const cell = (r: QueryRow, c: ScreenerColumn) => {
    const { text, shade, ratioCell } = P.screenerCell(r, c, periodKey, bands);
    const series = flags.spark ? P.screenerSeries(r, c) : [];
    const comparable =
      c.id === "cp1.ratio.net_lev" && A.isEligibleRun(r) && (p.cohortStats?.count ?? 0) >= 3;
    const med = comparable && medianMark(ratioCell, p.cohortStats ?? null);
    const cls = (flags.pastel && shade ? `${al(c) ?? ""} ${shade}`.trim() : al(c)) || undefined;
    const rec = c.id === "rec.final";
    const go: Tap = (e) => {
      p.onIssuer(r.issuerKey ?? r.key, { target: e.currentTarget });
    };
    return (
      <GridCell key={c.id} className={cls}>
        {c.id === "issuer.name" ? (
          <>
            <span className="inline-flex items-center gap-1">
              <IssuerNameLink name={text} folder={r.runFolder} />
              <IssuerDetailsButton name={text} disabled={off} onOpen={go} />
            </span>
            {p.mode === "instruments" && (
              <span className="ml-2 text-caption whitespace-nowrap text-text-small-strong">
                {instrumentLabel(r)}
              </span>
            )}
          </>
        ) : c.id === "rating.rank" ? (
          <span className="inline-flex flex-wrap items-baseline gap-2">
            <span className="font-medium">{text}</span>
            {r.ratings?.map((a, i) => (
              <span key={`${a.agency}-${String(i)}`} className="inline-flex items-baseline gap-1">
                <span className="text-caption text-text-small-strong">{serviceText(a.agency)}</span>
                <AgencyMark item={ag(a)} />
              </span>
            ))}
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5">
            {med}
            <span>{text}</span>
            {rec && r.status === "proposed" && text !== "–" && (
              <span className="cs-cov-flag">Proposed</span>
            )}
            {rec && r.capped && (
              <span className="cs-cov-flag" title={clean(r.capReason) ?? undefined}>
                capped
              </span>
            )}
            {series.filter(okPt).length >= 2 && (
              <Sparkline points={series} label={`${c.label} trend`} />
            )}
          </span>
        )}
      </GridCell>
    );
  };
  const rowKeys = sorted.map((r) => r.key);
  const allChecked = rowKeys.length > 0 && rowKeys.every((k) => selectedIds.has(k));
  return (
    <section className="cs-cov-card grid min-w-0 gap-2" aria-label="Screener workspace">
      <Tabs
        selectedKey={customIds ? "" : packId}
        onSelectionChange={(key) => {
          const next = P.SCREENER_PACKS.find((k) => k.id === key);
          if (!next) return;
          sync(
            null,
            P.packColumns(next.id, p.mode).map((c) => c.id),
            next.id,
          );
        }}
      >
        <TabList
          aria-label="Column packs"
          size="sm"
          className="flex-wrap border-b border-border-hairline"
        >
          {P.SCREENER_PACKS.map((k) => (
            <Tab
              key={k.id}
              id={k.id}
              className={({ isSelected }) =>
                cx(
                  "min-h-8 min-w-8 pt-1 pb-2 text-small",
                  isSelected ? "text-pastel-blue-ink" : "text-text-small-strong",
                )
              }
            >
              {k.label}
            </Tab>
          ))}
        </TabList>
      </Tabs>
      <ScreenerControls
        totalCount={p.totalCount}
        mode={p.mode}
        activeIds={activeIds}
        onMode={switchMode}
        onToggleCol={toggleCol}
        displayOptions={[
          { id: "spark", label: "Sparklines", checked: flags.spark, onToggle: flip("spark") },
          {
            id: "pastel",
            label: "Pastel Shading",
            checked: flags.pastel,
            onToggle: flip("pastel"),
          },
        ]}
        extraControls={
          <button
            type="button"
            disabled={exportDisabled}
            aria-label="Export CSV"
            onClick={goExport(false)}
            className={cx(
              "inline-flex min-h-8 min-w-8 shrink-0 cursor-pointer items-center gap-1.5 rounded-ds-sm border border-border-hairline bg-surface-card px-2.5 py-1 text-small font-medium whitespace-nowrap text-text-primary hover:bg-surface-subtle disabled:cursor-not-allowed disabled:border-border-subtle disabled:bg-surface-subtle disabled:text-text-disabled disabled:hover:bg-surface-subtle",
              FOCUS,
            )}
          >
            <Download01 aria-hidden="true" className="size-4 shrink-0" />
            <span>{busy ? "Exporting…" : "Export"}</span>
          </button>
        }
      />
      {toast && (
        <div role="status" aria-live="polite" className={TOAST}>
          <span>{toast}</span>
          <button type="button" onClick={setToast.bind(null, null)} className={DIS}>
            Dismiss
          </button>
        </div>
      )}
      {err && <Alert {...err} />}
      {selectedIds.size > 0 && (
        <div role="region" aria-label="Selection actions" className={SEL}>
          <span className="font-semibold text-text-primary tabular-nums">
            {selectedIds.size} selected
          </span>
          <div className="flex flex-wrap items-center gap-2">
            {btn("Clear selection", setSelectedIds.bind(null, new Set()), off)}
            {btn("Inspect first", inspect, off)}
            {btn("Export selected CSV", goExport(true), exportDisabled)}
          </div>
        </div>
      )}
      {!p.loading && sorted.length === 0 ? (
        <p role="status" className="mt-1 py-6 text-center text-small text-text-small-strong">
          No {p.mode} match current filters
        </p>
      ) : (
        <div
          ref={containerRef}
          className="cs-cov-table-wrap mt-1 overflow-y-auto [overflow-anchor:none]"
          {...scrollRegion(true, "Screener table")}
        >
          <DivGrid
            className="cs-cov-div-grid"
            columns={`max-content repeat(${String(cols.length)}, minmax(max-content, auto))`}
            aria-label="Screener table"
            aria-rowcount={sorted.length + 1}
            aria-colcount={cols.length + 1}
          >
            <GridGroup className="cs-cov-div-grid-head">
              <GridRow aria-rowindex={1}>
                <GridCell role="columnheader">
                  {chk("Select all matching rows", allChecked, rowKeys)}
                </GridCell>
                {cols.map((c) => {
                  const on = sId === c.id;
                  const dir = on ? (sDir === "asc" ? "ascending" : "descending") : "none";
                  const help = P.screenerColumnHelp(c, bands);
                  const cls = `${TH} ${c.align === "right" ? "justify-end" : "justify-start"}`;
                  const flip = () => {
                    onViewStateChange(activeIds, [
                      { field: c.id, dir: on && sDir === "asc" ? "desc" : "asc" },
                    ]);
                    scrollToIndex(0);
                  };
                  return (
                    <GridCell key={c.id} role="columnheader" aria-sort={dir} className={al(c)}>
                      <button
                        type="button"
                        onClick={flip}
                        className={cls}
                        title={help}
                        disabled={unavailable.has(c.id)}
                      >
                        {c.label}
                        {on && <span aria-hidden="true">{sDir === "asc" ? "▲" : "▼"}</span>}
                      </button>
                    </GridCell>
                  );
                })}
              </GridRow>
            </GridGroup>
            <GridGroup className="cs-cov-div-grid-body">
              <GridSpacer height={paddingTop} />
              {sorted.slice(visibleStart, visibleEnd).map((r, i) => {
                const sel = (r.issuerKey ?? r.key) === p.selectedIssuer;
                return (
                  <GridRow
                    key={r.key}
                    style={{ minHeight: ROW_HEIGHT }}
                    aria-rowindex={visibleStart + i + 2}
                    aria-current={sel || undefined}
                    className={sel ? "bg-surface-selected cursor-pointer" : "cursor-pointer"}
                    onClick={(e) => {
                      // The name link, the details button and the checkbox keep their own action.
                      if (off || (e.target as Element).closest("a,button,input,label")) return;
                      // A drag-select across the row is not a request to open the drawer.
                      if (window.getSelection()?.toString()) return;
                      p.onIssuer(r.issuerKey ?? r.key, { target: e.currentTarget });
                    }}
                  >
                    <GridCell>
                      {chk(
                        `Select ${serviceText(r.name?.trim() || r.key)}`,
                        selectedIds.has(r.key),
                        r.key,
                      )}
                    </GridCell>
                    {cols.map((c) => cell(r, c))}
                  </GridRow>
                );
              })}
              <GridSpacer height={paddingBottom} />
            </GridGroup>
          </DivGrid>
        </div>
      )}
    </section>
  );
}
