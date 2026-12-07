import { createElement as h, useEffect, useEffectEvent, useState } from "react";
import { Alert } from "@/components/alert/Alert";
import { Button } from "@/components/base/buttons/button";
import { serviceText } from "../api";
import { unitLabel, writtenUnit } from "../moneyUnits";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { errorText } from "../useResource";
import { TraceDrawer } from "./IssuerInspector";
import { RV_OPTIONS, RvHistoryPanel } from "./RvHistoryPanel";
import { TrendPlot } from "./TrendPlot";
import {
  datedRatios,
  forecastPoint,
  missingForecast,
  periodLabel,
  seriesDecimal,
  trendCohort,
} from "./trendsHelpers";
import { isEligibleRun, seriesWithRevisionRecovery } from "./workbenchApi";
import type { LocalTrace, QueryRow, SeriesRequest, TraceOperand } from "./workbenchTypes";

const COMBO = "Revenue Bars + Margin Line";
const FORECAST = "Trailing vs Forecast Leverage";
const PRESETS: Record<string, string[]> = {
  "Leverage Path": ["net_debt_to_ebitda"],
  "Gross & EBITDA Margin Progression": ["gross_margin", "ebitda_margin"],
  "FCF & Cash Conversion": ["fcf", "fcf_conversion"],
  [FORECAST]: ["net_debt_to_ebitda"],
  [COMBO]: ["revenue", "ebitda_margin"],
};
const labels: Record<string, string> = {
  net_debt_to_ebitda: "Net leverage",
  gross_margin: "Gross margin",
  ebitda_margin: "EBITDA margin",
  fcf: "Free cash flow",
  fcf_conversion: "FCF conversion",
  revenue: "Revenue",
  ebitda: "EBITDA",
  ebitda_to_cash_interest: "Interest coverage",
};
const transforms: [string, string][] = [
  ["raw", "Raw"],
  ["indexed_100", "Indexed (100)"],
  ["pct_change", "% Change"],
];
type Props = {
  context: Pick<SeriesRequest, "scope" | "recommendationReference">;
  snapshotRevision: string;
  cohortRevision: string;
  getRevision: () => string;
  rows: readonly QueryRow[];
  selectedKeys: ReadonlySet<string>;
  reloadRevision: Parameters<typeof seriesWithRevisionRecovery>[1];
};
type Trace = { traceId: string; snapshotRevision: string; localTrace?: LocalTrace };
const field = "min-h-8 rounded-ds-sm border border-border-hairline px-2 text-small";
type Options = [string, string][];
function select(
  label: string,
  value: string | string[],
  options: Options,
  set: (v: string[]) => void,
) {
  const onChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    set(Array.from(e.target.selectedOptions, (o) => o.value));
  };
  const items = options.map(([key, text]) => h("option", { key, value: key }, text));
  const props = { className: field, value, multiple: Array.isArray(value), onChange };
  return h("label", { className: "grid gap-1" }, label, h("select", props, items));
}
const choices = (items: string[]): Options => items.map((key) => [key, key]);
const single = (label: string, value: string, options: Options, set: (v: string) => void) =>
  select(label, value, options, ([v = ""]) => {
    set(v);
  });
const id = (line: { entity: string; metric: string }) => JSON.stringify([line.entity, line.metric]);

