import { createElement as h, Fragment, useCallback, useId, useState } from "react";
import { ChartTable, type TableRowData } from "@/components/chart/ChartTable";
import { Expanding } from "@/components/kit/Expanding";
import { decimalText, readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { fitLine } from "../coverage/coverageMath";
import { useWidth } from "../coverage/useWidth";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { useResource } from "../useResource";
import * as grid from "./screenerPacks";
import { pill, pillButton } from "./ScreenerControls";
import { seriesWithRevisionRecovery } from "./workbenchApi";
import type { QueryRow, SeriesRequest } from "./workbenchTypes";
type Props = Pick<SeriesRequest, "scope" | "recommendationReference"> & {
  rows: readonly QueryRow[];
  selectedKeys: ReadonlySet<string>;
  snapshotRevision: string;
  reloadRevision: Parameters<typeof seriesWithRevisionRecovery>[1];
  periodKey: string | null;
  marketOnly?: number;
  onIssuer: (key: string) => void;
};
type Choice = { key: string; label: string };
type Point = Choice & {
  issuer: string;
  x: string;
  y: string;
  units?: readonly (string | undefined)[];
};
const axes = grid.availableColumnsForMode("issuers").filter((c) => c.align === "right");
const choices = axes.map(({ id, label }) => ({ key: id, label }));
const defaultMeasure = { key: "mid_3y_dm", label: "Mid 3Y DM", index: "3Y DM", unit: "bps" };
const measures: (Choice & { unit: string; index?: string })[] = [
  defaultMeasure,
  { key: "mid_ytm", label: "Mid YTM", index: "YTM", unit: "%" },
  { key: "oas", label: "OAS", unit: "bps" },
  { key: "z_spread", label: "Z-Spread", unit: "bps" },
];
const indexSeries = { transform: "raw", periodKind: "FY", rvOverlay: "Index Statistics" } as const;
const legsOf = (r: QueryRow) => r.tranches ?? [r];
const loanName = (leg: QueryRow) =>
  ["rv.Loan Name", "rv.Loan Type"]
    .map((id) => String(grid.readScreenerField(leg, id, null) ?? "").trim())
    .find((name) => name && !/^[-–—]$/.test(name));
function resolvedUnit(unit = "") {
  const text = unit.trim().toLowerCase().replace(/\s+/g, " ");
  if (/^(bp|basis points)$/.test(text)) return "bps";
  if (/^(×|multiples?)$/.test(text)) return "x";
  if (/^(pct|percent)$/.test(text)) return "%";
  if (/^(x|%|pp|bps|pts|score points)$/.test(text)) return text;
}
// Percentage points keep a percentage's one-decimal table precision, under their own unit ("12.3 pp").
const tableFigure = (value: string, unit: string) =>
  unit === "pp"
    ? displayNumber(value, "%", "table").replace("%", " pp")
    : displayNumber(value, unit, "table");
// A label that already names its unit, such as "(pp)", is not given a second one.
const axisLabel = (label: string, unit?: string) =>
  unit && !/\([^)]*\)$/.test(label) ? `${label} (${unit})` : label;
function numeric(value: string | number | null | undefined) {
  const text = String(value ?? "").trim();
  const [mantissa = "", exponent = "0"] = text.split(/e/i);
  const dec = readDecimal(mantissa);
  const shift = Number(exponent);
  return dec && Number.isFinite(Number(text)) && Math.abs(shift) <= 324
    ? decimalText(dec.n, dec.places - shift)
    : null;
}
const figure = (r: QueryRow, id: string, pk: string | null = null) =>
  numeric(grid.readScreenerField(r, id, pk));
