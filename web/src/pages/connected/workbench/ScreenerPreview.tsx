import { Download01 } from "@untitledui/icons";
import { useMemo, useState } from "react";
import { Alert } from "@/components/alert/Alert";
import { Tab, TabList, Tabs } from "@/components/application/tabs/tabs";
import { Tooltip, TooltipTrigger } from "@/components/base/tooltip/tooltip";
import { cx } from "@/utils/cx";
import { serviceText } from "../api";
import { IssuerNameLink } from "../IssuerNameLink";
import { IssuerDetailsButton } from "./IssuerDetailsButton";
import { dateText, type AgencyRating } from "../coverage/AgencyMark";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { DivGrid, GridCell, GridGroup, GridRow, GridSpacer } from "./grid/DivGrid";
import { medianMark, toggleKey } from "./MonitorLens";
import { BTN, FOCUS, ScreenerControls } from "./ScreenerControls";
import { computeScreenerHeatmap, type HeatmapMode } from "./screenerHeatmap";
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
const RATING_TRIGGER = `inline-flex min-h-8 cursor-default items-baseline gap-1.5 rounded-ds-xs whitespace-nowrap ${FOCUS} focus-visible:outline-solid`;
const clean = (s?: string | null) => (s ? serviceText(s) : null);

const issuerTarget = (row: QueryRow, mode: ScreenerMode) =>
  row.issuerKey || (mode === "issuers" ? row.key : undefined);
const term = (value: unknown) => {
  const text = typeof value === "string" ? value.trim() : "";
  return /^[-–—]$/.test(text) ? "" : text;
};

function instrumentCaption(row: QueryRow) {
  const description =
    term(P.readScreenerField(row, "rv.Loan Name", null)) ||
    term(P.readScreenerField(row, "rv.Loan Type", null)) ||
    term(row.assetClass) ||
    term(P.readScreenerField(row, "rv.Asset Class", null)) ||
    "Instrument name unavailable";
  const currency = term(row.currency) || term(P.instrumentCurrency(row));
  const maturity = term(P.readScreenerField(row, "rv.Maturity", null));
  return [description, currency, maturity].filter(Boolean).join(" · ");
}

function instrumentCaptions(rows: readonly QueryRow[]) {
  const byCaption = new Map<string, { caption: string; keys: string[] }>();
  // Number identical captions in tie-break order so the numbers stay with their rows when sorting.
  for (const row of P.sortScreenerRows(rows, [], null)) {
    const caption = instrumentCaption(row);
    const group = [P.comparisonName(row), caption].join(" · ");
    const entry = byCaption.get(group);
    if (entry) entry.keys.push(row.key);
    else byCaption.set(group, { caption, keys: [row.key] });
  }
  const captions = new Map<string, string>();
  for (const { caption, keys } of byCaption.values()) {
    keys.forEach((key, index) => {
      captions.set(
        key,
        keys.length === 1 ? caption : `${caption} (${String(index + 1)} of ${String(keys.length)})`,
      );
    });
  }
  return captions;
}
type Tap = (e: { currentTarget: Element }) => void;
function btn(label: string, onClick: Tap, disabled = false) {
  return (
    <button key={label} type="button" {...{ disabled, onClick, className: ACT }}>
      {label}
    </button>
  );
}
const MISSING_DATES = new Set(
  "|-|–|—|unclassified|nr|n/a|not stated|not supplied|not applicable|not calculated".split("|"),
);
const ISO_DATE = /^(\d{4})(?:-(\d{2})(?:-(\d{2})(?:T.*)?)?)?$/;

function parseIsoDate(raw: string): { key: [number, number, number]; text: string } | null {
  const [, yearText, monthText, dayText] = ISO_DATE.exec(raw) ?? [];
  if (!yearText) return null;
  const year = Number(yearText);
  const month = monthText === undefined ? 0 : Number(monthText);
  const day = dayText === undefined ? 0 : Number(dayText);
  if (monthText !== undefined && (month < 1 || month > 12)) return null;
  if (dayText === undefined) {
    return {
      key: [year, month, 0],
      text: monthText === undefined ? yearText : `${yearText}-${monthText}`,
    };
  }
  if (monthText === undefined || day < 1 || day > 31) return null;
  const probe = new Date(0);
  probe.setUTCFullYear(year, month - 1, day);
  const valid =
    probe.getUTCFullYear() === year &&
    probe.getUTCMonth() === month - 1 &&
    probe.getUTCDate() === day;
  return valid ? { key: [year, month, day], text: `${yearText}-${monthText}-${dayText}` } : null;
}

function formatStatedDate(raw: string): string {
  const parsed = parseIsoDate(raw);
  return parsed ? dateText(parsed.text) : raw;
}

