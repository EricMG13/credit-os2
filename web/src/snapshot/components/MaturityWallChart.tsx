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

const currencyOf = (tier: string): string => /\(([A-Z]{3})\)\s*$/.exec(tier)?.[1] ?? "";

export function MaturityWallChart({ capital }: { capital: SnapshotPayload["capitalStructure"] }) {
  const { maturityWall: wall } = capital;
  const years = [...new Set(wall.map((w) => w.year))].sort();
  const tiers = [...new Set(wall.map((w) => w.seniority))];
  const multiCurrency = new Set(tiers.map(currencyOf).filter(Boolean)).size > 1;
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
                    stackId={currencyOf(tier) || "m"}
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
