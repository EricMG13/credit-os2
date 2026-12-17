import { useState } from "react";
import { Tab, TabList, TabPanel, Tabs } from "@/components/application/tabs/tabs";
import { Button } from "@/components/base/buttons/button";
import { Expanding } from "@/components/kit/Expanding";
import { serviceText } from "../api";
import { dec } from "../coverage/coverageMath";
import { useWidth } from "../coverage/useWidth";
import * as SC from "./MonitorSectorChartCard";
import { WorkbenchBentoCard } from "./WorkbenchBentoCard";
import { isEligibleRun } from "./workbenchApi";
import { MonitorTrace } from "./IssuerInspector";
import type {
  IndexStatRow,
  QueryPayload,
  QueryRow,
  RatingBucket,
  TraceAction,
} from "./workbenchTypes";

type TabId = "histogram" | "transitions" | "medians" | "index";
type WinId = "1M" | "3M" | "6M" | "1Y";
type Tr = NonNullable<NonNullable<QueryPayload["monitor"]>["ratingTransitions"]>;
const WIN_DAYS: Record<WinId, number> = { "1M": 31, "3M": 92, "6M": 184, "1Y": 366 };
const WIN_C = (["1M", "3M", "6M", "1Y"] as const).map((w) => [w, w] as const);
const RATINGS =
  "AAA AA+ AA AA- A+ A A- BBB+ BBB BBB- BB+ BB BB- B+ B B- CCC+ CCC CCC- CC C SD/RD D".split(" ");
const MOODYS =
  "AAA AA1 AA2 AA3 A1 A2 A3 BAA1 BAA2 BAA3 BA1 BA2 BA3 B1 B2 B3 CAA1 CAA2 CAA3 CA".split(" ");
const BUCKETS = "BBB and above,BB,B,CCC and below,NR".split(",");
const TABS =
  "histogram:Histogram,transitions:Transitions,medians:Rating medians,index:Index Statistics"
    .split(",")
    .map((s) => s.split(":") as [TabId, string]);
const MEDIAN_HEADERS = "Bucket,n,Net Lev,Gross Lev,Int Cov,Mid 3Y DM,Mid YTM".split(",");
const IDX_HDR = "Index,Ccy,Avg Price,YTM,3Y DM,OAS,Z-Spread,Δ1M".split(",");
const IDX_COLS = "avgPrice:,ytm:%,dm3y:bps,oas:bps,zSpread:bps,delta1m:pts"
  .split(",")
  .map((s) => s.split(":") as [keyof IndexStatRow, string]);
const MEDIAN_COLUMNS = [
  ["netLev", "x", "Net leverage"],
  ["grossLev", "x", "Gross leverage"],
  ["interestCover", "x", "Interest coverage"],
  ["dm", "bps", "Mid 3Y DM"],
  ["ytm", "%", "Mid YTM"],
] as const satisfies readonly (readonly [keyof RatingBucket["medians"], string, string])[];
const MEDIAN_FIELDS =
  "net_debt_to_ebitda net_leverage|total_debt_to_ebitda gross_leverage|ebitda_to_cash_interest|dm|ytm".split(
    "|",
  );
const M = "text-small text-text-small-strong";
const NO_IDX = [
  "Index quotes unavailable without the RV book",
  "No Index Statistics supplied in the loaded RV Book",
];
const INDEX_BASIS = "Index quotes · price and Δ1M in points · YTM in % · spreads in bps";
const P_GRID = "grid grid-cols-1 gap-x-4 gap-y-1 text-caption tabular-nums min-[420px]:grid-cols-2";
const ok = (v: number | null | undefined): v is number => v != null && Number.isFinite(v);