const dateText = (v: number) => new Date(v).toISOString().slice(0, 10);
function maturity(leg: QueryRow) {
  const value = typeof leg.maturity === "object" ? leg.maturity?.value : null;
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const time = Date.parse(value);
  return Number.isFinite(time) && dateText(time) === value ? String(time) : null;
}
function picker(label: string, value: string, choices: Choice[], change: (v: string) => void) {
  const options = choices.map(({ key, label }) => h("option", { key, value: key }, label));
  const onChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    change(e.target.value);
  };
  const select = h("select", { className: pill(false), value, onChange }, options);
  return h("label", { className: "cs-cov-field" }, label, select);
}
const fitCaption = ({ r2, count }: NonNullable<ReturnType<typeof fitLine>>) =>
  `R²: ${r2 === null ? "N/A (constant Y)" : Number(r2).toFixed(2)} · n = ${String(count)}`;
type PlotProps = {
  points: Point[];
  labels: [string, string];
  curve?: boolean;
  fitState?: { comparable: boolean; show: boolean; unit?: string };
  index?: { label: string; value: string; unit?: string };
  onIssuer: Props["onIssuer"];
  empty?: string;
};
const fraction = (text: string) => {
  const [n, d = "1"] = text.split("/");
  return Number(n) / Number(d);
};
function scale(values: number[], start: number, end: number) {
  const [lo, hi] = [Math.min(...values), Math.max(...values)];
  const at = (v: number) => start + (end - start) * (hi === lo ? 0.5 : (v - lo) / (hi - lo));
  return { lo, hi, at, ticks: [...new Set([lo, (lo + hi) / 2, hi])] };
}
function Plot({ points, labels, curve, fitState, index, onIssuer, empty }: PlotProps) {
  const [table, setTable] = useState(false);
  const [ref, width] = useWidth<HTMLDivElement>(620);
  const clip = useId();
  if (!points.length) return <p>{empty ?? "No observations for this selection."}</p>;
  const [xLabel, yLabel] = labels;
  const title = `${yLabel} by ${xLabel}`;
  const [left, right] = [64, Math.max(524, width - 50)];
  const indexY = index && Number(index.value);
  const x = scale(
    points.map((p) => Number(p.x)),
    left,
    right,
  );
  const y = scale(points.map((p) => Number(p.y)).concat(indexY ?? []), 240, 20);
  const formatX = (p: Point) =>
    curve ? dateText(Number(p.x)) : p.units?.[0] ? tableFigure(p.x, p.units[0]) : p.x;
  const formatY = (p: Point) => {
    const unitForY = p.units?.[1] ?? fitState?.unit;
    return unitForY ? tableFigure(p.y, unitForY) : p.y;
  };
  const tick = (v: number) => Number(v.toPrecision(5)).toLocaleString("en-US");
  const distinct = [...new Map(points.map((p) => [p.issuer, p])).values()];
  const unit = fitState?.unit;
  const percent = unit === "%" || unit === "pp";
  const mode = percent ? "percent" : "bps";
  const fit = fitState?.show && fitState.comparable && fitLine(distinct, mode, true);
  const fitted = (v: number) =>
    fit ? y.at(fraction(fit.slopeExact) * v + fraction(fit.interceptExact)) : 0;
  const text = (label: string, x: number, y: number, textAnchor = "middle") =>
    h("text", { key: [x, y].join(":"), x, y, textAnchor, className: "cs-cov-axis" }, label);
  const fitStroke = { x1: left, x2: right, className: "cs-cov-fit" };
  const line = (y1: number, y2: number, label: string, clipPath?: string) =>
    h("line", { ...fitStroke, y1, y2, "aria-label": label, clipPath });
  const dot = (p: Point) => {
    const caption = [p.label, formatX(p), formatY(p)].join(" · ");
    const position = { cx: x.at(Number(p.x)), cy: y.at(Number(p.y)) };
    const open = onIssuer.bind(null, p.issuer);
    const onKeyDown = (e: React.KeyboardEvent<SVGCircleElement>) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      e.preventDefault();
      open();
    };
    const className =
      "cursor-pointer fill-transparent stroke-transparent focus-visible:stroke-text-primary";
    const hit = { ...position, className, role: "button", tabIndex: 0, "aria-label": caption };
    const title = h("title", null, caption);
    const target = h("circle", { ...hit, r: 16, onClick: open, onKeyDown }, title);
    const mark = h("circle", { ...position, r: 5, className: "cs-cov-dot" });
    return h("g", { key: p.key }, mark, target);
  };
  const vertices = points.map((p) => [x.at(Number(p.x)), y.at(Number(p.y))].join(",")).join(" ");
  const bounds = { x: left, y: 20, width: right - left, height: 220 };
  const chart = (
    <svg width={right + 50} height={283} aria-label={title} role="group">
      <defs>{h("clipPath", { id: clip }, h("rect", bounds))}</defs>
      <path className="cs-cov-grid" fill="none" d={`M64 20V240H${String(right)}`} />
      {x.ticks.map((v) => text(curve ? dateText(v) : tick(v), x.at(v), 258))}
      {y.ticks.map((v) => text(tick(v), left - 8, y.at(v) + 4, "end"))}
      {text(xLabel, (left + right) / 2, 278)}
      {text(yLabel, left, 12, "start")}
      {fit && line(fitted(x.lo), fitted(x.hi), "OLS fitted line", `url(#${clip})`)}
      {indexY !== undefined && line(y.at(indexY), y.at(indexY), "Index Statistics reference")}
      {curve && <polyline className="cs-cov-trend" points={vertices} />}
      {points.map(dot)}
    </svg>
  );
  const rows: TableRowData[] = points.map((p) => ({
    label: p.label,
    cells: [formatX(p), formatY(p)],
  }));
  if (index) {
    rows.push({
      label: index.label,
      cells: [null, index.unit ? displayNumber(index.value, index.unit, "table") : index.value],
    });
  }
  const region = scrollRegion(true, "Scatter and curve chart");
  const canvas = h("div", { ...region, ref, className: "min-w-0 overflow-x-auto" }, chart);
  const hint = distinct.length < 5 ? "at least 5 issuers" : "variation on the X axis";
  const gap = fitState?.comparable ? hint : "matching currencies and resolved units";
  const items = (fit ? fit.distances : []).map(({ key, exact }, i) => {
    const direction = exact?.startsWith("-") ? "below" : "above";
    const residualUnit = percent ? "bps" : unit;
    const distance =
      exact && exact !== "0"
        ? [exact.replace(/^-/, ""), residualUnit, direction, "line"].join(" ")
        : null;
    return h("li", { key }, distinct[i]?.label, " · ", distance || "on the line");
  });
  const trace = fit && (
    <Expanding
      summary={
        <>
          {`${fitCaption(fit)} · `}
          <span>OLS fit Trace</span>
        </>
      }
    >
      <p>{`Slope ${fit.slopeExact} · Intercept ${fit.interceptExact}`}</p>
      <ul>{items}</ul>
    </Expanding>
  );
  const controls = { role: "group", "aria-label": "Chart presentation", className: "flex gap-1" };
  const button = (label: string, active: boolean) =>
    pillButton(label, { "aria-pressed": active === table, onClick: setTable.bind(null, active) });
  const toggles = h("div", controls, button("Chart", false), button("Data Table", true));
  const data = <ChartTable caption={title} head={["Issuer", ...labels]} rows={rows} />;
  const status = fitState?.show && <p role="status">Requires {gap}</p>;
  return h(Fragment, null, toggles, table ? data : canvas, fit ? trace : status);
}
const toolbar = (...children: React.ReactNode[]) =>
  h("div", { className: "flex flex-wrap items-end gap-3" }, ...children);
