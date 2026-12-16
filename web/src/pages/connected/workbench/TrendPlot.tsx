import { createElement as svg, useRef, useState } from "react";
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

type Line = {
  key: string;
  name: string;
  values: (string | null)[];
  units?: (string | null)[];
  bars?: boolean;
};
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

function formatAxisTick(value: number, precision?: number, unit?: string, transform = "raw") {
  if (transform === "pct_change") return formatPercentChange(value.toFixed(1), "inline");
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
  transform = "raw",
  baseline?: number,
) {
  const [lo, hi] = [Math.min(...values), Math.max(...values)] as const;
  const y = (v: number) => (lo === hi ? 105 : 184 - (164 * (v - lo)) / (hi - lo));
  const limits = values.length ? [...new Set([lo, hi])] : [];
  if (baseline !== undefined && values.length && baseline > lo && baseline < hi) {
    if (Math.min(Math.abs(y(baseline) - y(lo)), Math.abs(y(baseline) - y(hi))) >= 14) {
      limits.push(baseline);
    }
  }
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
export function SeriesSwatch(p: {
  index: number;
  series: string;
  bars?: boolean;
  showForecast?: boolean;
  compact?: boolean;
}) {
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
  lines: Line[];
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
  lines,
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
  const [activeIdxRaw, setActiveIdx] = useState<number | null>(null);
  const colRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const combo = lines.some((l) => l.bars);
  const [padL, padR] = [64, combo ? 64 : 36];
  const minW = periods.length > 1 ? padL + padR + (periods.length - 1) * 68 : 460;
  const width = Math.max(460, containerWidth, minW);
  const baseVal = transform === "pct_change" ? 0 : transform === "indexed_100" ? 100 : undefined;
  const values = (right: boolean) => {
    const group = lines.filter((l) => (combo && !l.bars) === right);
    return group.flatMap((l) => l.values.filter((v) => v !== null).map(Number));
  };
  const ranges = [...bands.values()].flatMap(({ q1, q3 }) => [Number(q1), Number(q3)]);
  const leftVals = values(false);
  const rightVals = values(true);
  const hasData = Boolean(leftVals.length || rightVals.length || ranges.length);
  const baseDom = baseVal !== undefined && hasData ? [baseVal] : [];
  const leftDom = leftVals.concat(combo ? [0] : [], baseDom, ranges);
  const left = axis(leftDom, padL - 8, precision, leftUnit, "end", transform, baseVal);
  const right = axis(rightVals, width - padR + 8, precision, rightUnit, "start", transform);
  const x = (i: number) =>
    periods.length <= 1
      ? padL + (width - padL - padR) / 2
      : padL + ((width - padL - padR) * i) / (periods.length - 1);
  const plot = ({ key, name, values, bars }: Line, i: number) => {
    const { marker, ink } = style(i);
    const { y } = combo && !bars ? right : left;
    const barsPath = (forecast: boolean) =>
      values
        .flatMap((v, j) => {
          const period = periods[j];
          const projected = showForecast && period !== undefined && forecastPoint(period);
          const d = pathV(x(j), y(baseVal ?? 0), y(Number(v)));
          return v != null && projected === forecast ? d : [];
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
    const title = svg("title", null, "Median/IQR · n = " + String(b.count));
    const range = { d: pathV(cx, y(b.q1), y(b.q3)), strokeWidth: 14 };
    const rect = svg("path", { ...range, stroke: "var(--color-border-control)" });
    const dot = svg("circle", { cx, cy: y(b.median), r: 3, fill: "var(--color-chart-1)" });
    return svg("g", { key: period, "data-testid": "cohort-iqr-band" }, title, rect, dot);
  };
  const span = Math.max(1, width - padL - padR);
  const stride = Math.max(1, Math.ceil((Math.max(0, periods.length - 1) * 64) / span));
  const dates = periods.map(
    (p, i) => i % stride === 0 && label(p, x(i), 207, compactPeriodLabel(p, periods)),
  );
  const legend = lines.map(({ key, name, bars }, i) =>
    svg(
      "li",
      { key, className: "flex items-center gap-1.5" },
      svg(SeriesSwatch, { index: i, series: key, bars, showForecast }),
      name,
    ),
  );
  const chart = { width, height: 215, role: "img", "aria-label": caption + " chart" };
  const start = showForecast ? forecastBoundary(periods, lines, bands) : -1;
  const divider = start > 0 ? (x(start - 1) + x(start)) / 2 : x(start) - 16;
  const hasForecast =
    showForecast &&
    periods.some(
      (period, i) => forecastPoint(period) && lines.some((line) => line.values[i] != null),
    );
  const activeIdx = activeIdxRaw !== null && activeIdxRaw < periods.length ? activeIdxRaw : null;
  const activePeriod = activeIdx !== null ? periods[activeIdx] : undefined;
  const px = activeIdx !== null ? x(activeIdx) - scrollLeft : 0;
  const pref = px + 264 <= containerWidth - 8 ? px + 12 : px - 264;
  const tipLeft = Math.max(8, Math.min(pref, Math.max(8, containerWidth - 260)));
  const set = (v: number | null) => () => {
    setActiveIdx(v);
  };
  const onHitKey = (i: number) => (e: React.KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setActiveIdx(null);
    } else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      const next = i + (e.key === "ArrowRight" ? 1 : -1);
      if (next >= 0 && next < periods.length) colRefs.current[next]?.focus();
    }
  };
  const onHitBlur = (e: React.FocusEvent<HTMLButtonElement>) => {
    const next = e.relatedTarget;
    if (!(next instanceof Node && e.currentTarget.parentElement?.contains(next))) {
      setActiveIdx(null);
    }
  };
  const hitCls = [
    "pointer-events-auto absolute top-0 h-full cursor-crosshair bg-transparent",
    ring,
  ].join(" ");
  const hitCols = periods.map((period, i) => {
    const l = i === 0 ? Math.max(0, padL - 14) : (x(i - 1) + x(i)) / 2;
    const r = i === periods.length - 1 ? width - padR + 14 : (x(i) + x(i + 1)) / 2;
    const act = set(i);
    return (
      <button
        key={period}
        ref={(el) => {
          colRefs.current[i] = el;
        }}
        type="button"
        data-testid={`hit-column-${String(i)}`}
        aria-label={`Inspect ${compactPeriodLabel(period, periods)}`}
        style={{ left: l, width: Math.max(20, r - l) }}
        className={hitCls}
        onMouseEnter={act}
        onFocus={act}
        onClick={act}
        onBlur={onHitBlur}
        onKeyDown={onHitKey(i)}
      />
    );
  });
  const guide = (id: string, x1: number, x2: number, y1: number, y2: number, dash?: string) =>
    svg("line", { "data-testid": id, x1, x2, y1, y2, stroke: ctrl, strokeDasharray: dash });
  const baseY = baseVal !== undefined ? left.y(baseVal) : 0;
  const base = baseVal !== undefined && hasData;
  const baseRule = base && guide("baseline-rule", padL, width - padR, baseY, baseY, "4 3");
  const hairline =
    activeIdx !== null && guide("hover-hairline", x(activeIdx), x(activeIdx), 20, 184);
  const activeBand = activePeriod !== undefined ? bands.get(activePeriod) : undefined;
  const fmtBand = (v: string) => formatTrendValue(v, bandUnit ?? leftUnit, transform, "inline");
  const bandText =
    activeBand &&
    `Median ${fmtBand(activeBand.median)} · ` +
      `Q1–Q3 ${fmtBand(activeBand.q1)}–${fmtBand(activeBand.q3)} · n = ${String(activeBand.count)}`;
  const tooltip = activeIdx !== null && activePeriod !== undefined && (
    <div
      data-testid="trend-tooltip"
      style={{ left: tipLeft }}
      className="pointer-events-none absolute top-2 z-20 w-[252px] max-w-[calc(100%-16px)] rounded-ds-md border border-border-subtle bg-surface-raised p-3 text-caption text-text-primary shadow-2 tabular-nums"
    >
      <p className="mb-1.5 font-semibold text-text-primary">
        {compactPeriodLabel(activePeriod, periods)}
      </p>
      <ul className="grid gap-1">
        {lines.map(({ key, name, values: vals, units: uList, bars }, i) => {
          const v = vals[activeIdx] ?? null;
          const fb = bars ? leftUnit : combo ? rightUnit : leftUnit;
          const u = uList ? (uList[activeIdx] ?? undefined) : fb;
          const val = v == null ? "–" : formatTrendValue(v, u, transform, "inline");
          const sw = { index: i, series: key, bars, showForecast, compact: true };
          return (
            <li key={key} className="flex items-center justify-between gap-2">
              <span className="flex min-w-0 items-center gap-1.5">
                <SeriesSwatch {...sw} />
                <span className="truncate text-text-small-strong">{name}</span>
              </span>
              <span className="shrink-0 font-medium">{val}</span>
            </li>
          );
        })}
      </ul>
      {bandText && (
        <p className="mt-2 border-t border-border-hairline pt-1.5 text-caption text-text-small-strong">
          {bandText}
        </p>
      )}
    </div>
  );
  const dividerGroup =
    start >= 0 &&
    svg(
      "g",
      { "data-testid": "forecast-divider" },
      svg("path", { d: pathV(divider, 20, 184), stroke: ctrl, strokeDasharray: "4 3" }),
      svg("text", { x: divider + 6, y: 14, className: "cs-cov-axis" }, "Forecast"),
    );
  return (
    <figure className="grid min-w-0 gap-2 text-caption">
      <figcaption className="text-small font-medium text-text-primary">{caption}</figcaption>
      <div className="relative min-w-0" onMouseLeave={set(null)}>
        <div
          ref={frameRef}
          {...scrollRegion(width > containerWidth, `${caption} plot`)}
          className={`min-w-0 overflow-x-auto ${ring}`}
          onScroll={(e) => {
            setScrollLeft(e.currentTarget.scrollLeft);
          }}
        >
          <div className="relative" style={{ width }}>
            <svg {...chart} role="img">
              {left.ticks}
              {right.ticks}
              {dates}
              {baseRule}
              {periods.map(band)}
              {dividerGroup}
              {lines.map(plot)}
              {hairline}
            </svg>
            <div
              className="pointer-events-none absolute inset-x-0 top-4 h-[168px]"
              aria-label={`${caption} period inspection`}
            >
              {hitCols}
            </div>
          </div>
        </div>
        {tooltip}
      </div>
      <ul className="flex flex-wrap gap-3 text-text-small-strong" aria-label="Legend">
        {legend}
        {bands.size > 0 && (
          <li className="flex items-center gap-1.5">
            <svg width={16} height={12} aria-hidden="true" className="shrink-0">
              <path d="M8 1V11" stroke="var(--color-border-control)" strokeWidth={8} />
              <circle cx={8} cy={6} r={2.5} fill="var(--color-chart-1)" />
            </svg>
            <span>Cohort median & IQR</span>
          </li>
        )}
        {hasForecast && <li>Dashed = Forecast</li>}
      </ul>
    </figure>
  );
}
