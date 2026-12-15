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
  CHART_HEIGHT,
  ChartPanel,
  ScrollRegion,
  DataTable,
  Empty,
  fmtNum,
  GRID,
  parseNum,
} from "./ChartPrimitives";

export function MaturityWallChart({ capital }: { capital: SnapshotPayload["capitalStructure"] }) {
  const { maturityWall: wall } = capital;
  const years = [...new Set(wall.map((w) => w.year))].sort();
  const tiers = [...new Set(wall.map((w) => w.seniority))];
  const data: Record<string, string | number>[] = years.map((year) => ({
    year,
    ...Object.fromEntries(
      tiers.map((tier) => [
        tier,
        wall
          .filter((w) => w.year === year && w.seniority === tier)
          .reduce((s, w) => s + (parseNum(w.amount) ?? 0), 0),
      ]),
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
                    stackId="m"
                    fill={`var(--color-category-${String((i % 6) + 1)})`}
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
            rows={data.map((d) => [String(d.year), ...tiers.map((t) => fmtNum(Number(d[t])))])}
          />
        )
      }
    />
  );
}
