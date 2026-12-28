import { serviceText } from "../api";
import { isEligibleRun, monitorSector } from "./workbenchApi";
import { WorkbenchBentoCard } from "./WorkbenchBentoCard";
import { WorkbenchTable } from "./MonitorSectorChartCard";
import { MonitorTrace } from "./IssuerInspector";
import type { MonitorSector, QueryRow, TraceAction } from "./workbenchTypes";

// Factors are keyed by their published names in the coverage projection.
const factors = [
  "Scale",
  "Market position",
  "Regulatory exposure",
  "Technology",
  "Barriers to entry",
  "Leverage",
  "Free cash flow",
  "Liquidity",
  "Rating trend",
  "Geographic diversification",
  "Product diversification",
  "Market share",
  "Customer concentration",
  "Market access",
  "Maturity profile",
  "Interest cover",
  "Financial policy",
];

const CORE_NAMES = "Scale|Market position|Leverage|Free cash flow|Liquidity|Interest cover";
const CORE_FACTORS = new Set(CORE_NAMES.split("|"));
const isScore = (s: unknown): s is number =>
  typeof s === "number" && Number.isInteger(s) && s >= 1 && s <= 5;
const scalePct = (v: number) => Math.max(0, Math.min(100, ((v - 1) / 4) * 100));
const fmtRange = (a: number, b: number) => (a === b ? String(a) : `${String(a)}–${String(b)}`);
const parseMean = (v: unknown) => {
  const n = typeof v === "string" && !v.trim() ? NaN : Number(v ?? NaN);
  return Number.isFinite(n) ? n : null;
};
const fmtScore = (v: unknown) => (isScore(v) ? String(v) : "–");
const CAP_NUM = "text-caption text-text-small-strong tabular-nums";
const partialCell = (c: number, t: number) => (
  <span
    className={`text-right whitespace-nowrap ${CAP_NUM}`}
    aria-label={c < t ? `${String(c)} of ${String(t)} issuers supplied` : undefined}
  >
    {c < t ? `${String(c)} / ${String(t)}` : ""}
  </span>
);
function scoreBand(mean: number) {
  if (mean <= 2) return ["green", "bg-pastel-green-ink", "text-pastel-green-ink"] as const;
  if (mean <= 3) return ["grey", "bg-pastel-grey-ink", "text-pastel-grey-ink"] as const;
  if (mean <= 4) return ["amber", "bg-pastel-amber-ink", "text-pastel-amber-ink"] as const;
  return ["red", "bg-pastel-red-ink", "text-pastel-red-ink"] as const;
}
export function sectorMeans(rows: readonly QueryRow[], classified: boolean) {
  return factors.map((label) => {
    let count = 0;
    let sum = 0;
    let min = 6;
    let max = 0;
    for (const row of rows) {
      const score = row.factors?.[label];
      if (!isScore(score)) continue;
      count++;
      sum += score;
      if (score < min) min = score;
      if (score > max) max = score;
    }
    const mean =
      classified && count >= 3 ? Math.floor((200 * sum + count) / (2 * count)) / 100 : null;
    return { label, count, mean, min: count > 0 ? min : null, max: count > 0 ? max : null };
  });
}

export function MonitorScorecardCard({
  rows,
  groups,
  onTrace,
  rvLoaded,
  expanded,
  onToggleExpand,
}: {
  rows: readonly QueryRow[];
  groups?: MonitorSector[];
  onTrace?: TraceAction;
  rvLoaded: boolean;
  expanded: boolean;
  onToggleExpand: () => void;
}) {
  const sectors = new Map<string, QueryRow[]>();
  for (const row of rows.filter(isEligibleRun)) {
    const sector = monitorSector(row, rvLoaded);
    const members = sectors.get(sector);
    if (members) members.push(row);
    else sectors.set(sector, [row]);
  }
  const displayed = groups
    ? groups
        .filter(({ factors }) => factors.length > 0)
        .map(({ sector, total, factors: values }) => {
          const members = sectors.get(sector) ?? [];
          const byLabel = new Map(values.map((cell) => [cell.label, cell]));
          const means = sectorMeans(members, sector !== "Unclassified").map((s) => {
            const f = byLabel.get(s.label);
            return { ...s, count: f?.count ?? 0, traceId: f?.traceId, mean: parseMean(f?.value) };
          });
          return { sector, total, members, means };
        })
    : [...sectors].map(([sector, members]) => ({
        sector,
        total: members.length,
        members,
        means: sectorMeans(members, sector !== "Unclassified"),
      }));
  return (
    <WorkbenchBentoCard
      title="Fundamental credit"
      subtitle="Sector means (n ≥ 3) · 1 Strong → 5 Weak"
      kind="chart"
      expandRevealsDetail
      expanded={expanded}
      onToggleExpand={onToggleExpand}
    >
      <div className="grid gap-3">
        {displayed
          .sort((a, b) => a.sector.localeCompare(b.sector))
          .map(({ sector, members, ...detail }) => (
            <div key={sector} className="min-w-0">
              <div className="mb-1 flex items-baseline justify-between gap-2">
                <h3 className="text-small font-semibold">{serviceText(sector)}</h3>
                <span className={CAP_NUM}>n = {detail.total}</span>
              </div>
              <FactorList {...detail} sector={sector} expanded={expanded} onTrace={onTrace} />
              {expanded && <PerIssuerScores sector={sector} rows={members} />}
            </div>
          ))}
      </div>
    </WorkbenchBentoCard>
  );
}

