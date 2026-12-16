import { createElement as svg, useId, useState } from "react";
import { Mark } from "@/components/chart/marks";
import { SERIES } from "@/components/chart/series";
import { displayNumber } from "@/utils/displayNumber";
import { useWidth } from "../coverage/useWidth";
import { plainDecimal } from "../report/forecastDrivers";
import { scrollRegion } from "../report/overview/useFrameWidth";
import {
  compactPeriodLabel,
  forecastBoundary,
  forecastPoint,
  formatPercentChange,
  formatTrendValue,
  trendPaths,
} from "./trendsHelpers";
import type { SeriesCohortBucket } from "./workbenchTypes";

type Line = { key: string; name: string; values: (string | null)[]; bars?: boolean };
type PlotLine = Line & Partial<Record<"exactValues" | "units", Line["values"]>>;
const pathV = (x: number, a: number, b: number) => `M ${String(x)} ${String(a)} V ${String(b)}`;
const label = (
  key: string,
  x: number,
  y: number,
  text: string,
  textAnchor: "start" | "middle" | "end" = "middle",
) => svg("text", { key, x, y, textAnchor, className: "cs-cov-axis" }, text);
const ring = "outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2";
const ctrl = "var(--color-border-control)";
const finite = (v: string | null) => v !== null && v.trim() !== "" && Number.isFinite(Number(v));