function rankOf(r: QueryRow): number | null {
  const rk = r.ratingRank;
  if (rk != null && Number.isInteger(rk) && rk >= 1 && rk <= 23) return rk;
  const raw = (r.composite ?? "").trim().toUpperCase();
  const c = raw.replace(/\s*\*[+-]?$/, "");
  if (!c || c === "NR") return null;
  if (c === "SD" || c === "RD" || c === "SD/RD") return 22;
  const i = RATINGS.indexOf(c);
  return i >= 0 ? i + 1 : ((m) => (m >= 0 ? m + 1 : null))(MOODYS.indexOf(c));
}
const bucketOf = (r: QueryRow) =>
  BUCKETS.find((bucket) => bucket === r.ratingBucket?.trim()) ??
  BUCKETS[((rk) => (rk === null ? 4 : rk <= 10 ? 0 : rk <= 13 ? 1 : rk <= 16 ? 2 : 3))(rankOf(r))];
const rl = (l?: string | null, r?: number | null) =>
  serviceText(
    l?.trim() || (ok(r) && r >= 0.5 && r < 23.5 ? (RATINGS[Math.floor(r + 0.5) - 1] ?? "–") : "–"),
  );
const trPair = (t: Tr, w?: boolean) =>
  w
    ? `${rl(t.portfolioWeightedPriorLabel, t.portfolioWeightedPriorRank)} → ${rl(t.portfolioWeightedLatestLabel, t.portfolioWeightedLatestRank)}`
    : `${rl(t.priorMedianLabel, t.priorMedianRank)} → ${rl(t.latestMedianLabel, t.latestMedianRank)}`;
function medianCell(g: readonly QueryRow[], p: string | null, s: string) {
  const u = s === "dm" ? "bps" : s === "ytm" ? "%" : "x";
  const items = g.flatMap((r) => {
    if (s !== "dm" && s !== "ytm")
      return ((it) => (it ? [it] : []))(SC.readRatio(r, p, s.split(" "), "x"));
    const raw = s === "dm" ? r.rv?.mid_3y_dm : r.rv?.mid_ytm;
    const v = raw == null ? null : dec(String(raw).trim().replace(/%$/, ""));
    return v === null ? [] : [{ v, u, c: SC.rowCcy(r), k: null }];
  });
  return SC.cohortMedian(items, u).display;
}
function trendSvg(pts: NonNullable<Tr["trendPoints"]>, showW: boolean) {
  const vs = pts.flatMap((p) => [p.medianRank, showW ? p.weightedRank : null]).filter(ok);
  const lo = Math.max(1, Math.floor(Math.min(...vs)));
  const hi = Math.min(23, Math.ceil(Math.max(...vs)));
  const plotTop = 14;
  const plotHeight = 78;
  const flat = lo === hi;
  const midY = plotTop + plotHeight / 2;
  const rankSpan = Math.max(1, hi - lo);
  const dates = pts.map((point) => Date.parse(point.date));
  const start = dates[0] ?? 0;
  const span = Math.max(1, (dates.at(-1) ?? start) - start);
  const dOf = (k: "medianRank" | "weightedRank") =>
    pts
      .map((p, i) => {
        const v = p[k];
        if (!ok(v)) return "";
        const x = (42 + (((dates[i] ?? start) - start) / span) * 276).toFixed(1);
        const y = (flat ? midY : plotTop + ((v - lo) / rankSpan) * plotHeight).toFixed(1);
        return `${i && ok(pts[i - 1]?.[k]) ? "L" : "M"}${x},${y}${!ok(pts[i - 1]?.[k]) && !ok(pts[i + 1]?.[k]) ? "h0.5" : ""}`;
      })
      .filter(Boolean)
      .join(" ");
  const [mD, wD] = [dOf("medianRank"), showW ? dOf("weightedRank") : ""];
  const dt = (i: number) => serviceText(pts.at(i)?.date ?? "");
  const tx = (x: number, y: number, s: string) => (
    <text x={x} y={y}>
      {s}
    </text>
  );
  return (
    <figure className="grid min-w-0 gap-1">
      <ul
        role="list"
        aria-label="Rating trend series"
        className="flex flex-wrap gap-x-4 gap-y-1 text-caption text-text-small-strong"
      >
        {mD && (
          <li className="inline-flex items-center gap-1.5">
            <span aria-hidden="true" className="w-4 border-t-2 border-chart-1" />
            Median
          </li>
        )}
        {wD && (
          <li className="inline-flex items-center gap-1.5">
            <span aria-hidden="true" className="w-4 border-t-2 border-dashed border-chart-2" />
            Portfolio-weighted
          </li>
        )}
      </ul>
      <svg
        role="img"
        aria-label="Composite rating trend"
        viewBox="0 0 360 112"
        className="h-28 w-full fill-current"
        fontSize={12}
      >
        <g fill="none" strokeWidth={2}>
          {mD && <path d={mD} stroke="var(--color-chart-1)" />}
          {wD && <path d={wD} stroke="var(--color-chart-2)" strokeDasharray="4 3" />}
        </g>
        {tx(2, (flat ? midY : plotTop) + 4, rl(null, lo))}
        {!flat && tx(2, plotTop + plotHeight + 4, rl(null, hi))}
        {tx(42, 110, dt(0))}
        {tx(245, 110, dt(-1))}
      </svg>
    </figure>
  );
}
function hasRatingCardData(
  eligible: readonly QueryRow[],
  history: Tr | null,
  idxRows: readonly IndexStatRow[],
  rvLoaded: boolean,
) {
  return (
    eligible.some((r) => rankOf(r) !== null) ||
    history?.historyRetained != null ||
    (rvLoaded && (Boolean(history) || idxRows.length > 0))
  );
}