function PerIssuerScores({ sector, rows }: { sector: string; rows: readonly QueryRow[] }) {
  const scored = rows.filter((r) => factors.some((l) => isScore(r.factors?.[l])));
  if (!scored.length) return null;
  const active = factors.filter((l) => scored.some((r) => isScore(r.factors?.[l])));
  const note = scored.length > 20 ? ` · Showing 20 of ${String(scored.length)}` : "";
  return (
    <div className="mt-4 border-t border-border-hairline pt-3">
      <h4 className="mb-2 text-caption font-semibold text-text-small-strong">
        Per-issuer scores{note}
      </h4>
      <WorkbenchTable
        label={`${serviceText(sector)} per-issuer factor scores`}
        headers={["Issuer", ...active]}
        rows={scored
          .slice(0, 20)
          .map((r) => [
            serviceText(r.name?.trim() || "–"),
            ...active.map((l) => fmtScore(r.factors?.[l])),
          ])}
      />
    </div>
  );
}
const GRID_CLS = [
  "grid grid-cols-[minmax(8rem,1.2fr)_minmax(4.5rem,1fr)_5.25rem] items-center gap-2",
  "grid grid-cols-[minmax(8rem,1.2fr)_minmax(4.5rem,1fr)_5.25rem_3.5rem] items-center gap-2",
  "grid grid-cols-[minmax(9rem,1.3fr)_minmax(6rem,1.4fr)_4rem_5.25rem] items-center gap-2",
  "grid grid-cols-[minmax(9rem,1.3fr)_minmax(6rem,1.4fr)_4rem_5.25rem_3.5rem] items-center gap-2",
] as const;

function FactorList({
  means,
  total,
  sector,
  expanded,
  onTrace,
}: {
  means: (ReturnType<typeof sectorMeans>[number] & { traceId?: string })[];
  total: number;
  sector: string;
  expanded: boolean;
  onTrace?: TraceAction;
}) {
  const core = means.filter((m) => CORE_FACTORS.has(m.label));
  const filled = means.filter((m) => m.mean !== null);
  const useCore = !filled.length || core.some((m) => m.mean !== null);
  const visible = expanded ? means : (useCore ? core : filled).slice(0, 6);
  const hasPartial = visible.some((m) => m.count < total);
  if (!filled.length) {
    const reason = total < 3 ? `n = ${String(total)} < 3` : "fewer than 3 numeric factor scores";
    const supplied = expanded ? "counts and ranges" : "counts only";
    const withheldReason = `Sector mean withheld (${reason}) · Supplied ${supplied}`;
    const rowCols = hasPartial
      ? "grid-cols-[minmax(8rem,1fr)_auto_3.5rem]"
      : "grid-cols-[minmax(8rem,1fr)_auto]";
    return (
      <div className="grid gap-1.5 pt-1">
        <p className="text-caption text-text-small-strong">{withheldReason}</p>
        <ul className="grid grid-cols-1 gap-x-4 divide-y divide-border-hairline text-small sm:grid-cols-2">
          {visible.map(({ label, count, min, max }) => (
            <li key={label} className={`grid items-center gap-2 py-1 ${rowCols}`}>
              <span className="font-medium">{label}</span>
              <span className="tabular-nums">
                {expanded && min !== null && max !== null ? `Range ${fmtRange(min, max)}` : "–"}
              </span>
              {hasPartial && partialCell(count, total)}
            </li>
          ))}
        </ul>
      </div>
    );
  }
  const cols = GRID_CLS[(expanded ? 2 : 0) + (hasPartial ? 1 : 0)] as string;
  return (
    <div className="grid gap-1 pt-1">
      <div className={`${cols} pb-1 text-caption text-text-small-strong`}>
        <span>Factor</span>
        <span className="flex justify-between px-1.5">
          <span>1 Strong</span>
          <span>5 Weak</span>
        </span>
        {expanded && <span className="text-right">Range</span>}
        <span className="text-right">Mean</span>
        {hasPartial && <span className="text-right">Count</span>}
      </div>
      <ul className="divide-y divide-border-hairline text-small">
        {visible.map(({ label, count, mean, min, max, traceId }) => {
          const band = mean === null ? null : scoreBand(mean);
          const numCls = band ? band[2] : "text-text-small-strong";
          const numText = mean === null ? "–" : mean.toFixed(2);
          const traceLabel = `${serviceText(sector)} ${label}`;
          return (
            <li key={label} className={`${cols} py-1`}>
              <span className="truncate font-medium">{label}</span>
              <span aria-hidden="true" className="relative flex h-4 items-center px-1.5">
                <span className="relative h-1 w-full rounded-full bg-border-hairline">
                  {expanded && min !== null && max !== null && (
                    <span
                      data-score-range=""
                      className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-border-container"
                      style={{
                        left: `${String(scalePct(min))}%`,
                        width: `${String(Math.max(scalePct(max) - scalePct(min), 0))}%`,
                      }}
                    />
                  )}
                  {band && mean !== null && (
                    <span
                      data-score-dot={band[0]}
                      className={`absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface-card ${band[1]}`}
                      style={{ left: `${String(scalePct(mean))}%` }}
                    />
                  )}
                </span>
              </span>
              {expanded && (
                <span className={`text-right ${CAP_NUM}`}>
                  {min === null || max === null ? "–" : fmtRange(min, max)}
                </span>
              )}
              <span className="inline-flex items-center justify-end gap-1 font-medium whitespace-nowrap tabular-nums">
                <span className={numCls}>{numText}</span>
                {band ? (
                  <MonitorTrace id={traceId} label={traceLabel} onTrace={onTrace} />
                ) : (
                  <span aria-hidden="true" className="inline-block w-8" />
                )}
              </span>
              {hasPartial && partialCell(count, total)}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
