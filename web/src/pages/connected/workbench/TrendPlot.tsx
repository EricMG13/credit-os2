import { createElement as svg } from "react";
import { Mark } from "@/components/chart/marks";
import { SERIES } from "@/components/chart/series";
import { displayNumber } from "@/utils/displayNumber";
import { plainDecimal } from "../report/forecastDrivers";
import { forecastBoundary, forecastPoint, periodLabel, trendPaths } from "./trendsHelpers";
import type { SeriesCohortBucket } from "./workbenchTypes";

type Line = { key: string; name: string; values: (string | null)[]; bars?: boolean };
const width = 624;
const pathV = (x: number, a: number, b: number) => `M ${String(x)} ${String(a)} V ${String(b)}`;
const label = (
  key: string,
  x: number,
  y: number,
  text: string,
  textAnchor: "start" | "middle" | "end" = "middle",
) => svg("text", { key, x, y, textAnchor, className: "cs-cov-axis" }, text);

function formatAxisTick(value: number, precision?: number, unit?: string) {
  if (precision !== undefined) return value.toFixed(precision);
  const raw = plainDecimal(String(value));
  return unit
    ? displayNumber(raw, unit, "inline")
    : displayNumber(value.toFixed(2), undefined, "inline");
}

function axis(
  values: number[],
  x: number,
  precision?: number,
  unit?: string,
  textAnchor: "start" | "middle" | "end" = "middle",
) {
  const [lo, hi] = [Math.min(...values), Math.max(...values)] as const;
  const y = (v: number) => (lo === hi ? 105 : 184 - (164 * (v - lo)) / (hi - lo));
  const limits = values.length ? [...new Set([lo, hi])] : [];
  return {
    y,
    ticks: limits.map((v) =>
      label(String(v), x, y(v), formatAxisTick(v, precision, unit), textAnchor),
    ),
  };
}
function style(i: number) {
  const slot = SERIES[Math.min(i, 6)];
  const stroke = slot?.color ?? "var(--color-chart-other)";
  const strokeDasharray = ["3 2 1 2", "9 4", "2 5", "6 2 2 2"][i - 6] ?? slot?.dash;
  const marker = (["ring", "square", "diamond", "cross"] as const)[i - 6] ?? slot?.marker ?? "none";
  return { marker, ink: { stroke, fill: "none", strokeDasharray } };
}
type Props = {
  caption: string;
  periods: string[];
  lines: Line[];
  bands: Map<string, SeriesCohortBucket>;
  showForecast: boolean;
  precision?: 1 | 2;
  leftUnit?: string;
  rightUnit?: string;
};
export function TrendPlot({
  caption,
  periods,
  lines,
  bands,
  showForecast,
  precision,
  leftUnit,
  rightUnit,
}: Props) {
  const combo = lines.some((l) => l.bars);
  const values = (right: boolean) => {
    const group = lines.filter((l) => (combo && !l.bars) === right);
    return group.flatMap((l) => l.values.filter((v) => v !== null).map(Number));
  };
  const ranges = [...bands.values()].flatMap(({ q1, q3 }) => [Number(q1), Number(q3)]);
  const left = axis(values(false).concat(combo ? [0] : [], ranges), 50, precision, leftUnit, "end");
  const right = axis(values(true), width - 50, precision, rightUnit, "start");
  const x = (i: number) =>
    periods.length <= 1 ? width / 2 : 56 + ((width - 112) * i) / (periods.length - 1);
  const plot = ({ key, name, values, bars }: Line, i: number) => {
    const { marker, ink } = style(i);
    const { y } = combo && !bars ? right : left;
    const barsPath = (forecast: boolean) =>
      values
        .flatMap((v, j) => {
          const period = periods[j];
          const projected = showForecast && period !== undefined && forecastPoint(period);
          return v != null && projected === forecast ? pathV(x(j), y(0), y(Number(v))) : [];
        })
        .join(" ");
    const { actual, projected } = bars
      ? { actual: barsPath(false), projected: barsPath(true) }
      : trendPaths(periods, values, x, y, showForecast);
    const point = { marker, color: ink.stroke, series: key };
    const markerAt = (v: string | null, j: number) => {
      const coords = { x: x(j), y: y(Number(v)) };
      return v != null && svg(Mark, { ...point, ...coords, key: periods[j] });
    };
    const stroke = (d: string, forecast: boolean) => {
      const testId = forecast ? "forecast-path" : bars ? "combo-bars" : "series-path";
      const strokeDasharray = forecast ? "6 4" : showForecast ? "none" : ink.strokeDasharray;
      const props = {
        ...ink,
        d,
        strokeDasharray,
        strokeWidth: bars ? 10 : 2,
        "data-testid": testId,
      };
      return d && svg("path", props, svg("title", null, name));
    };
    return (
      (actual || projected) &&
      svg(
        "g",
        { key },
        stroke(actual, false),
        stroke(projected, true),
        !bars && values.map(markerAt),
      )
    );
  };
  const band = (period: string, i: number) => {
    const b = bands.get(period);
    if (!b) return null;
    const cx = x(i);
    const y = (v: string) => left.y(Number(v));
    const title = svg("title", null, "Median/IQR · computed · n = " + String(b.count));
    const range = { d: pathV(cx, y(b.q1), y(b.q3)), strokeWidth: 14 };
    const rect = svg("path", { ...range, stroke: "var(--color-border-control)" });
    const dot = svg("circle", { cx, cy: y(b.median), r: 3, fill: "var(--color-chart-1)" });
    return svg("g", { key: period, "data-testid": "cohort-iqr-band" }, title, rect, dot);
  };
  const stride = Math.ceil(periods.length / 7);
  const dates = periods.map((p, i) => i % stride === 0 && label(p, x(i), 207, periodLabel(p)));
  const legend = lines.map(({ key, name }, i) => {
    const { marker, ink } = style(i);
    const mark = svg(Mark, { marker, x: 18, y: 6, color: ink.stroke, series: key });
    const swatch = svg("path", {
      ...ink,
      d: "M1 6H35",
      strokeWidth: 2,
      strokeDasharray: showForecast ? "none" : ink.strokeDasharray,
    });
    const icon = svg("svg", { width: 36, height: 12, "aria-hidden": true }, swatch, mark);
    return svg("li", { key, className: "flex items-center gap-1" }, icon, name);
  });
  const chart = { width, height: 215, role: "img", "aria-label": caption + " chart" };
  const start = showForecast ? forecastBoundary(periods, lines, bands) : -1;
  const divider = start > 0 ? (x(start - 1) + x(start)) / 2 : x(start) - 16;
  const hasForecast =
    showForecast &&
    periods.some(
      (period, i) => forecastPoint(period) && lines.some((line) => line.values[i] != null),
    );
  const list = { className: "flex flex-wrap gap-3", "aria-label": "Legend" };
  const stats =
    bands.size > 0 && svg("p", { className: "cs-cov-computed" }, "Median/IQR · computed");
  const computed =
    precision !== undefined && svg("span", { className: "cs-cov-computed ml-2" }, "computed");
  const title = svg("figcaption", { className: "text-small font-medium" }, caption, computed);
  return (
    <figure className="grid gap-2 text-caption">
      {title}
      <svg {...chart} role="img">
        {left.ticks}
        {right.ticks}
        {dates}
        {periods.map(band)}
        {start >= 0 && (
          <g data-testid="forecast-divider">
            <path
              d={pathV(divider, 20, 184)}
              stroke="var(--color-border-control)"
              strokeDasharray="4 3"
            />
            <text x={divider + 6} y={14} className="cs-cov-axis">
              Forecast
            </text>
          </g>
        )}
        {lines.map(plot)}
      </svg>
      <ul {...list}>
        {legend}
        {hasForecast && <li>Dashed = Forecast</li>}
      </ul>
      {stats}
    </figure>
  );
}