function buildRatingCounts(eligible: readonly QueryRow[]) {
  const counts = new Map<string, number>();
  eligible.forEach((r) => {
    const l = RATINGS[(rankOf(r) ?? 0) - 1] ?? "NR";
    counts.set(l, (counts.get(l) ?? 0) + 1);
  });
  return { counts, maxC: Math.max(1, ...counts.values()) };
}

function bucketMedianRow({ bucket, total, medians }: RatingBucket, onTrace?: TraceAction) {
  return [
    bucket,
    String(total),
    ...MEDIAN_COLUMNS.map(([key, unit, label]) => {
      const cell = medians[key];
      return cell.value == null ? (
        "–"
      ) : (
        <span key={key}>
          {SC.fmtGrid(cell.value, unit)}
          <MonitorTrace id={cell.traceId} label={`${bucket} ${label}`} onTrace={onTrace} />
        </span>
      );
    }),
  ] as const;
}

function buildMedianRows(
  ratingBuckets: readonly RatingBucket[] | undefined,
  eligible: readonly QueryRow[],
  periodKey: string | null,
  onTrace?: TraceAction,
) {
  return ratingBuckets
    ? ratingBuckets.map((b) => bucketMedianRow(b, onTrace))
    : BUCKETS.flatMap((b) => {
        const g = eligible.filter((r) => bucketOf(r) === b);
        return g.length
          ? [
              [
                b,
                String(g.length),
                ...MEDIAN_FIELDS.map((s) => serviceText(medianCell(g, periodKey, s))),
              ] as const,
            ]
          : [];
      });
}

function buildIndexRows(idxRows: readonly IndexStatRow[]) {
  return idxRows.map(
    (i) =>
      [
        serviceText(i.indexName || "–"),
        serviceText(i.currency || "–"),
        ...IDX_COLS.map(([k, u]) => SC.fmtGrid(i[k], u)),
      ] as const,
  );
}

function hasLegacyComparison(history: Tr | null, tr: Tr | null | undefined) {
  return Boolean(
    tr && !history?.windows && ((tr.matched ?? 0) > 0 || (!tr.gapReason && tr.matched != null)),
  );
}

function deriveTransitionWindow(history: Tr | null, selWin: WinId | null) {
  const win =
    selWin ?? (WIN_C.some(([w]) => w === history?.window) ? (history?.window as WinId) : "3M");
  const tr = history?.windows ? history.windows[win] : history;
  const available = history?.historyRetained === true && Boolean(history.windows);
  const legacyComparison = hasLegacyComparison(history, tr);
  const hasComparison =
    history?.historyRetained !== false && (tr?.hasComparison ?? legacyComparison);
  const gap = tr?.gapReason || SC.historyAvailability(history);
  return { win, tr, available, hasComparison, gap };
}