function formatAxisTick(value: number, precision?: number, unit?: string, transform = "raw") {
  if (transform === "pct_change") return formatPercentChange(plainDecimal(String(value)));
  if (precision !== undefined) return displayNumber(value.toFixed(precision));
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
  transform = "raw",
  baseline?: number,
) {
  const [lo, hi] = [Math.min(...values), Math.max(...values)] as const;
  const y = (v: number) => (lo === hi ? 105 : 184 - (164 * (v - lo)) / (hi - lo));
  const limits = values.length ? [...new Set([lo, hi])] : [];
  if (baseline !== undefined && y(baseline) >= 34 && y(baseline) <= 170 && lo !== hi)
    limits.push(baseline);
  return {
    y,
    ticks: limits.map((v) =>
      label(String(v), x, y(v), formatAxisTick(v, precision, unit, transform), textAnchor),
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
type SwatchOptions = Partial<Record<"bars" | "showForecast" | "compact", boolean>>;
export function SeriesSwatch(p: { index: number; series: string } & SwatchOptions) {
  const { marker, ink } = style(p.index);
  const w = p.compact ? 18 : 36;
  const d = `M1 6H${String(w - 1)}`;
  const dash = p.showForecast ? "none" : ink.strokeDasharray;
  const body = p.bars
    ? svg("rect", { x: w / 2 - 5, y: 2, width: 10, height: 8, rx: 1, fill: ink.stroke })
    : [
        svg("path", { ...ink, key: "l", d, strokeWidth: 2, strokeDasharray: dash }),
        svg(Mark, { key: "m", marker, x: w / 2, y: 6, color: ink.stroke, series: p.series }),
      ];
  return svg("svg", { width: w, height: 12, "aria-hidden": true, className: "shrink-0" }, body);
}
type Props = {
  caption: string;
  periods: string[];
  lines: PlotLine[];
  bands: Map<string, SeriesCohortBucket>;
  showForecast: boolean;
  transform?: string;
  precision?: 1 | 2;
  leftUnit?: string;
  rightUnit?: string;
  bandUnit?: string | null;
};
export function TrendPlot({
  caption,
  periods,
  lines: input,
  bands,
  showForecast,
  transform = "raw",
  precision,
  leftUnit,
  rightUnit,
  bandUnit,
}: Props) {
  const [frameRef, containerWidth] = useWidth<HTMLDivElement>(624);
  const [scrollLeft, setScrollLeft] = useState(0);
  const [active, setActiveIdx] = useState(-1);
  const tipId = useId();
  const lines = input.map((l) => ({ ...l, values: l.values.map((v) => (finite(v) ? v : null)) }));
  const combo = lines.some((l) => l.bars);
  const [padL, padR] = [64, combo ? 64 : 36];
  const width = Math.max(460, containerWidth, padL + padR + (periods.length - 1) * 68);
  const index = transform === "indexed_100" || transform === "indexed";
  const baseVal = transform === "pct_change" ? 0 : index ? 100 : undefined;
  const dual = combo && baseVal === undefined;
  const values = (right: boolean) => {
    const group = lines.filter((l) => (dual && !l.bars) === right);
    return group.flatMap((l) => l.values.filter((v) => v !== null).map(Number));
  };
  const ranges = [...bands.values()].flatMap(({ q1, q3 }) => [q1, q3].filter(finite).map(Number));
  const observed = values(false).concat(ranges);
  const leftDom = observed.concat(baseVal !== undefined ? [baseVal] : combo ? [0] : []);
  const axisUnit = leftUnit ?? bandUnit ?? undefined;
  const left = axis(leftDom, padL - 8, precision, axisUnit, "end", transform, baseVal);
  const right = axis(values(true), width - padR + 8, precision, rightUnit, "start");
  const baseY = left.y(baseVal ?? 0);
  const span = width - padL - padR;
  const x = (i: number) =>
    padL + (periods.length <= 1 ? span / 2 : (span * i) / (periods.length - 1));
  const plot = ({ key, name, values, bars }: Line, i: number) => {
    const { marker, ink } = style(i);
    const { y } = dual && !bars ? right : left;
    const barsPath = (forecast: boolean) =>
      values
        .flatMap((v, j) => {
          const period = periods[j];
          const projected = showForecast && period !== undefined && forecastPoint(period);
          return v != null && projected === forecast ? pathV(x(j), baseY, y(Number(v))) : [];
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
    if (!b || ![b.q1, b.q3, b.median].every(finite)) return null;
    const cx = x(i);
    const y = (v: string) => left.y(Number(v));
    const title = svg("title", null, "Median/IQR · n = " + String(b.count));
    const range = { d: pathV(cx, y(b.q1), y(b.q3)), strokeWidth: 14 };
    const rect = svg("path", { ...range, stroke: "var(--color-border-control)" });
    const dot = svg("circle", { cx, cy: y(b.median), r: 3, fill: "var(--color-chart-1)" });
    return svg("g", { key: period, "data-testid": "cohort-iqr-band" }, title, rect, dot);
  };
  const dates = periods.map((p, i) => label(p, x(i), 207, compactPeriodLabel(p, periods)));
  const legend = lines.map(({ key, name, bars }, i) => {
    const icon = svg(SeriesSwatch, { index: i, series: key, bars, showForecast });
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
  const activePeriod = periods[active];
  const px = x(active) - (width > containerWidth ? scrollLeft : 0);
  const pref = px + 272 <= containerWidth ? px + 12 : px - 264;
  const tipLeft = Math.max(8, Math.min(pref, containerWidth - 260));
  const onHitKey = (e: React.KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setActiveIdx(-1);
    } else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      const { nextElementSibling, previousElementSibling } = e.currentTarget;
      const next = e.key === "ArrowRight" ? nextElementSibling : previousElementSibling;
      if (next instanceof HTMLButtonElement) next.focus();
    }
  };
  const hitCls = "pointer-events-auto absolute inset-y-0 cursor-crosshair bg-transparent " + ring;
  const hitCols = periods.map((period, i) => {
    const left = i === 0 ? padL - 14 : (x(i - 1) + x(i)) / 2;
    const right = i === periods.length - 1 ? width - padR + 14 : (x(i) + x(i + 1)) / 2;
    const act = setActiveIdx.bind(null, i);
    const events = { onMouseEnter: act, onFocus: act, onClick: act, onKeyDown: onHitKey };
    return svg("button", {
      key: period,
      type: "button",
      "data-testid": `hit-column-${String(i)}`,
      "aria-label": `Inspect ${compactPeriodLabel(period, periods)}`,
      "aria-describedby": active === i ? tipId : undefined,
      style: { left, width: right - left },
      className: hitCls,
      ...events,
    });
  });
  const guide = (id: string, x1: number, x2: number, y1: number, y2: number, dash?: string) =>
    svg("line", { "data-testid": id, x1, x2, y1, y2, stroke: ctrl, strokeDasharray: dash });
  const hasBase = baseVal !== undefined && observed.length > 0;
  const baseRule = hasBase && guide("baseline-rule", padL, width - padR, baseY, baseY, "4 3");
  const hairline = activePeriod && guide("hover-hairline", x(active), x(active), 20, 184);
  const activeBand = bands.get(activePeriod ?? "");
  const fmtBand = (v: string) => formatTrendValue(v, bandUnit ?? leftUnit, transform, "inline");
  const bandText =
    activeBand &&
    `Median ${fmtBand(activeBand.median)} · Q1–Q3 ${fmtBand(activeBand.q1)} to ${fmtBand(activeBand.q3)} · n = ${String(activeBand.count)}`;
  const bandClass = "mt-2 border-t border-border-hairline pt-1.5 text-text-small-strong";
  const activeLabel = activePeriod && compactPeriodLabel(activePeriod, periods);
  const tooltip = activePeriod && (
    <div
      id={tipId}
      role="tooltip"
      data-testid="trend-tooltip"
      style={{ left: tipLeft }}
      className="pointer-events-none absolute top-2 z-20 w-[252px] max-w-[calc(100%-16px)] rounded-ds-md border border-border-subtle bg-surface-raised p-3 text-caption text-text-primary shadow-2 tabular-nums"
    >
      <p className="mb-1.5 font-semibold text-text-primary">{activeLabel}</p>
      <ul className="grid gap-1">
        {lines.map(({ key, name, values, exactValues, units, bars }, i) => {
          const v = exactValues?.[active] ?? values[active];
          const unit = units ? units[active] : dual && !bars ? rightUnit : leftUnit;
          const val = v != null && finite(v) ? formatTrendValue(v, unit, transform, "inline") : "–";
          const sw = { index: i, series: key, bars, showForecast, compact: true };
          const title = svg("span", { className: "truncate text-text-small-strong" }, name);
          const props = { className: "flex min-w-0 items-center gap-1.5" };
          const series = svg("span", props, svg(SeriesSwatch, sw), title);
          const figure = svg("span", { className: "shrink-0 font-medium" }, val);
          const className = "flex items-center justify-between gap-2";
          return svg("li", { key, className }, series, figure);
        })}
      </ul>
      {bandText && <p className={bandClass}>{bandText}</p>}
    </div>
  );
  const chartSvg = () => {
    return (
      <svg {...chart} role="img">
        {left.ticks}
        {right.ticks}
        {dates}
        {baseRule}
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
        {hairline}
      </svg>
    );
  };
  const title = svg("figcaption", { className: "text-small font-medium" }, caption);
  const onBlur = (e: React.FocusEvent<HTMLDivElement>) => {
    const next = e.relatedTarget;
    if (!(next instanceof Node && e.currentTarget.contains(next))) setActiveIdx(-1);
  };
  return (
    <figure className="grid min-w-0 gap-2 text-caption">
      {title}
      <div className="relative min-w-0" onMouseLeave={setActiveIdx.bind(null, -1)}>
        <div
          ref={frameRef}
          {...scrollRegion(width > containerWidth, `${caption} plot`)}
          className={`min-w-0 overflow-x-auto ${ring}`}
          onScroll={(e) => {
            setScrollLeft(e.currentTarget.scrollLeft);
          }}
        >
          <div className="relative" style={{ width }}>
            {chartSvg()}
            <div
              className="pointer-events-none absolute inset-x-0 top-4 h-[168px]"
              role="group"
              aria-label={`${caption} period inspection`}
              onBlur={onBlur}
            >
              {hitCols}
            </div>
          </div>
        </div>
        {tooltip}
      </div>
      <ul {...list}>
        {legend}
        {bands.size > 0 && (
          <li className="flex items-center gap-1.5">
            <svg width={16} height={12} aria-hidden="true" className="shrink-0">
              <path d="M8 1V11" stroke="var(--color-border-control)" strokeWidth={8} />
              <circle cx={8} cy={6} r={2.5} fill="var(--color-chart-1)" />
            </svg>
            Cohort median & IQR
          </li>
        )}
        {hasForecast && <li>Dashed = Forecast</li>}
      </ul>
    </figure>
  );
}