function latestStatedRatingDate(ratings: readonly AgencyRating[] | undefined): string | null {
  let best: { key: [number, number, number]; text: string } | null = null;
  let fallback: string | null = null;
  for (const rating of ratings ?? []) {
    const raw = clean(rating.date)?.trim() ?? "";
    if (MISSING_DATES.has(raw.toLowerCase())) continue;
    const parsed = parseIsoDate(raw);
    if (parsed) {
      const [y, mo, d] = parsed.key;
      const [by, bmo, bd] = best?.key ?? [-1, -1, -1];
      if (!best || y > by || (y === by && (mo > bmo || (mo === bmo && d > bd)))) best = parsed;
    } else if (fallback === null) {
      fallback = raw;
    }
  }
  return best?.text ?? fallback;
}

function ratingCell(row: QueryRow, text: string, rankNote?: string, shaded = false) {
  const latestDate = text === "–" ? null : latestStatedRatingDate(row.ratings);
  const ratings = row.ratings ?? [];
  const inner =
    text === "–" ? (
      <span>–</span>
    ) : (
      <>
        <span className="font-medium">{text}</span>
        {latestDate ? (
          <span className={cx("text-caption", !shaded && "text-text-small-strong")}>
            {formatStatedDate(latestDate)}
          </span>
        ) : (
          <span className="sr-only">, date not stated</span>
        )}
      </>
    );
  if (ratings.length === 0 && !rankNote) {
    return <span className="inline-flex items-baseline gap-1.5 whitespace-nowrap">{inner}</span>;
  }
  const description = (
    <>
      {ratings.map((a, i) => {
        const watch = clean(a.watch)?.trim();
        const rawDate = clean(a.date)?.trim() ?? "";
        const dateLabel = MISSING_DATES.has(rawDate.toLowerCase())
          ? "date not stated"
          : formatStatedDate(rawDate);
        const watchPart = watch ? ` · Watch ${watch}` : "";
        const line = `${serviceText(a.agency)} ${serviceText(a.symbol)}${watchPart} · ${dateLabel}`;
        return (
          <span key={`${a.agency}-${String(i)}`} className="block">
            {line}
          </span>
        );
      })}
      {rankNote && <span className="block">{rankNote}</span>}
    </>
  );
  return (
    <Tooltip
      title={text === "–" ? "Agency ratings" : `Composite ${text}`}
      description={description}
      placement="top"
    >
      <TooltipTrigger className={RATING_TRIGGER}>{inner}</TooltipTrigger>
    </Tooltip>
  );
}
function mapSel(p: Pending, rows: readonly QueryRow[]) {
  const pl = (n: number, s: string) => `${String(n)} ${s}${n === 1 ? "" : "s"}`;
  const inst = p.from === "instruments";
  const keys = inst ? rows.map((r) => r.issuerKey ?? r.key) : p.issuers;
  const ks = new Set(keys.length || inst ? keys : p.ids);
  const ids = inst
    ? p.issuers.filter((k) => ks.has(k))
    : rows.filter((r) => r.issuerKey && ks.has(r.issuerKey)).map((r) => r.key);
  return {
    ids,
    toast: inst
      ? `Mapped ${pl(p.ids.length, "selected instrument")} to ${pl(ids.length, "issuer")}`
      : `Selected ${pl(ids.length, "tranche")} for ${pl(ks.size, "issuer")}`,
  };
}
const SW = "inline-block size-3 rounded-ds-xs border border-border-hairline";
const DIV_SW =
  "bg-pastel-green-fill bg-pastel-green-soft-fill bg-surface-card bg-pastel-red-soft-fill bg-pastel-red-fill".split(
    " ",
  );
const LEGEND_CLS =
  "flex flex-wrap items-center justify-between gap-x-4 gap-y-1 rounded-ds-sm border border-border-hairline bg-surface-subtle px-3 py-1.5 text-caption text-text-small-strong";
const RETRY_CLS = `${BTN} cursor-pointer border-border-hairline bg-surface-card text-text-primary hover:bg-surface-subtle`;
const seqBg = (pct: number) =>
  `color-mix(in srgb, var(--color-text-link) ${String(pct)}%, transparent)`;

