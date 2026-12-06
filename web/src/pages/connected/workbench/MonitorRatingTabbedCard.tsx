import { useState } from "react";
import { Tab, TabList, TabPanel, Tabs } from "@/components/application/tabs/tabs";
import { Badge } from "@/components/base/badges/badges";
import { displayNumber } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { dec } from "../coverage/coverageMath";
import { useWidth } from "../coverage/useWidth";
import { cohortMedian, ratioCell, WorkbenchTable } from "./MonitorSectorChartCard";
import { WorkbenchBentoCard } from "./WorkbenchBentoCard";
import { isEligibleRun } from "./workbenchApi";
import type { IndexStatRow, QueryPayload, QueryRow } from "./workbenchTypes";

type TabId = "histogram" | "transitions" | "averages" | "index";
const RATINGS =
  "AAA AA+ AA AA- A+ A A- BBB+ BBB BBB- BB+ BB BB- B+ B B- CCC+ CCC CCC- CC C SD/RD D".split(" ");
const MOODYS =
  "AAA AA1 AA2 AA3 A1 A2 A3 BAA1 BAA2 BAA3 BA1 BA2 BA3 B1 B2 B3 CAA1 CAA2 CAA3 CA".split(" ");
const BUCKETS = "BBB and above,BB,B,CCC and below,NR".split(",");
const TABS =
  "histogram:Histogram,transitions:Transitions,averages:Rating Averages,index:Index Stats"
    .split(",")
    .map((s) => s.split(":") as [TabId, string]);
const AVG_HDR = "Bucket,n,Net Lev,Gross Lev,Int Cov,Mid 3Y DM,Mid YTM".split(",");
const IDX_HDR = "Index,Ccy,Avg Price,YTM,3Y DM,OAS,Z-Spread,Δ1M".split(",");
const IDX_COLS = "avgPrice:,ytm:%,dm3y:bps,oas:bps,zSpread:bps,delta1m:pts"
  .split(",")
  .map((s) => s.split(":") as [keyof IndexStatRow, string]);
const AVG_SPECS = [
  ["x", ["net_debt_to_ebitda", "net_leverage"]],
  ["x", ["total_debt_to_ebitda", "gross_leverage"]],
  ["x", ["ebitda_to_cash_interest"]],
  ["bps", "dm"],
  ["%", "ytm"],
] as const;

function rankOf(r: QueryRow): number | null {
  const rk = r.ratingRank;
  if (rk != null && Number.isInteger(rk) && rk >= 1 && rk <= 23) return rk;
  const clean = (r.composite ?? "")
    .trim()
    .toUpperCase()
    .replace(/\*[+-]?$/, "");
  if (!clean || clean === "NR") return null;
  if (clean === "SD" || clean === "RD" || clean === "SD/RD") return 22;
  const i = RATINGS.indexOf(clean);
  return i >= 0 ? i + 1 : ((m) => (m >= 0 ? m + 1 : null))(MOODYS.indexOf(clean));
}
function bucketOf(r: QueryRow) {
  if (r.ratingBucket?.trim()) return r.ratingBucket.trim();
  const rk = rankOf(r);
  return rk === null
    ? "NR"
    : rk <= 10
      ? "BBB and above"
      : rk <= 13
        ? "BB"
        : rk <= 16
          ? "B"
          : "CCC and below";
}
const fmt = (v: string | number | null | undefined, u: string) =>
  serviceText(displayNumber(v == null ? null : String(v), u, "grid"));
const rl = (l: string | null | undefined, r: number | null) =>
  serviceText(l ?? (r ? (RATINGS[r - 1] ?? "–") : "–"));
const avgCell = (
  g: readonly QueryRow[],
  p: string | null,
  u: string,
  s: readonly string[] | "dm" | "ytm",
) => {
  const vals = g.flatMap((r) => {
    const raw =
      s === "dm" ? r.rv?.mid_3y_dm : s === "ytm" ? r.rv?.mid_ytm : ratioCell(r, p, s)?.value;
    const d = raw == null ? null : dec(String(raw).trim().replace(/%$/, ""));
    return d === null ? [] : [d];
  });
  return cohortMedian(vals, u).display;
};
const HGRID = "grid grid-cols-1 gap-x-4 gap-y-1 text-caption tabular-nums min-[420px]:grid-cols-2";
const HROW = "grid grid-cols-[3.25rem_1fr_2rem] items-center gap-2 py-0.5";
const MUTED = "text-small text-text-secondary";

