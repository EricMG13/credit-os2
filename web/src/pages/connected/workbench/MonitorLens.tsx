import { useCallback, useState, type ReactNode } from "react";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Expanding } from "@/components/kit/Expanding";
import { temperatureMark, type CreditBands } from "@/utils/creditColour";
import { compareDecimal, readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { TemperatureDot } from "../coverage/TemperatureDot";
import { hasScorePair, MonitorHeatmapCard } from "./MonitorHeatmapCard";
import { MonitorMoversCard } from "./MonitorMoversCard";
import { MonitorRatingTabbedCard } from "./MonitorRatingTabbedCard";
import { MonitorScorecardCard, sectorMeans } from "./MonitorScorecardCard";
import { MonitorSectorChartCard } from "./MonitorSectorChartCard";
import { WorkbenchBentoRow } from "./WorkbenchBentoCard";
import { MonitorKpiRow } from "./MonitorKpiRow";
import { ScopedSignalStrip } from "./ScopedSignalStrip";
import { isEligibleRun } from "./workbenchApi";
import type { HeatmapCell, QueryPayload, QueryRow, TraceAction } from "./workbenchTypes";

const tones = { compliant: "brand", watch: "warning", breached: "error", unknown: "gray" } as const;
type ExpandCard = "heatmap" | "scorecard" | "sector" | "rating";
const flip = (card: ExpandCard) => (c: ExpandCard | null) => (c === card ? null : card);
export const written = (v?: string | number | null) => serviceText(String(v ?? "").trim() || "–");
export const rvText = (v: string | number | null | undefined, unit: string) =>
  serviceText(displayNumber(v == null ? null : String(v), unit, "grid"));
export type SummaryProps = {
  data: QueryPayload;
  issuer?: string | null;
  periodKey: string | null;
  showRec: boolean;
  onIssuer: (k: string, e: { target: Element }) => void;
  onTrace: (id: string, e: { target: Element }) => void;
  onOpenScreener?: () => void;
  bands?: CreditBands;
};
export const SUMMARY_GROUPS = [
  ["Issuer", 3],
  ["Credit", 3],
  ["Market / RV", 2],
] as const;
export const SUMMARY_COLS =
  "Select,Name,As of,Rating,Net leverage,Interest coverage,3Y DM (bps),Δ1M (pts)".split(",");
export const LinkBtn = ({
  onPress,
  children,
}: {
  onPress: (e: { target: Element }) => void;
  children: string;
}) => (
  <Button size="sm" color="link-gray" className="min-h-8 min-w-8" onPress={onPress}>
    {children}
  </Button>
);
export const toggleKey = (prev: Set<string>, key: string) => {
  const next = new Set(prev);
  if (!next.delete(key)) next.add(key);
  return next;
};

export function medianMark(
  cell: NonNullable<NonNullable<QueryRow["cp1"]>["ratio"]>[string] | undefined,
  stats: QueryPayload["cohortStats"],
) {
  const val = readDecimal(cell?.value ?? "");
  const med = stats ? readDecimal(stats.median) : null;
  const g = cell?.cohort_key;
  if (!val || !med || !stats || !g || cell.unit !== "x" || g.length !== stats.cohort_key.length)
    return null;
  if (!g.every((p, i) => p === stats.cohort_key[i])) return null;
  const side = compareDecimal(val, med);
  const words = `${side === 0 ? "At" : side > 0 ? "Above" : "Below"} cohort median, computed`;
  return (
    <span className="cs-cov-position" title={words} role="img" aria-label={words}>
      {side === 0 ? "○" : side > 0 ? "△" : "▽"}
    </span>
  );
}

export function ratio(
  row: QueryRow,
  period: string | null,
  metric: "netLeverage" | "interestCover",
  bands?: CreditBands,
  stats?: QueryPayload["cohortStats"],
) {
  const ratios = period ? (row.ratios?.[period] ?? row.cp1?.ratios?.[period]) : row.cp1?.ratio;
  const cell =
    metric === "netLeverage"
      ? (ratios?.net_debt_to_ebitda ?? ratios?.net_leverage)
      : ratios?.ebitda_to_cash_interest;
  const ok = isEligibleRun(row);
  const text = displayNumber(cell?.value, cell?.unit, "grid");
  const mark =
    cell?.unit?.toLowerCase() === "x" ? temperatureMark(metric, cell.value, bands) : null;
  return (
    <span className="inline-flex items-center gap-1">
      {serviceText(text !== "–" && cell?.origin === "computed" ? `${text} · computed` : text)}
      {mark && <TemperatureDot mark={mark} />}
      {ok && stats && stats.count >= 3 && medianMark(cell, stats)}
    </span>
  );
}

export function MonitorLens({
  data,
  periodKey = null,
  showRec,
  canStart,
  children,
  heatmapRows,
  activeCell,
  onSelectCell,
  onIssuer,
  onTrace,
}: {
  data: QueryPayload;
  periodKey?: string | null;
  showRec: boolean;
  canStart: boolean;
  children: ReactNode;
  heatmapRows: readonly QueryRow[];
  activeCell: HeatmapCell | null;
  onSelectCell: (cell: HeatmapCell) => void;
  onIssuer?: (key: string, event: { target: Element }) => void;
  onTrace?: TraceAction;
}) {
  const { portfolioSummary: fund, monitor, signalState, signalStories } = data;
  const [expanded, setExpanded] = useState<ExpandCard | null>(null);
  const toggleHeatmap = useCallback(() => {
    setExpanded(flip("heatmap"));
  }, []);
  const toggleScorecard = useCallback(() => {
    setExpanded(flip("scorecard"));
  }, []);
  const toggle = (card: ExpandCard) => {
    setExpanded(flip(card));
  };
  const eligibleRows = data.rows.filter(isEligibleRun);
  const eligibleScope = heatmapRows.filter(isEligibleRun);
  const noFactors = monitor?.sectors
    ? monitor.sectors.every(({ factors }) => factors.length === 0)
    : sectorMeans(eligibleScope, false).every(({ count }) => count === 0);
  const noPairs = showRec && !eligibleScope.some(hasScorePair);
  const rvLoaded = Boolean(monitor?.rvLoaded);
  const shared = { rows: data.rows, periodKey, rvLoaded, onTrace };
  const missing = [
    noFactors && "Fundamental credit",
    noPairs && "Credit Score × Valuation",
    monitor?.hasDownside === false && "Downside stress",
    monitor?.hasCovenants === false && "Covenants",
    fund?.limits.length === 0 && "Mandate compliance",
  ].filter(Boolean);
  return (
    <>
      <MonitorKpiRow data={data} showRec={showRec} onTrace={onTrace} />
      {children}
      {(!noPairs || !noFactors) && (
        <WorkbenchBentoRow stretch>
          {!noPairs && (
            <MonitorHeatmapCard
              rows={eligibleScope}
              showRec={showRec}
              activeCell={activeCell}
              onSelectCell={onSelectCell}
              expanded={expanded === "heatmap"}
              onToggleExpand={toggleHeatmap}
            />
          )}
          {!noFactors && (
            <MonitorScorecardCard
              rows={eligibleRows}
              groups={monitor?.sectors}
              onTrace={onTrace}
              rvLoaded={rvLoaded}
              expanded={expanded === "scorecard"}
              onToggleExpand={toggleScorecard}
            />
          )}
        </WorkbenchBentoRow>
      )}
      <WorkbenchBentoRow>
        <MonitorSectorChartCard
          {...shared}
          monitor={monitor}
          expanded={expanded === "sector"}
          onToggleExpand={toggle.bind(null, "sector")}
        />
        <MonitorRatingTabbedCard
          {...shared}
          monitor={monitor}
          portfolioActive={Boolean(fund)}
          expanded={expanded === "rating"}
          onToggleExpand={toggle.bind(null, "rating")}
        />
      </WorkbenchBentoRow>
      {fund && (fund.limits.length || fund.uncoveredHoldings.length) > 0 && (
        <section className="cs-cov-card grid gap-4 text-small tabular-nums">
          {fund.limits.length > 0 && (
            <div>
              <h2 className="font-semibold">Mandate compliance</h2>
              <ul className="divide-y divide-border-hairline">
                {fund.limits.map((l, i) => (
                  <li
                    key={i}
                    className="grid grid-cols-[2fr_repeat(3,1fr)_auto] items-center gap-3 py-2"
                  >
                    <strong>{written(l.parameter)}</strong>
                    <span>Limit {written(l.limit)}</span>
                    <span>Exposure {written(l.currentExposure)}</span>
                    <span>Headroom {written(l.headroom)}</span>
                    <Badge color={tones[l.state]}>{l.state}</Badge>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {fund.uncoveredHoldings.length > 0 && (
            <div>
              <h2 className="font-semibold">Uncovered holdings</h2>
              <ul className="divide-y divide-border-hairline">
                {fund.uncoveredHoldings.map(({ row, borrower, identifiers, weight }) => (
                  <li key={row} className="flex items-center gap-3 py-1">
                    <strong>{written(borrower?.trim() || identifiers[0])}</strong>
                    <span>{serviceText(displayNumber(weight, "%"))}</span>
                    {canStart && borrower?.trim() && (
                      <a
                        className="inline-flex min-h-8 items-center text-text-link hover:underline"
                        href={`/start?issuer=${encodeURIComponent(borrower)}`}
                      >
                        Start run →
                      </a>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
      <WorkbenchBentoRow>
        <MonitorMoversCard
          rows={data.rows}
          rvLoaded={rvLoaded}
          fullWidth={signalState == null}
          onIssuer={onIssuer}
          onTrace={onTrace}
          history={monitor?.ratingTransitions}
        />
        <ScopedSignalStrip
          className="col-span-12 @[1004px]:col-span-6"
          signalState={signalState}
          signalStories={signalStories}
        />
      </WorkbenchBentoRow>
      {missing.length > 0 && (
        <Expanding
          className="justify-self-start text-small text-text-small-strong"
          summary={`What's missing · ${String(missing.length)}`}
          triggerClassName="cs-cov-flag inline-flex min-h-8 items-center rounded-[var(--cs-radius-chip)] px-1.5 text-caption text-text-small-strong"
        >
          <p className="px-3 py-1">{missing.join(" · ")}</p>
        </Expanding>
      )}
    </>
  );
}