function deriveTransitionPoints(
  history: Tr | null,
  tr: Tr | null | undefined,
  win: WinId,
  available: boolean,
  hasComparison: boolean,
  portfolioActive: boolean | undefined,
) {
  const wp = hasComparison && tr && portfolioActive ? trPair(tr, true) : "";
  const sorted = [...(tr?.trendPoints ?? [])].sort((a, b) => a.date.localeCompare(b.date));
  const last = Date.parse(sorted.at(-1)?.date ?? "");
  const day = WIN_DAYS[win] * 86_4e5;
  const cut =
    !history?.windows && win !== tr?.window && !Number.isNaN(last) ? last - day : -Infinity;
  const pts = sorted.filter((pt) => !(Date.parse(pt.date) < cut));
  const hasChart =
    (available || hasComparison) &&
    pts.filter((x) => ok(x.medianRank) || (portfolioActive && ok(x.weightedRank))).length >=
      (available ? 2 : 3);
  return { wp, pts, hasChart };
}

function HistogramBars({
  buckets,
  counts,
  maxC,
}: {
  buckets: readonly string[];
  counts: Map<string, number>;
  maxC: number;
}) {
  return buckets.map((l) => {
    const c = counts.get(l) ?? 0;
    const width = `${String((c / maxC) * 100)}%`;
    return (
      <div key={l} className="grid grid-cols-[3.25rem_1fr_2rem] items-center gap-2 py-0.5">
        <span className="font-medium text-text-primary">{l}</span>
        <span aria-hidden="true" className="h-2 rounded-full bg-surface-subtle">
          {c > 0 && <span className="block h-full rounded-full bg-chart-1" style={{ width }} />}
        </span>
        <span className="text-right text-text-small-strong">{c}</span>
      </div>
    );
  });
}

function TransitionComparisonSummary({
  tr,
  win,
  wp,
  onTrace,
}: {
  tr: Tr;
  win: WinId;
  wp: string;
  onTrace?: TraceAction;
}) {
  return (
    <>
      <div>
        <span>{`${String(tr.upgrades)} upgrades · ${String(tr.downgrades)} downgrades · ${String(tr.unchanged)} unchanged (${String(tr.matched)} / ${String(tr.total)})`}</span>
        <MonitorTrace
          id={tr.traceId}
          label={`${win} rating transitions and medians`}
          onTrace={onTrace}
        />
      </div>
      <p className={M}>{`Median composite rating: ${trPair(tr)}`}</p>
      {wp && wp !== "– → –" && (
        <p className={M}>
          {`Portfolio-weighted rating: ${wp}`}
          {tr.portfolioWeightedPriorTraceId && (
            <MonitorTrace
              id={tr.portfolioWeightedPriorTraceId}
              label="prior weighted rating"
              onTrace={onTrace}
            />
          )}
          {tr.portfolioWeightedLatestTraceId && (
            <MonitorTrace
              id={tr.portfolioWeightedLatestTraceId}
              label="latest weighted rating"
              onTrace={onTrace}
            />
          )}
        </p>
      )}
    </>
  );
}

function TransitionDatedTraces({
  pts,
  portfolioActive,
  onTrace,
}: {
  pts: NonNullable<Tr["trendPoints"]>;
  portfolioActive?: boolean;
  onTrace?: TraceAction;
}) {
  return (
    <Expanding summary="Dated rating values and traces">
      <ul>
        {pts.map((pt) => (
          <li key={pt.date}>
            {serviceText(pt.date)} · Median {rl(null, pt.medianRank)}
            {pt.traceId && (
              <MonitorTrace
                id={pt.traceId}
                label={`median rating on ${pt.date}`}
                onTrace={onTrace}
              />
            )}
            {portfolioActive && (
              <>
                {" "}
                · Weighted {rl(null, pt.weightedRank)}
                {` (${String(pt.weightedCount ?? 0)} / ${String(pt.total ?? 0)} rated)`}
                {pt.weightedTraceId && (
                  <MonitorTrace
                    id={pt.weightedTraceId}
                    label={`weighted rating on ${pt.date}`}
                    onTrace={onTrace}
                  />
                )}
              </>
            )}
          </li>
        ))}
      </ul>
    </Expanding>
  );
}