export function MonitorRatingTabbedCard(p: {
  rows: readonly QueryRow[];
  monitor?: QueryPayload["monitor"];
  periodKey: string | null;
  rvLoaded: boolean;
  expanded: boolean;
  onToggleExpand: () => void;
}) {
  const [tab, setTab] = useState<TabId>("histogram");
  const [plotRef, plotWidth] = useWidth<HTMLDivElement>(460);
  const tr = p.monitor?.ratingTransitions ?? null;
  const indexRows: readonly IndexStatRow[] = p.monitor?.indexStatistics ?? [];
  if (!p.rows.some((r) => rankOf(r) !== null) && !tr && !(p.rvLoaded && indexRows.length > 0))
    return null;

  const counts = new Map<string, number>([...RATINGS, "NR"].map((l) => [l, 0]));
  for (const r of p.rows) {
    const rk = rankOf(r);
    const l = rk ? (RATINGS[rk - 1] ?? "NR") : "NR";
    counts.set(l, (counts.get(l) ?? 0) + 1);
  }
  const maxC = Math.max(1, ...counts.values());
  const eligible = p.rows.filter(isEligibleRun);
  const bucketRows = BUCKETS.map((b) => {
    const g = eligible.filter((r) => bucketOf(r) === b);
    return {
      bucket: b,
      n: g.length,
      cells: AVG_SPECS.map(([u, s]) => avgCell(g, p.periodKey, u, s)),
    };
  }).filter((i) => i.n > 0);
  const hasTr =
    Boolean(tr) && tr?.historyRetained !== false && !(tr?.matched === 0 && tr.gapReason);
  const trGap =
    tr?.historyRetained && tr.gapReason
      ? serviceText(tr.gapReason)
      : "Retain RV history is off — no stored rating history";
  const idxGap = !p.rvLoaded
    ? "RV Book not loaded"
    : "No Index Statistics supplied in the loaded RV Book";
  const view = tab === "histogram" || tab === "transitions" ? "chart" : "table";
  const onTab = (k: unknown) => {
    setTab(k as TabId);
  };
  const histRows = [...RATINGS, "NR"].map((label) => {
    const c = counts.get(label) ?? 0;
    const style = { width: `${String(Math.max(4, Math.round((c / maxC) * 100)))}%` };
    return (
      <div key={label} className={HROW}>
        <span className="font-medium text-text-primary">{label}</span>
        <span aria-hidden="true" className="h-2 rounded-full bg-surface-subtle">
          {c > 0 && <span className="block h-full rounded-full bg-text-link" style={style} />}
        </span>
        <span className="text-right text-text-secondary">{c}</span>
      </div>
    );
  });
  const avgEl = bucketRows.map((r) => (
    <tr key={r.bucket}>
      <th scope="row">{r.bucket}</th>
      <td>{r.n}</td>
      {r.cells.map((v, i) => (
        <td key={i}>{serviceText(v)}</td>
      ))}
    </tr>
  ));
  const idxEl = indexRows.map((i, idx) => (
    <tr key={i.indexId ?? `${i.indexName}-${String(idx)}`}>
      <th scope="row">{serviceText(i.indexName || "–")}</th>
      <td>{serviceText(i.currency || "–")}</td>
      {IDX_COLS.map(([k, u]) => (
        <td key={k}>{fmt(i[k], u)}</td>
      ))}
    </tr>
  ));

  return (
    <WorkbenchBentoCard
      title="Ratings & index"
      subtitle="Composite scale (1–23) · Dynamic bucket medians"
      kind="mixed"
      activeView={view}
      expanded={p.expanded}
      onToggleExpand={p.onToggleExpand}
    >
      <Tabs selectedKey={tab} onSelectionChange={onTab} className="grid gap-3">
        <TabList aria-label="Rating and index views" className="border-b border-border-hairline">
          {TABS.map(([id, label]) => (
            <Tab id={id} key={id} className="min-h-8 pt-1 pb-2">
              {label}
            </Tab>
          ))}
        </TabList>
        <TabPanel id="histogram">
          <div ref={plotRef} data-plot-width={plotWidth} className={HGRID}>
            {histRows}
          </div>
        </TabPanel>
        <TabPanel id="transitions" className="grid gap-2 text-small tabular-nums">
          {hasTr && tr ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Badge size="sm">computed</Badge>
                <span>{`${String(tr.upgrades)} upgrades · ${String(tr.downgrades)} downgrades · ${String(tr.unchanged)} unchanged (${String(tr.matched)} / ${String(tr.total)})`}</span>
              </div>
              <p className="text-text-secondary">{`Median composite rating: ${rl(tr.priorMedianLabel, tr.priorMedianRank)} → ${rl(tr.latestMedianLabel, tr.latestMedianRank)}`}</p>
            </>
          ) : (
            <p className={MUTED}>{trGap}</p>
          )}
        </TabPanel>
        <TabPanel id="averages" className="grid gap-2">
          <div className="flex flex-wrap items-center gap-2 text-caption text-text-secondary">
            <Badge size="sm">computed</Badge>
            <span>n ≥ 3 per metric · Unverified &amp; preview excluded</span>
          </div>
          <WorkbenchTable label="Dynamic rating averages" headers={AVG_HDR}>
            {avgEl}
          </WorkbenchTable>
        </TabPanel>
        <TabPanel id="index" className="grid gap-2">
          {p.rvLoaded && indexRows.length > 0 ? (
            <WorkbenchTable label="Index statistics" headers={IDX_HDR}>
              {idxEl}
            </WorkbenchTable>
          ) : (
            <p className={MUTED}>{idxGap}</p>
          )}
        </TabPanel>
      </Tabs>
    </WorkbenchBentoCard>
  );
}