function HeatmapLegend(p: {
  loading: boolean;
  mode: ScreenerMode;
  heatmapMode: Exclude<HeatmapMode, "off">;
  collectiveError?: string | null;
  onRetryCollective?: () => void;
  heatmap: NonNullable<ReturnType<typeof computeScreenerHeatmap>>;
}) {
  const noun = p.mode === "instruments" ? "instruments" : "issuers";
  const { cohortRowCount: n, basis, hasDirectional, hasSequential } = p.heatmap;
  const word = n === 1 ? noun.slice(0, -1) : noun;
  const isCol = p.heatmapMode === "collective";
  const scope =
    basis === "coverage"
      ? `${word} across coverage`
      : basis === "selected"
        ? `selected ${word}`
        : `${word} in current view`;
  const lead = `${isCol ? "Collective" : "Relative"} · ${String(n)} ${scope}`;
  const failed = isCol && Boolean(p.collectiveError);
  const note = failed
    ? "Collective · Coverage cohort could not be loaded"
    : p.loading
      ? isCol
        ? "Collective · Loading coverage cohort…"
        : "Relative · Loading…"
      : n < 3
        ? `${lead} · At least 3 comparable ${noun} required for shading`
        : lead;
  const sw = (c: string, bg?: string) => {
    const style = bg ? { backgroundColor: bg } : undefined;
    return <span key={bg ?? c} aria-hidden="true" className={`${SW} ${c}`} style={style} />;
  };
  return (
    <div role="region" aria-label="Heatmap legend" className={LEGEND_CLS}>
      <span className="tabular-nums">{note}</span>
      {failed && p.onRetryCollective && (
        <button type="button" onClick={p.onRetryCollective} className={RETRY_CLS}>
          Retry
        </button>
      )}
      {!failed && !p.loading && n >= 3 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          {hasDirectional && (
            <span className="inline-flex items-center gap-1">
              Better ←{DIV_SW.map((c) => sw(c))}→ Worse (Median unshaded)
            </span>
          )}
          {hasSequential && (
            <span className="inline-flex items-center gap-1">
              Low{[0, 8, 16, 24].map((pct) => sw("", pct ? seqBg(pct) : undefined))}High
            </span>
          )}
        </div>
      )}
    </div>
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
    heatmapMode?: HeatmapMode;
    onHeatmapMode?: (mode: HeatmapMode) => void;
    collectiveRows?: readonly QueryRow[];
    collectiveLoading?: boolean;
    collectiveError?: string | null;
    onRetryCollective?: () => void;
    onRevisionRefresh?: Parameters<typeof A.exportCoverageCsv>[2];
    onModeChange: (m: ScreenerMode) => void;
    onViewStateChange: (columns: string[], sort: SortSpec[]) => void;
    onIssuer: (k: string, e: { target: Element }) => void;
  },
) {
  const [packId, setPackId] = useState<ScreenerPackId>(p.initialPack ?? "credit_overview");
  const [customIds, setCustomIds] = useState(p.columns);
  const [localHeatmap, setLocalHeatmap] = useState<HeatmapMode>("off");
  const activeHeatmap = p.onHeatmapMode ? (p.heatmapMode ?? "off") : localHeatmap;
  const setHeatmapMode = p.onHeatmapMode ?? setLocalHeatmap;
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [pending, setPending] = useState<Pending | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [prevRev, setPrevRev] = useState(p.snapshotRevision);
  const [busy, setBusy] = useState(false);
  const [inspected, setInspected] = useState<{ row: string; issuer: string } | null>(null);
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
  const heatmap = computeScreenerHeatmap({
    mode: activeHeatmap,
    viewRows: sorted,
    selectedIds,
    collectiveRows: p.collectiveRows ?? sorted,
    columns: cols,
    periodKey,
    unavailableIds: unavailable,
  });
  const captions = useMemo(
    () => (p.mode === "instruments" ? instrumentCaptions(p.rows) : undefined),
    [p.rows, p.mode],
  );
  const { containerRef, visibleStart, visibleEnd, paddingTop, paddingBottom, scrollToIndex } =
    useVirtualRows({ count: sorted.length, rowHeight: ROW_HEIGHT });
  const sync = (custom: string[] | null, ids: readonly string[], pack = packId) => {
    setPackId(pack);
    setCustomIds(custom);
    const kept = usableSort.filter(({ field }) => ids.includes(field));
    const nextSort: SortSpec[] = kept.length
      ? kept
      : [{ field: ids.find((id) => !unavailable.has(id)) ?? "issuer.name", dir: "asc" }];
    onViewStateChange([...ids], P.sameSort(sort, nextSort) ? sort : nextSort);
    scrollToIndex(0);
  };
  const switchMode = (m: ScreenerMode) => {
    if (m === p.mode) return;
    const ids = P.resolveColumns(customIds, packId, m).map((c) => c.id);
    sync(customIds ? ids : null, ids);
    const issuers = sorted
      .filter((r) => selectedIds.has(r.key))
      .flatMap((r) => issuerTarget(r, p.mode) ?? []);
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
  // The row mark follows the opened row only while that row is still drawn; else its issuer.
  const openedRow = inspected && sorted.some((r) => r.key === inspected.row) ? inspected : null;
  const firstSelected = sorted.find((r) => selectedIds.has(r.key));
  const inspectKey = firstSelected && issuerTarget(firstSelected, p.mode);
  const openRow = (r: QueryRow, issuer: string, target: Element) => {
    setInspected({ row: r.key, issuer });
    p.onIssuer(issuer, { target });
  };
  const inspect: Tap = (e) => {
    if (firstSelected && inspectKey) openRow(firstSelected, inspectKey, e.currentTarget);
  };
  const al = (c: ScreenerColumn) => (c.align === "right" ? "text-right" : undefined);
  const cell = (r: QueryRow, c: ScreenerColumn, name: string, caption: string | undefined) => {
    const { text, ratioCell } = P.screenerCell(r, c, periodKey);
    const comparable =
      c.id === "cp1.ratio.net_lev" && A.isEligibleRun(r) && (p.cohortStats?.count ?? 0) >= 3;
    const med = comparable && medianMark(ratioCell, p.cohortStats ?? null);
    const hm = heatmap?.cell(r.key, c.id) ?? null;
    const cls = cx(al(c), hm?.className) || undefined;
    const shaded = Boolean(hm?.className || hm?.backgroundColor);
    const rec = c.id === "rec.final";
    const issuerKey = issuerTarget(r, p.mode);
    return (
      <GridCell
        key={c.id}
        className={cls}
        style={hm?.backgroundColor ? { backgroundColor: hm.backgroundColor } : undefined}
        data-heatmap={hm?.step}
        title={c.id === "rating.rank" ? undefined : hm?.tooltip}
        role={c.id === "issuer.name" ? "rowheader" : undefined}
      >
        {c.id === "issuer.name" ? (
          <>
            <span className="inline-flex items-center gap-1">
              <IssuerNameLink name={name} folder={r.runFolder} />
              {issuerKey && (
                <IssuerDetailsButton
                  name={caption ? `${name} · ${caption}` : name}
                  disabled={off}
                  onOpen={(e) => {
                    openRow(r, issuerKey, e.currentTarget);
                  }}
                />
              )}
            </span>
            {caption && (
              <span className="ml-2 text-caption whitespace-nowrap text-text-small-strong">
                {caption}
              </span>
            )}
          </>
        ) : c.id === "rating.rank" ? (
          ratingCell(r, text, hm?.tooltip, shaded)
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
        className="min-w-0"
      >
        <TabList aria-label="Column packs" className="flex-wrap">
          {P.SCREENER_PACKS.map((k) => (
            <Tab key={k.id} id={k.id}>
              {k.label}
            </Tab>
          ))}
        </TabList>
      </Tabs>
      <ScreenerControls
        totalCount={p.totalCount}
        mode={p.mode}
        activeIds={activeIds}
        custom={customIds !== null}
        onMode={switchMode}
        onToggleCol={toggleCol}
        heatmapMode={activeHeatmap}
        onHeatmapMode={setHeatmapMode}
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
      {heatmap && activeHeatmap !== "off" && (
        <HeatmapLegend
          loading={Boolean(p.loading || p.collectiveLoading)}
          mode={p.mode}
          heatmapMode={activeHeatmap}
          collectiveError={p.collectiveError}
          onRetryCollective={p.onRetryCollective}
          heatmap={heatmap}
        />
      )}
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
            {btn("Inspect first", inspect, off || !inspectKey)}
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
                  const help = P.screenerColumnHelp(c);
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
                        {P.SCALE_1_5.has(c.id) && (
                          <span aria-hidden="true" className="font-normal text-text-small-strong">
                            (1–5)
                          </span>
                        )}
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
                const issuerKey = issuerTarget(r, p.mode);
                // Tranches share an issuer key; the mark follows the one row that was opened.
                const sel =
                  Boolean(issuerKey) &&
                  issuerKey === p.selectedIssuer &&
                  (openedRow === null || openedRow.issuer !== issuerKey || openedRow.row === r.key);
                const name = P.comparisonName(r);
                const caption = captions?.get(r.key);
                return (
                  <GridRow
                    key={r.key}
                    style={{ minHeight: ROW_HEIGHT }}
                    aria-rowindex={visibleStart + i + 2}
                    aria-current={sel || undefined}
                    className={cx(sel && "bg-surface-selected", issuerKey && "cursor-pointer")}
                    onClick={(e) => {
                      // The name link, the details button and the checkbox keep their own action.
                      if (
                        !issuerKey ||
                        off ||
                        (e.target as Element).closest("a,button,input,label")
                      )
                        return;
                      // A drag-select across the row is not a request to open the drawer.
                      if (window.getSelection()?.toString()) return;
                      openRow(r, issuerKey, e.currentTarget);
                    }}
                  >
                    <GridCell>
                      {chk(
                        caption ? `Select ${name} · ${caption}` : `Select ${name}`,
                        selectedIds.has(r.key),
                        r.key,
                      )}
                    </GridCell>
                    {cols.map((c) => cell(r, c, name, caption))}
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
