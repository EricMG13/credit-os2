import { isEligibleRun } from "./workbenchApi";
import { WorkbenchBentoCard } from "./WorkbenchBentoCard";
import type { QueryRow } from "./workbenchTypes";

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

export function sectorMeans(rows: readonly QueryRow[]) {
  const eligible = rows.filter(isEligibleRun);
  return factors.map((label) => {
    let count = 0;
    let sum = 0;
    for (const row of eligible) {
      const score = row.factors?.[label];
      if (typeof score !== "number" || !Number.isInteger(score) || score < 1 || score > 5) continue;
      count++;
      sum += score;
    }
    const mean = count >= 3 ? Math.floor((200 * sum + count) / (2 * count)) / 100 : null;
    return { label, count, mean };
  });
}

export function MonitorScorecardCard({
  means,
  total,
  expanded,
  onToggleExpand,
}: {
  means: ReturnType<typeof sectorMeans>;
  total: number;
  expanded: boolean;
  onToggleExpand: () => void;
}) {
  return (
    <WorkbenchBentoCard
      title="Fundamental credit"
      subtitle="Computed sector means (n ≥ 3) · 1.00 strongest, 5.00 weakest"
      kind="chart"
      expanded={expanded}
      onToggleExpand={onToggleExpand}
    >
      <ul className="divide-y divide-border-hairline text-small">
        {means.map(({ label, count, mean }) => (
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
                  {mean.toFixed(2)} <span className="text-text-small-strong">computed</span>
                </>
              )}
            </span>
            <span
              className="min-w-12 text-right text-text-small-strong"
              aria-label={`${String(count)} of ${String(total)} issuers supplied`}
            >
              {count} / {total}
            </span>
          </li>
        ))}
      </ul>
    </WorkbenchBentoCard>
  );
}
