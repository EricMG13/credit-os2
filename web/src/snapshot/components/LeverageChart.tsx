// Net leverage across the model's periods: history and LTM, then Base against Downside.
import { useMemo } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { LeverageChartPoint } from "../engines/modelEngine";
import type { SnapshotPayload } from "../types";
import {
  AXIS,
  CHART_HEIGHT,
  ChartPanel,
  DataTable,
  Empty,
  fmtNum,
  GRID,
  parseNum,
} from "./ChartPrimitives";

type Point = Pick<
  LeverageChartPoint,
  "periodId" | "compactLabel" | "baseNetLeverage" | "downsideNetLeverage"
> & { traceId?: string | null };

const BASIS = {
  structuring_ebitda: "(on Structuring EBITDA)",
  reported_ebitda: "(on Reported EBITDA)",
  adj_ebitda: "",
} as const;

// The published model's own cells, until the live model engine hands over its series.
function fromModel({ model }: SnapshotPayload): Point[] {
  const label = BASIS_ROW[model.forecastEngine.ebitda_basis];
  const row = model.sections
    .find((section) => section.title === "Credit metrics")
    ?.rows.find((r) => r.label === label);
  if (row === undefined) return [];
  const value = (id: string | undefined) =>
    id === undefined ? null : parseNum(row.cells[id]?.value ?? null);
  const ids = (...groups: string[]) => model.periods.filter((p) => groups.includes(p.group));
  const downside = ids("downside");
  // History and the LTM / PF anchor pair with themselves, so Downside branches from them.
  return [
    ...ids("historic", "ltm", "pf").map((p) => ({ p, d: p.id })),
    ...ids("base").map((p, i) => ({ p, d: downside[i]?.id })),
  ].map(({ p, d }) => ({
    periodId: p.id,
    compactLabel: p.compactLabel,
    baseNetLeverage: value(p.id),
    downsideNetLeverage: d === undefined ? null : value(d),
    traceId: row.cells[p.id]?.traceId ?? null,
  }));
}

const BASIS_ROW = {
  structuring_ebitda: "Net leverage on Structuring EBITDA",
  reported_ebitda: "Net leverage",
  adj_ebitda: "Net leverage",
} as const;

export function LeverageChart({
  payload,
  liveSeries,
}: {
  payload: SnapshotPayload;
  liveSeries?: readonly LeverageChartPoint[];
}) {
  const { forecastEngine, periods } = payload.model;
  const basis = forecastEngine.ebitda_basis;
  const hasBase = periods.some((period) => period.group === "base");
  const hasDownside = periods.some((period) => period.group === "downside");
  const baseLabel = hasBase ? "Base" : "Net leverage";
  const points: readonly Point[] = useMemo(
    () => liveSeries ?? fromModel(payload),
    [liveSeries, payload],
  );
  const shown = points.some(
    (p) => p.baseNetLeverage !== null || (hasDownside && p.downsideNetLeverage !== null),
  );
  const traceId =
    [...points].reverse().find((p) => p.baseNetLeverage !== null && p.traceId)?.traceId ??
    payload.kpis.ltmNetLeverage.traceId;
  const title = `Net leverage ${BASIS[basis]}`.trim();
  return (
    <ChartPanel
      title={title}
      traceId={traceId}
      subtitle={
        liveSeries !== undefined ? (
          <span className="rounded-ds-xs bg-pastel-amber-fill px-1.5 py-0.5 text-xs font-medium text-pastel-amber-ink">
            What-if
          </span>
        ) : undefined
      }
      figure={
        shown ? (
          <>
            {(hasBase || hasDownside) && (
              <ul className="mb-1 flex flex-wrap gap-x-4 gap-y-1 text-xs font-medium text-text-primary">
                <li className="inline-flex items-center gap-2">
                  <span
                    aria-hidden="true"
                    className="relative inline-flex h-3 w-6 items-center justify-center text-chart-1"
                  >
                    <span className="absolute w-full border-t-2 border-current" />
                    <span className="relative size-1.5 rounded-full bg-current" />
                  </span>
                  {baseLabel}
                </li>
                {hasDownside && (
                  <li className="inline-flex items-center gap-2">
                    <span
                      aria-hidden="true"
                      className="relative inline-flex h-3 w-6 items-center justify-center text-chart-4"
                    >
                      <span className="absolute w-full border-t-2 border-dashed border-current" />
                      <span className="relative size-2.5 rounded-full border-2 border-current bg-surface-card" />
                    </span>
                    Downside
                  </li>
                )}
              </ul>
            )}
            <div className={CHART_HEIGHT}>
              <ResponsiveContainer width="100%" height="100%" minWidth={320} minHeight={220}>
                <LineChart data={points} margin={{ top: 8, right: 12, bottom: 8, left: 4 }}>
                  <CartesianGrid stroke={GRID} vertical={false} />
                  <XAxis dataKey="compactLabel" tick={AXIS} padding={{ left: 20, right: 20 }} />
                  <YAxis tick={AXIS} unit="x" width={44} />
                  <Tooltip />
                  <Line
                    dataKey="baseNetLeverage"
                    name={baseLabel}
                    stroke="var(--color-chart-1)"
                    strokeWidth={2}
                    dot={{ r: 2.5, fill: "var(--color-chart-1)" }}
                    isAnimationActive={false}
                    connectNulls={false}
                  />
                  {hasDownside && (
                    <Line
                      dataKey="downsideNetLeverage"
                      name="Downside"
                      stroke="var(--color-chart-4)"
                      strokeWidth={2}
                      strokeDasharray="5 4"
                      dot={{ r: 5, fill: "none", strokeDasharray: "none" }}
                      isAnimationActive={false}
                      connectNulls={false}
                    />
                  )}
                </LineChart>
              </ResponsiveContainer>
            </div>
          </>
        ) : (
          <Empty>Net leverage series unavailable</Empty>
        )
      }
      table={
        shown ? (
          <DataTable
            caption={`${title} by period`}
            head={hasDownside ? ["Period", baseLabel, "Downside"] : ["Period", baseLabel]}
            rows={points.map((p) => {
              const row = [p.compactLabel, fmtNum(p.baseNetLeverage, 2)];
              if (hasDownside) row.push(fmtNum(p.downsideNetLeverage, 2));
              return row;
            })}
          />
        ) : (
          <Empty>Net leverage series unavailable</Empty>
        )
      }
    />
  );
}
