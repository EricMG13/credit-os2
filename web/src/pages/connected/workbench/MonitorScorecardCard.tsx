import { serviceText } from "../api";
import { monitorSector } from "./workbenchApi";
import { WorkbenchBentoCard } from "./WorkbenchBentoCard";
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

export function sectorMeans(rows: readonly QueryRow[], classified: boolean) {
  return factors.map((label) => {
    let count = 0;
    let sum = 0;
    for (const row of rows) {
      const score = row.factors?.[label];
      if (typeof score !== "number" || !Number.isInteger(score) || score < 1 || score > 5) continue;
      count++;
      sum += score;
    }
    const mean =
      classified && count >= 3 ? Math.floor((200 * sum + count) / (2 * count)) / 100 : null;
    return { label, count, mean };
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
  for (const row of groups ? [] : rows) {
    const sector = monitorSector(row, rvLoaded);
    const members = sectors.get(sector);
    if (members) members.push(row);
    else sectors.set(sector, [row]);
  }
  const displayed = groups
    ? groups
        .filter(({ factors }) => factors.length > 0)
        .map(({ sector, total, factors: values }) => ({
          sector,
          total,
          means: factors.map((label) => {
            const found = values.find((cell) => cell.label === label);
            return {
              label,
              count: found?.count ?? 0,
              traceId: found?.traceId,
              mean: found?.value == null ? null : Number(found.value),
            };
          }),
        }))
    : [...sectors].map(([sector, members]) => ({
        sector,
        total: members.length,
        means: sectorMeans(members, sector !== "Unclassified"),
      }));
  return (
    <WorkbenchBentoCard
      title="Fundamental credit"
      subtitle="Computed sector means (n ≥ 3) · 1.00 strongest, 5.00 weakest"
      kind="chart"
      expanded={expanded}
      onToggleExpand={onToggleExpand}
    >
      <div className="grid gap-3">
        {displayed
          .sort((a, b) => a.sector.localeCompare(b.sector))
          .map(({ sector, means, total }) => (
            <div key={sector}>
              <h3 className="text-small font-semibold">{serviceText(sector)}</h3>
              <FactorList means={means} total={total} sector={sector} onTrace={onTrace} />
            </div>
          ))}
      </div>
    </WorkbenchBentoCard>
  );
}

function FactorList({
  means,
  total,
  sector,
  onTrace,
}: {
  means: (ReturnType<typeof sectorMeans>[number] & { traceId?: string })[];
  total: number;
  sector: string;
  onTrace?: TraceAction;
}) {
  if (means.every((m) => m.mean === null)) {
    const withheldReason =
      total < 3
        ? `Sector mean withheld (n = ${String(total)} < 3) · Supplied counts only`
        : "Sector mean withheld (fewer than 3 numeric factor scores) · Supplied counts only";
    return (
      <div className="grid gap-1.5 pt-1">
        <p className="text-caption text-text-small-strong">{withheldReason}</p>
        <ul className="grid grid-cols-1 gap-x-4 divide-y divide-border-hairline text-small sm:grid-cols-2">
          {means.map(({ label, count }) => (
            <li
              key={label}
              className="grid grid-cols-[minmax(8rem,1fr)_auto_auto] items-center gap-2 py-1"
            >
              <span className="font-medium">{label}</span>
              <span>–</span>
              <span
                className="min-w-10 text-right text-text-secondary"
                aria-label={`${String(count)} of ${String(total)} issuers supplied`}
              >
                {count} / {total}
              </span>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <ul className="divide-y divide-border-hairline text-small">
      {means.map(({ label, count, mean, traceId }) => (
        <li
          key={label}
          className="grid grid-cols-[minmax(9rem,1.4fr)_minmax(3rem,1fr)_6.5rem_auto] items-center gap-2 py-1"
        >
          <span className="font-medium">{label}</span>
          <span aria-hidden="true" className="h-1.5 rounded-full bg-surface-subtle">
            {mean !== null && (
              <span
                className="block h-full rounded-full bg-text-link"
                style={{ width: `${String((mean - 1) * 25)}%`, minWidth: 3 }}
              />
            )}
          </span>
          <span className="text-right">
            {mean === null ? (
              "–"
            ) : (
              <>
                {mean.toFixed(2)} <span className="text-text-secondary">computed</span>
                <MonitorTrace id={traceId} label={`${sector} ${label}`} onTrace={onTrace} />
              </>
            )}
          </span>
          <span
            className="min-w-12 text-right text-text-secondary"
            aria-label={`${String(count)} of ${String(total)} issuers supplied`}
          >
            {count} / {total}
          </span>
        </li>
      ))}
    </ul>
  );
}