export function OverlaidTrendsView(p: Props) {
  const { snapshotRevision, cohortRevision, getRevision, reloadRevision } = p;
  const [template, setTemplate] = useState("Leverage Path");
  const [custom, setMetrics] = useState<string[]>();
  const [periodKind, setPeriodKind] = useState("FY");
  const [controls, setControls] = useState(true);
  const [picked, setPicked] = useState<string[]>();
  const [transform, setTransform] = useState("raw");
  const [anchor, setAnchor] = useState("");
  const [clip, setClip] = useState(false);
  const [showForecast, setShowForecast] = useState(false);
  const [rvOverlay, setRvOverlay] = useState("None");
  const [table, setTable] = useState(false);
  const [recovery, setRecovery] = useState<{ from: string; to: string }>();
  const [trace, setTrace] = useState<Trace>();
  const revisionPending = snapshotRevision !== cohortRevision;
  const metrics = custom ?? PRESETS[template] ?? [];
  const combo = template === COMBO;
  const indexed = transform !== "raw";
  const rows = p.rows.filter(isEligibleRun);
  const names = new Map(rows.map((row) => [row.key, serviceText(row.name?.trim() || row.key)]));
  const selected = [...p.selectedKeys].filter((key) => names.has(key));
  const defaults = selected.length ? selected : [...names.keys()].slice(0, 4);
  const entities = (picked?.filter((key) => names.has(key)) ?? defaults).slice(0, combo ? 1 : 10);
  const request: SeriesRequest = {
    ...p.context,
    entities,
    metrics,
    periodKind,
    clip,
    transform: transform as SeriesRequest["transform"],
    anchorPeriod: indexed ? anchor || null : null,
    ...(showForecast && { includeForecast: true }),
    ...(rvOverlay !== "None" && { rvOverlay }),
  };
  // Keep an in-flight retry when its cohort revision catches up.
  const revisionKey = recovery?.to === snapshotRevision ? recovery.from : snapshotRevision;
  const [attempt, setAttempt] = useState(0);
  const key = JSON.stringify([revisionKey, attempt, request]);
  const fetchPinned = useEffectEvent((signal: AbortSignal) => {
    const refresh: typeof reloadRevision = (to, meta) => {
      setRecovery({ from: revisionKey, to });
      return reloadRevision(to, meta);
    };
    const spec = { ...request, snapshotRevision: getRevision() };
    return seriesWithRevisionRecovery(spec, refresh, signal);
  });
  type Result = Awaited<ReturnType<typeof seriesWithRevisionRecovery>> | string;
  const [reply, setReply] = useState<{ key: string; result: Result }>();
  useEffect(() => {
    const ctrl = new AbortController();
    const load = fetchPinned(ctrl.signal).catch(errorText);
    void load.then((result) => {
      if (!ctrl.signal.aborted) setReply({ key, result });
    });
    return ctrl.abort.bind(ctrl);
  }, [key]);
  const value = reply?.key === key ? reply.result : undefined;
  const error = typeof value === "string" ? value : "";
  const pinned = typeof value === "object" && value.snapshotRevision === cohortRevision;
  const data = !revisionPending && pinned ? value.data : undefined;
  const { anchorPeriod, periods = [], series = [], rvHistory = [] } = data ?? {};
  const warnings = data && pinned ? value.warnings : [];
  const missing = showForecast && data ? missingForecast(metrics, periods, series) : [];
  const traceStyle = { color: "link-gray", className: "min-h-8 min-w-8", size: "sm" } as const;
  const traceButton = (traceId: string, children: string, cohort?: TraceOperand[]) => {
    const localTrace = cohort && {
      formula: "Cohort median and interquartile range · computed",
      operands: cohort,
    };
    const onPress = setTrace.bind(null, { traceId, snapshotRevision: cohortRevision, localTrace });
    return h(Button, { ...traceStyle, onPress, children });
  };
  const candidates = new Set(rows.flatMap((r) => Object.keys(datedRatios(r))));
  const units = (metric: string) =>
    new Set(series.flatMap((line) => (line.metric === metric ? line.units.filter(Boolean) : [])));
  const percent = transform === "pct_change";
  const bandMetrics = combo ? metrics.slice(0, 1) : metrics;
  const summary = bandMetrics.map((metric) => {
    const raw = units(metric);
    const cohorts = new Map<string, NonNullable<ReturnType<typeof trendCohort>>>();
    const eligible = data && (!indexed || anchorPeriod) ? candidates : [];
    for (const key of eligible) {
      if (!key.startsWith(periodKind + ":") || forecastPoint(key)) continue;
      const band = trendCohort(rows, metric, key, anchorPeriod, percent);
      const compatible = indexed || !raw.size || raw.has(band?.unit ?? null);
      if (band?.count && compatible) cohorts.set(key, band);
    }
    return { metric, cohorts };
  });
  const bandPeriods = summary.flatMap(({ cohorts }) => [...cohorts.keys()]);
  const domain = [...new Set(periods.concat(bandPeriods))].sort();
  const offsets = domain.map((key) => periods.indexOf(key));
  const transformUnit = percent ? "%" : "Index";
  const renderCohort = (period: string, cohort: ReturnType<typeof trendCohort>) => {
    if (!cohort) return null;
    const { bucket, count, unit, operands } = cohort;
    const label = periodLabel(period);
    const props = { key: period, className: "mr-2" };
    if (!bucket)
      return h("span", props, `${label} · Cohort band hidden (n = ${String(count)} < 3)`);
    const amount = (value: string) => writtenUnit(value, indexed ? transformUnit : unit);
    const values = `Median ${amount(bucket.median)} · Q1 ${amount(bucket.q1)} · Q3 ${amount(bucket.q3)} · n = ${String(count)} · computed`;
    return h("span", props, table && values, " ", traceButton(period, "Trace " + label, operands));
  };
  const plot = ({ metric, cohorts }: (typeof summary)[number]) => {
    const keys = combo ? metrics : [metric];
    const title = (key: string) => {
      const unit = indexed ? transformUnit : unitLabel([...units(key)][0] ?? "");
      return [labels[key], unit].filter(Boolean).join(" · ");
    };
    const caption = keys.map(title).join(" | ");
    const mixed = keys.some((key) => units(key).size > 1);
    const included = (line: (typeof series)[number]) =>
      keys.includes(line.metric) && !line.excludedFromTransform;
    const lines = series.filter(included).map((line) => {
      const values = clip ? line.displayValues : line.transformedValues;
      return {
        key: id(line),
        name: (combo ? labels[line.metric] : names.get(line.entity)) ?? "",
        bars: combo && line.metric === "revenue",
        values: offsets.map((i) => values[i] ?? null),
      };
    });
    const buckets = [...cohorts].flatMap(([p, c]) => (c.bucket ? [[p, c.bucket] as const] : []));
    const bands = new Map(buckets);
    const notes = Array.from(cohorts, ([period, cohort]) => renderCohort(period, cohort));
    const hasPoints = lines.some((l) => l.values.some((v) => v != null)) || bands.size > 0;
    const chart =
      mixed && !indexed
        ? h("p", null, caption + " · Mixed units. See Data Table.")
        : !hasPoints
          ? h(
              "p",
              { className: "text-small text-text-small-strong" },
              caption + " · No observations for this selection.",
            )
          : h(TrendPlot, {
              caption,
              periods: domain,
              lines,
              bands,
              showForecast,
              precision: indexed ? (percent ? 2 : 1) : undefined,
            });
    const mixedNote =
      indexed && mixed && !series.some((line) => included(line) && line.note)
        ? h("p", null, "Mixed units. Each indexed line uses its own reporting unit.")
        : null;
    return h("div", { key: metric }, mixedNote, chart, notes);
  };
  const columns = ["Issuer", "Metric", ...domain.map(periodLabel), "Trace"];
  const head = columns.map((key) => h("th", { key, scope: "col" }, key));
  const row = (key: string, name: string | undefined, values: React.ReactNode[]) => {
    const cells = values.map((v, i) => h("td", { key: i }, v));
    return h("tr", { key }, h("th", { scope: "row" }, name), cells);
  };
  const cells = series.map((line) => {
    const values = offsets.map((i) => {
      const value = line.transformedValues[i];
      if (value == null) return "–";
      if (indexed) return [value, transformUnit, "computed"].join(" · ");
      return [writtenUnit(value, line.units[i]), line.origins[i]].filter(Boolean).join(" · ");
    });
    const trace = line.traceId && traceButton(line.traceId, "Trace");
    return row(id(line), names.get(line.entity), [labels[line.metric], ...values, trace]);
  });
  const cohortRows = summary.map(({ metric, cohorts }) => {
    const values = domain.map((key) => renderCohort(key, cohorts.get(key)));
    return cohorts.size > 0 && row(metric, "Cohort band", [labels[metric], ...values, null]);
  });
  const tableProps = { className: "cs-cov-table", "aria-label": "Financial series" };
  const header = h("thead", null, h("tr", null, head));
  const exact = h("table", tableProps, header, h("tbody", null, cells, cohortRows));
  const seriesNotes = series.map((line) => {
    if (!line.note) return null;
    const raw = line.rawValues[periods.indexOf(anchorPeriod ?? "")];
    const zero = line.excludedFromTransform && raw != null && seriesDecimal(raw) === "0";
    const note = zero ? "Excluded at anchor: explicit zero" : line.note;
    const words = [names.get(line.entity), labels[line.metric], note];
    return h("p", { key: id(line) }, words.join(" · "));
  });
  const view = (label: string, next: boolean) => {
    const active = next === table,
      onClick = setTable.bind(null, next);
    const className = active ? field + " bg-surface-selected" : field;
    return h("button", { className, onClick, "aria-pressed": active }, label);
  };
  const choose = (next: string) => {
    setTemplate(next);
    setShowForecast(next === FORECAST);
    setMetrics(undefined);
    setAnchor("");
  };
  const selectPeriod = (next: string) => {
    setAnchor("");
    setPeriodKind(next);
  };
  const pickMetrics = (next: string[]) => {
    if (next.length) setMetrics(next.slice(0, 6));
  };
  const dates = new Set(periods.concat(anchor).filter(Boolean));
  const anchors: Options = Array.from(dates, (p) => [p, periodLabel(p)]);
  const flipClip = setClip.bind(null, !clip);
  const clipInput = h("input", { type: "checkbox", checked: clip, onChange: flipClip });
  const grid = "cs-cov-card col-span-12 grid min-w-0 gap-3";
  const rails = { disabled: revisionPending, className: "grid gap-3" };
  const issuer = combo ? (entities[0] ?? "") : entities;
  const inputs = [
    single("Chart template", template, choices(Object.keys(PRESETS)), choose),
    select(combo ? "Issuer" : "Issuers", issuer, [...names], setPicked),
    !combo && select("Metrics", metrics, Object.entries(labels), pickMetrics),
    single("Period kind", periodKind, choices(["FY", "FQ", "LTM"]), selectPeriod),
    single("Transform", transform, transforms, setTransform),
    indexed && single("Anchor period", anchor, [["", "Auto"], ...anchors], setAnchor),
    h("label", null, clipInput, " P5–P95 display clip"),
    <button
      key="forecast"
      type="button"
      className={field + " min-w-8" + (showForecast ? " bg-surface-selected" : "")}
      aria-pressed={showForecast}
      onClick={setShowForecast.bind(null, !showForecast)}
    >
      Show forecast
    </button>,
    single("RV overlay", rvOverlay, choices(RV_OPTIONS), setRvOverlay),
  ];
  const regionName = table ? "Overlaid trends data table" : "Overlaid trends chart";
  const region: React.HTMLAttributes<HTMLDivElement> = scrollRegion(true, regionName);
  const scroll = { ...region, className: "cs-cov-table-wrap grid gap-4" };
  const retry = setAttempt.bind(null, attempt + 1);
  const onClick = setControls.bind(null, !controls);
  const collapse = { type: "button", className: field, "aria-expanded": controls, onClick };
  const close = setTrace.bind(null, undefined);
  const detail = trace?.snapshotRevision === cohortRevision && trace;
  return (
    <div className="@container grid grid-cols-12 items-start gap-4 tabular-nums">
      <div className={grid + " @4xl:col-span-3"}>
        {h("button", collapse, controls ? "Hide controls" : "Show controls")}
        {controls && h("fieldset", rails, ...inputs)}
      </div>
      <section className={grid + " @4xl:col-span-9"}>
        {h("div", { className: "flex gap-2" }, view("Chart", false), view("Data Table", true))}
        {clip && <p className="cs-cov-computed">Display-only clip</p>}
        {error && <Button onPress={retry}>{serviceText(error)} Retry</Button>}
        {!data && !error && <p role="status">Loading series…</p>}
        {warnings.map((warning) => (
          <Alert key={warning} tone="warning" title={serviceText(warning)} />
        ))}
        {missing.length > 0 && (
          <p role="status">
            No forecast points for {missing.map((metric) => labels[metric]).join(", ")} in this
            selection.
          </p>
        )}
        {anchorPeriod && <p>Anchor period {periodLabel(anchorPeriod)}</p>}
        {seriesNotes}
        {data && h("div", scroll, table ? exact : summary.map(plot))}
        {data && rvOverlay !== "None" && <RvHistoryPanel history={rvHistory} table={table} />}
        {data && detail && (
          <TraceDrawer {...detail} peers={p.rows} onClose={close} issuerInHeading />
        )}
      </section>
    </div>
  );
}