const suppliedReport = (r: QueryRow) =>
  r.completeness?.report !== false && Boolean(r.runAsOf || r.cp1 || r.factors);
function Scatter({ rows, periodKey, onIssuer, marketOnly = 0 }: Props) {
  const [xKey, setX] = useState("cp1.ratio.net_lev");
  const [yKey, setY] = useState("rv.mid_3y_dm");
  const [showFit, setFit] = useState(false);
  const [x, y] = [xKey, yKey].map((id) => axes.find((c) => c.id === id));
  if (!x || !y) return null;
  const axisPair = [x, y];
  const marketAxes = axisPair.filter((axis) => axis.group === "Market & RV");
  const priced = marketAxes.some((axis) => axis.id !== "rv.Size");
  const cross = marketAxes.length === 1;
  const eligible = cross ? rows.filter((r) => !r.rv || suppliedReport(r)) : rows;
  const excluded = cross ? marketOnly + rows.length - eligible.length : 0;
  const points = eligible.flatMap((r) => {
    const [x, y] = axisPair.map((axis) => figure(r, axis.id, periodKey));
    if (x == null || y == null) return [];
    const units = axisPair.map((axis) =>
      axis.id === "rv.Size"
        ? grid.sizeUnit({ ...r, currency: null }, "")
        : resolvedUnit(grid.screenerUnit(r, axis, periodKey) ?? "score points"),
    );
    const currency = priced ? grid.currencyOf(r) : "";
    const point = { key: r.key, issuer: r.issuerKey ?? r.key, label: grid.comparisonName(r), x, y };
    return [{ ...point, units, currency }];
  });
  const [xUnit, yUnit] = points[0]?.units ?? [];
  const mixed = points.some(({ units }) => units[0] !== xUnit || units[1] !== yUnit);
  const code = points[0]?.currency;
  const comparable =
    !mixed && !!xUnit && !!yUnit && code !== undefined && points.every((p) => p.currency === code);
  const labels: PlotProps["labels"] = [axisLabel(x.label, xUnit), axisLabel(y.label, yUnit)];
  const fitState = { comparable, show: showFit, unit: yUnit };
  const onChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setFit(e.target.checked);
  };
  const input = <input type="checkbox" checked={showFit} onChange={onChange} />;
  const attrs = { className: "flex min-h-8 items-center gap-2" };
  const toggle = h("label", attrs, input, "Show OLS fit");
  const gap = excluded > 0 && <p>Excluded {excluded} market-only peers</p>;
  const empty = `No issuer has both ${x.label} (X axis) and ${y.label} (Y axis) in this selection. Choose other axes.`;
  const plot = <Plot {...{ points, fitState, onIssuer, labels, empty }} />;
  const chart = mixed ? <p>Mixed units for this axis selection.</p> : plot;
  const xAxis = picker("X axis", xKey, choices, setX);
  const yAxis = picker("Y axis", yKey, choices, setY);
  return h(Fragment, null, toolbar(xAxis, yAxis, toggle), gap, chart);
}
function CreditCurve({ rows, selectedKeys, onIssuer, reloadRevision, ...props }: Props) {
  const { scope, recommendationReference, snapshotRevision } = props;
  const [issuerKey, setIssuer] = useState("");
  const [measureKey, setMeasure] = useState(defaultMeasure.key);
  const [chosenCurrency, setCurrency] = useState("");
  const [indexKey, setIndex] = useState("");
  const issuers = rows.filter((r) => r.tranches?.length || r.rv);
  const selectedIssuer = issuers.find((r) => selectedKeys.has(r.key));
  const row = issuers.find((r) => r.key === issuerKey) ?? selectedIssuer ?? issuers[0];
  const measure = measures.find((m) => m.key === measureKey) ?? defaultMeasure;
  const legs = row ? legsOf(row) : [];
  const issuer = row?.key ?? "";
  const label = row ? grid.comparisonName(row) : "";
  const currencies = [...new Set(legs.flatMap((leg) => grid.currencyOf(leg) ?? []))];
  const currency = currencies.find((code) => code === chosenCurrency) ?? currencies[0] ?? "";
  const candidates = legs.flatMap((leg) => {
    const x = maturity(leg);
    const y = figure(leg, `rv.${measure.key}`);
    return x && y
      ? [
          {
            key: leg.key,
            issuer,
            label: [label, loanName(leg)].filter(Boolean).join(" · "),
            x,
            y,
            units: [undefined, measure.unit] as [string?, string?],
            currency: grid.currencyOf(leg),
          },
        ]
      : [];
  });
  const points = candidates.filter((p) => p.currency === currency);
  points.sort((a, b) => Number(a.x) - Number(b.x));
  const load = useCallback(
    (signal: AbortSignal) => {
      const base = { scope, recommendationReference, snapshotRevision, ...indexSeries };
      const req = { ...base, entities: [], metrics: [] };
      return seriesWithRevisionRecovery(req, reloadRevision, signal);
    },
    [scope, recommendationReference, snapshotRevision, reloadRevision],
  );
  const { value, error, retry } = useResource(load);
  const history = value?.snapshotRevision === snapshotRevision ? (value.data.rvHistory ?? []) : [];
  const prefix = `${measure.index ?? ""}:`;
  const benchmarks = history.flatMap(({ id: key, label, unit, points }) => {
    const point = points.at(-1);
    if (!point || !key.startsWith(prefix) || unit !== measure.unit) return [];
    const valid = grid.isoCurrency(point.currency) === currency && numeric(point.value) !== null;
    return valid ? [{ key, label: `${serviceText(label)} · ${point.date}`, point }] : [];
  });
  const selected = benchmarks.find((b) => b.key === indexKey);
  const names = issuers.map((r) => ({ key: r.key, label: grid.comparisonName(r) }));
  const codes = currencies.map((key) => ({ key, label: key }));
  const indices = [{ key: "", label: "No index" }, ...benchmarks];
  const overlay = picker("Index Statistics", selected?.key ?? "", indices, setIndex);
  const index = selected && {
    label: selected.label,
    value: selected.point.value,
    unit: measure.unit,
  };
  const labels: PlotProps["labels"] = ["Maturity", axisLabel(measure.label, measure.unit)];
  const withheld = candidates.length - points.length;
  const byIssuer = picker("Curve issuer", issuer, names, setIssuer);
  const byMeasure = picker("Market measure", measureKey, measures, setMeasure);
  const byCurrency = picker("Currency", currency, codes, setCurrency);
  const action = error && pillButton("Retry Index Statistics", { onClick: retry });
  const controls = toolbar(byIssuer, byMeasure, byCurrency, !!benchmarks.length && overlay, action);
  const gap = withheld > 0 && <p>Withheld {withheld} with a different or missing currency.</p>;
  const note = selected?.point.dateSource === "read_time" && <p>Date inferred from read time</p>;
  const chart = <Plot curve {...{ points, onIssuer, index, labels }} />;
  return h(Fragment, null, controls, gap, note, chart);
}
export function ScatterAndCurveView(props: Props) {
  const [curve, setCurve] = useState(false);
  const { rows, periodKey } = props;
  const hasMetric = (r: QueryRow) => axes.some((a) => figure(r, a.id, periodKey) !== null);
  const hasMarket = (r: QueryRow) => measures.some((m) => figure(r, `rv.${m.key}`) !== null);
  if (!rows.some((r) => hasMetric(r) || legsOf(r).some(hasMarket)))
    return <p role="status">Source gap · {rows.length} issuers without supplied observations.</p>;
  const scatter = { "aria-pressed": !curve, onClick: setCurve.bind(null, false) };
  const credit = { "aria-pressed": curve, onClick: setCurve.bind(null, true) };
  const tabs = [pillButton("X / Y Scatter", scatter), pillButton("Credit Curve", credit)];
  const group = { role: "group", "aria-label": "Scatter and curve views" };
  const nav = h("div", { ...group, className: "flex flex-wrap gap-1" }, ...tabs);
  const layout = { className: "cs-cov-card grid min-w-0 gap-3 tabular-nums" };
  return h("section", layout, nav, h(curve ? CreditCurve : Scatter, props));
}
