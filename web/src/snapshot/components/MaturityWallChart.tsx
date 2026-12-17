// Debt falling due by year, stacked by seniority.
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { SnapshotPayload } from "../types";
import {
  AXIS,
  categoryColor,
  CHART_HEIGHT,
  ChartPanel,
  ScrollRegion,
  DataTable,
  Empty,
  fmtNum,
  GRID,
  parseNum,
} from "./ChartPrimitives";

function currencyOf(tier: string): string {
  const trimmed = tier.trimEnd();
  if (!trimmed.endsWith(")")) return "";
  let depth = 0;
  for (let i = trimmed.length - 1; i >= 0; i -= 1) {
    const ch = trimmed[i];
    if (ch === ")") depth += 1;
    else if (ch === "(") {
      depth -= 1;
      if (depth === 0) {
        if (i === 0 || !/\s/.test(trimmed[i - 1] ?? "") || trimmed.slice(0, i).trim() === "") {
          return "";
        }
        return trimmed.slice(i + 1, -1).trim();
      }
    }
  }
  return "";
}

export function MaturityWallChart({ capital }: { capital: SnapshotPayload["capitalStructure"] }) {
  const { maturityWall: wall } = capital;
  const years = [...new Set(wall.map((w) => w.year))].sort();
  const tiers = [...new Set(wall.map((w) => w.seniority))];
  const currencies = tiers.map(currencyOf);
  const explicitCurrencies = wall.map((w) => w.currency?.trim() ?? "");
  const distinctExplicit = explicitCurrencies.every((c) => c !== "")
    ? new Set(explicitCurrencies).size
    : 0;
  const multiCurrency =
    wall.length > 0 &&
    (capital.maturityWallMixed !== undefined
      ? capital.maturityWallMixed || distinctExplicit > 1
      : distinctExplicit > 0
        ? distinctExplicit > 1
        : currencies.every((c) => c !== "") && new Set(currencies).size > 1);
  const stackIdFor = (tier: string): string => {
    if (!multiCurrency) return "m";
    const explicit = wall
      .find((w) => w.seniority === tier && Boolean(w.currency?.trim()))
      ?.currency?.trim();
    return explicit ?? currencyOf(tier);
  };
  const amountAt = (year: string, tier: string): number | null => {
    const amounts = wall
      .filter((w) => w.year === year && w.seniority === tier)
      .map((w) => parseNum(w.amount))
      .filter((value): value is number => value !== null);
    return amounts.length === 0 ? null : amounts.reduce((sum, value) => sum + value, 0);
  };
  const data: Record<string, string | number>[] = years.map((year) => ({
    year,
    ...Object.fromEntries(
      tiers.flatMap((tier) => {
        const amount = amountAt(year, tier);
        return amount === null ? [] : [[tier, amount]];
      }),
    ),
  }));
  const empty = <Empty>No maturities recorded</Empty>;
  const unit = capital.unit === null ? "" : ` (${capital.unit})`;
  return (
    <ChartPanel
      title={`Maturity wall${unit}`}
      traceId={capital.traceId}
      figure={
        wall.length === 0 ? (
          empty
        ) : (
          <ScrollRegion label="Maturity wall chart" className={CHART_HEIGHT}>
            <ResponsiveContainer width="100%" height="100%" minWidth={320} minHeight={220}>
              <BarChart data={data}>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis dataKey="year" tick={AXIS} />
                <YAxis tick={AXIS} width={44} />
                <Tooltip />
                <Legend />
                {tiers.map((tier, i) => (
                  <Bar
                    key={tier}
                    dataKey={tier}
                    stackId={stackIdFor(tier)}
                    fill={categoryColor(i, 6)}
                    isAnimationActive={false}
                  />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </ScrollRegion>
        )
      }
      table={
        wall.length === 0 ? (
          empty
        ) : (
          <DataTable
            caption="Maturity wall by year and seniority"
            head={["Year", ...tiers]}
            rows={years.map((year) => [year, ...tiers.map((t) => fmtNum(amountAt(year, t)))])}
          />
        )
      }
      footer={
        multiCurrency ? (
          <p className="pt-2 text-xs text-text-secondary">
            Shown in native currency (unconverted).
          </p>
        ) : null
      }
    />
  );
}