const G_SPLIT = "grid items-start gap-4 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]";

function BucketBreakdown({ rows }: { rows: readonly QueryRow[] }) {
  const rowsOut = BUCKETS.flatMap((b) => {
    const ms = rows.filter((r) => bucketOf(r) === b);
    const names = ms.map((r) => serviceText(r.name?.trim() || "–")).join(", ");
    return ms.length ? [[b, String(ms.length), names]] : [];
  });
  if (!rowsOut.length) return null;
  const hdrs = ["Bucket", "n", "Issuers"];
  return (
    <SC.WorkbenchTable label="Rating bucket breakdown" headers={hdrs} rows={rowsOut} wrapText />
  );
}

function TransitionsPanel({
  history,
  win,
  setSelWin,
  tr,
  available,
  hasComparison,
  gap,
  wp,
  pts,
  hasChart,
  expanded,
  portfolioActive,
  onTrace,
}: {
  history: Tr | null;
  win: WinId;
  setSelWin: (w: WinId) => void;
  tr: Tr | null | undefined;
  available: boolean;
  hasComparison: boolean;
  gap: string;
  wp: string;
  pts: NonNullable<Tr["trendPoints"]>;
  hasChart: boolean;
  expanded: boolean;
  portfolioActive?: boolean;
  onTrace?: TraceAction;
}) {
  const hdrs = ["Date", "Median", ...(portfolioActive ? ["Weighted", "Rated"] : [])];
  const ptRows = pts.map((pt) => [
    serviceText(pt.date),
    rl(null, pt.medianRank),
    ...(portfolioActive
      ? [rl(null, pt.weightedRank), `${String(pt.weightedCount ?? 0)} / ${String(pt.total ?? 0)}`]
      : []),
  ]);
  return (
    <>
      {(available || hasComparison) && (
        <div className="flex flex-wrap items-center gap-2">
          <SC.Chips label="Rating trend window" items={WIN_C} v={win} set={setSelWin} />
        </div>
      )}
      {hasComparison && tr && (
        <TransitionComparisonSummary tr={tr} win={win} wp={wp} onTrace={onTrace} />
      )}
      {(!hasComparison || tr?.gapReason) && <p className={M}>{serviceText(gap)}</p>}
      {portfolioActive && history?.partialWeight && <p className={M}>Partial portfolio weights</p>}
      {hasChart && expanded ? (
        <div className={G_SPLIT}>
          {trendSvg(pts, Boolean(portfolioActive))}
          <SC.WorkbenchTable label="Rating transition points" headers={hdrs} rows={ptRows} />
        </div>
      ) : (
        hasChart && trendSvg(pts, Boolean(portfolioActive))
      )}
      {hasChart && pts.some((pt) => pt.traceId || pt.weightedTraceId) && (
        <TransitionDatedTraces pts={pts} portfolioActive={portfolioActive} onTrace={onTrace} />
      )}
    </>
  );
}

export function MonitorRatingTabbedCard(
  p: Record<"rvLoaded" | "expanded", boolean> & {
    rows: readonly QueryRow[];
    monitor?: QueryPayload["monitor"];
    periodKey: string | null;
    portfolioActive?: boolean;
    onToggleExpand: () => void;
    onTrace?: TraceAction;
  },
) {
  const [tab, setTab] = useState<TabId>("histogram");
  const [selWin, setSelWin] = useState<WinId | null>(null);
  const [showEmptyBuckets, setShowEmptyBuckets] = useState(false);
  const [plotRef, plotWidth] = useWidth<HTMLDivElement>(460);
  const history = p.monitor?.ratingTransitions ?? null;
  const idxRows: readonly IndexStatRow[] = p.monitor?.indexStatistics ?? [];
  const eligible = p.rows.filter(isEligibleRun);
  if (!hasRatingCardData(eligible, history, idxRows, p.rvLoaded)) return null;

  const { counts, maxC } = buildRatingCounts(eligible);
  const medianRows = buildMedianRows(p.monitor?.ratingBuckets, eligible, p.periodKey, p.onTrace);
  const iRows = buildIndexRows(idxRows);
  const { win, tr, available, hasComparison, gap } = deriveTransitionWindow(history, selWin);
  const { wp, pts, hasChart } = deriveTransitionPoints(
    history,
    tr,
    win,
    available,
    hasComparison,
    p.portfolioActive,
  );
  const view = tab === "histogram" || (tab === "transitions" && hasChart) ? "chart" : "table";
  const allBuckets = [...RATINGS, "NR"];
  const populatedBuckets = allBuckets.filter((l) => (counts.get(l) ?? 0) > 0);
  const emptyBucketCount = allBuckets.length - populatedBuckets.length;
  const visibleBuckets = showEmptyBuckets ? allBuckets : populatedBuckets;
  const subtitle = tab === "index" ? (p.rvLoaded ? INDEX_BASIS : undefined) : "Composite scale (1–23)";
  return (
    <WorkbenchBentoCard
      title="Ratings & index"
      subtitle={subtitle}
      kind="mixed"
      expandRevealsDetail
      activeView={view}
      expanded={p.expanded}
      onToggleExpand={p.onToggleExpand}
    >
      <Tabs
        selectedKey={tab}
        onSelectionChange={(k) => {
          setTab(k as TabId);
        }}
        className="grid gap-3"
      >
        <TabList aria-label="Rating and index views" className="border-b border-border-hairline">
          {TABS.map(([id, l]) => (
            <Tab id={id} key={id} className="min-h-8 pt-1 pb-2">
              {l}
            </Tab>
          ))}
        </TabList>
        <TabPanel id="histogram" className={p.expanded ? G_SPLIT : "grid gap-2"}>
          {visibleBuckets.length > 0 ? (
            <div ref={plotRef} data-plot-width={plotWidth} className={P_GRID}>
              <HistogramBars buckets={visibleBuckets} counts={counts} maxC={maxC} />
            </div>
          ) : (
            <p className={M}>No rated issuers in scope.</p>
          )}
          {p.expanded && <BucketBreakdown rows={eligible} />}
          {emptyBucketCount > 0 && (
            <div className="col-span-full flex flex-wrap items-center justify-between gap-2 pt-1">
              <span className="text-caption text-text-small-strong">
                {showEmptyBuckets
                  ? `Showing all ${String(allBuckets.length)} rating buckets`
                  : `${String(emptyBucketCount)} empty rating ${emptyBucketCount === 1 ? "bucket" : "buckets"} hidden`}
              </span>
              <Button
                size="sm"
                color="tertiary"
                className="min-h-8 min-w-8"
                aria-expanded={showEmptyBuckets}
                onPress={() => {
                  setShowEmptyBuckets((prev) => !prev);
                }}
              >
                {showEmptyBuckets ? "Hide empty rating buckets" : "Show empty rating buckets"}
              </Button>
            </div>
          )}
        </TabPanel>
        <TabPanel id="transitions" className="grid gap-2 text-small tabular-nums">
          <TransitionsPanel
            history={history}
            win={win}
            setSelWin={setSelWin}
            tr={tr}
            available={available}
            hasComparison={hasComparison}
            gap={gap}
            wp={wp}
            pts={pts}
            hasChart={hasChart}
            expanded={p.expanded}
            portfolioActive={p.portfolioActive}
            onTrace={p.onTrace}
          />
        </TabPanel>
        <TabPanel id="medians" className="grid gap-2">
          <p className="text-caption text-text-small-strong">
            n ≥ 3 per metric · Unverified &amp; preview excluded
          </p>
          <SC.WorkbenchTable label="Rating medians" headers={MEDIAN_HEADERS} rows={medianRows} />
        </TabPanel>
        <TabPanel id="index" className="grid gap-2">
          {p.rvLoaded && iRows.length > 0 ? (
            <SC.WorkbenchTable label="Index statistics" headers={IDX_HDR} rows={iRows} />
          ) : (
            <p className={M}>{NO_IDX[p.rvLoaded ? 1 : 0]}</p>
          )}
        </TabPanel>
      </Tabs>
    </WorkbenchBentoCard>
  );
}
