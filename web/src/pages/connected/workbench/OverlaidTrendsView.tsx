import { createElement as h, useEffect, useEffectEvent, useId, useRef, useState } from "react";
import { Alert } from "@/components/alert/Alert";
import { useDrawerSnapshot } from "@/components/application/slideout-menus/slideout-menu";
import { Button } from "@/components/base/buttons/button";
import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { decimalText, readDecimal } from "@/utils/decimalText";
import { displayNumber, fractionUnit, type NumberContext } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { difference } from "../coverage/coverageMath";
import { unitLabel, writtenUnit } from "../moneyUnits";
import { plainDecimal } from "../report/forecastDrivers";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { changeSign, tone } from "../signal";
import { errorText } from "../useResource";
import { TraceDrawer } from "./IssuerInspector";
import { RV_OPTIONS, RvHistoryPanel } from "./RvHistoryPanel";
import { TrendPlot } from "./TrendPlot";
import {
  comparePeriods,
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
const field =
  "min-h-8 rounded-ds-sm border border-border-control bg-surface-card px-2 text-small text-text-primary focus-visible:outline-2 focus-visible:outline-focus-ring";
type Options = [string, string][];
const choices = (items: string[]): Options => items.map((key) => [key, key]);
const single = (label: string, value: string, options: Options, set: (v: string) => void) => {
  const onChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    set(e.target.value);
  };
  const items = options.map(([key, text]) => h("option", { key, value: key }, text));
  return h(
    "label",
    { className: "grid gap-1 text-small text-text-small-strong" },
    label,
    h("select", { className: field, value, onChange }, items),
  );
};

function MultiSelectPicker({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string[];
  options: Options;
  onChange: (next: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const focusFirstRef = useRef(false);
  const labelId = useId();
  const panelId = useId();

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onPanelKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        setOpen(false);
        triggerRef.current?.focus();
        return;
      }
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      const panel = panelRef.current;
      if (!panel) return;
      const inputs = Array.from(
        panel.querySelectorAll<HTMLInputElement>('input[type="checkbox"]:not(:disabled)'),
      );
      if (!inputs.length) return;
      event.preventDefault();
      const current = inputs.indexOf(document.activeElement as HTMLInputElement);
      const delta = event.key === "ArrowDown" ? 1 : -1;
      const next = current < 0 ? 0 : (current + delta + inputs.length) % inputs.length;
      inputs[next]?.focus();
    };
    const panel = panelRef.current;
    if (focusFirstRef.current && panel) {
      focusFirstRef.current = false;
      panel.querySelector<HTMLInputElement>('input[type="checkbox"]:not(:disabled)')?.focus();
    }
    document.addEventListener("mousedown", onPointerDown);
    panel?.addEventListener("keydown", onPanelKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      panel?.removeEventListener("keydown", onPanelKeyDown);
    };
  }, [open]);

  const toggleOption = (key: string) => {
    const next = value.includes(key)
      ? value.filter((item) => item !== key)
      : options.map(([k]) => k).filter((k) => value.includes(k) || k === key);
    onChange(next);
  };

  const selectedLabels = options.filter(([key]) => value.includes(key)).map(([, text]) => text);
  const summary =
    selectedLabels.length === 0
      ? "None selected"
      : selectedLabels.length <= 2
        ? selectedLabels.join(", ")
        : `${String(selectedLabels.length)} of ${String(options.length)} selected`;

  return (
    <div
      ref={rootRef}
      className="relative grid gap-1"
      onBlur={(event) => {
        const next = event.relatedTarget as Node | null;
        if (open && next && !rootRef.current?.contains(next)) setOpen(false);
      }}
    >
      <span id={labelId} className="text-small text-text-small-strong">
        {label}
      </span>
      <button
        ref={triggerRef}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={`${label}: ${summary}`}
        className={field + " flex w-full items-center justify-between gap-2 text-left"}
        onClick={() => {
          setOpen((was) => !was);
        }}
        onKeyDown={(event) => {
          if (event.key === "Escape" && open) {
            event.preventDefault();
            setOpen(false);
            return;
          }
          if (event.key === "ArrowDown") {
            event.preventDefault();
            if (open) {
              panelRef.current
                ?.querySelector<HTMLInputElement>('input[type="checkbox"]:not(:disabled)')
                ?.focus();
            } else {
              focusFirstRef.current = true;
              setOpen(true);
            }
          }
        }}
      >
        <span className="truncate">{summary}</span>
        <span aria-hidden="true" className="text-caption text-text-small-strong">
          {open ? "▲" : "▼"}
        </span>
      </button>
      {open && (
        <div
          ref={panelRef}
          id={panelId}
          role="group"
          aria-labelledby={labelId}
          className="absolute left-0 top-full z-20 mt-1 grid max-h-60 min-w-full gap-1 overflow-y-auto rounded-ds-md border border-border-control bg-surface-card p-2 shadow-2"
        >
          {options.map(([key, text]) => (
            <label
              key={key}
              className="flex cursor-pointer items-center gap-2 rounded-ds-sm px-2 py-1 text-small text-text-primary hover:bg-surface-subtle"
            >
              <input
                type="checkbox"
                checked={value.includes(key)}
                onChange={() => {
                  toggleOption(key);
                }}
                className="size-4 accent-[var(--color-action)]"
              />
              <span>{text}</span>
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

const TONE_KEY: Record<string, string> = {
  net_debt_to_ebitda: "net_leverage",
  ebitda_to_cash_interest: "interestCover",
  fcf: "free_cash_flow",
  ebitda: "adjusted_ebitda",
};

function formatSeriesValue(
  value: string,
  unit: string | null | undefined,
  indexed: boolean,
  transformUnit: string,
  context: NumberContext = "table",
) {
  if (indexed) return `${value} ${transformUnit}`;
  const formatted = displayNumber(plainDecimal(value), unit, context);
  return unit || formatted !== value ? formatted : writtenUnit(value, unit);
}

function formatPairedDelta(
  rawDelta: string | null,
  unit: string | null | undefined,
  indexed: boolean,
  transformUnit: string,
) {
  if (rawDelta == null) return "–";
  const decDelta = !indexed ? readDecimal(rawDelta) : null;
  const trimmedUnit = unit?.trim() ?? "";
  const pctUnit = /^(?:%|percent|percentage)$/i.test(trimmedUnit);
  const shift = !indexed && fractionUnit(trimmedUnit) ? 4 : pctUnit ? 2 : 0;
  const scaled = decDelta && shift ? decimalText(decDelta.n, decDelta.places - shift) : rawDelta;
  const signed = scaled.startsWith("-") || scaled === "0" ? scaled : `+${scaled}`;
  return indexed
    ? `${signed.replace(/^-/, "–")} ${transformUnit}`
    : displayNumber(signed, shift ? "bps" : unit, "inline");
}

type PairedRow = {
  key: string;
  name: string;
  startValue: string;
  endValue: string;
  deltaDisplay: string;
  sign: -1 | 0 | 1;
  tone: "better" | "worse" | "flat" | "none";
  traceId?: string;
};

function PairedDeltaCard({
  caption,
  startLabel,
  endLabel,
  rows,
  onTrace,
}: {
  caption: string;
  startLabel: string;
  endLabel: string;
  rows: PairedRow[];
  onTrace: (id: string) => void;
}) {
  return (
    <section
      data-testid="paired-delta-card"
      aria-label={`${caption} paired period comparison`}
      className="grid gap-3 rounded-ds-md border border-border-hairline bg-surface-card p-4"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h4 className="m-0 text-small font-medium text-text-primary">{caption}</h4>
        {rows.some((item) => item.deltaDisplay !== "–") && (
          <span className="cs-cov-computed">computed</span>
        )}
      </div>
      <div className="grid gap-2">
        {rows.map((item) => {
          const deltaLabel =
            item.deltaDisplay === "–"
              ? `${startLabel} to ${endLabel}: change unavailable`
              : `${startLabel} to ${endLabel}: ${item.deltaDisplay}${item.tone === "better" || item.tone === "worse" ? `, ${item.tone}` : ""}`;
          return (
            <div
              key={item.key}
              className="flex flex-wrap items-center justify-between gap-3 rounded-ds-sm border border-border-hairline bg-surface-subtle/50 px-3 py-2"
            >
              <span className="text-small font-medium text-text-primary">{item.name}</span>
              <div className="flex flex-wrap items-center gap-2 text-small text-text-primary tabular-nums">
                <span className="text-caption text-text-small-strong">{startLabel}</span>
                <span className="font-medium">{item.startValue}</span>
                <span aria-hidden="true" className="text-caption text-text-small-strong">
                  →
                </span>
                <span className="text-caption text-text-small-strong">{endLabel}</span>
                <span className="font-medium">{item.endValue}</span>
                <DeltaBadge
                  text={item.deltaDisplay}
                  sign={item.sign}
                  tone={item.tone}
                  label={deltaLabel}
                />
                {item.traceId && (
                  <Button
                    color="link-gray"
                    size="sm"
                    onPress={() => {
                      if (item.traceId) onTrace(item.traceId);
                    }}
                  >
                    Trace
                  </Button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

const id = (line: { entity: string; metric: string }) => JSON.stringify([line.entity, line.metric]);

export function OverlaidTrendsView(p: Props) {
  const { snapshotRevision, cohortRevision, getRevision, reloadRevision } = p;
  const [template, setTemplate] = useState("Leverage Path");
  const [custom, setMetrics] = useState<string[]>();
  const [periodKind, setPeriodKind] = useState("");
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
      if ((periodKind && !key.startsWith(periodKind + ":")) || forecastPoint(key)) continue;
      const band = trendCohort(rows, metric, key, anchorPeriod, percent);
      const compatible = indexed || !raw.size || raw.has(band?.unit ?? null);
      if (band?.count && compatible) cohorts.set(key, band);
    }
    return { metric, cohorts };
  });
  const bandPeriods = summary.flatMap(({ cohorts }) => [...cohorts.keys()]);
  const rawDomain = [...new Set(periods.concat(bandPeriods))].sort(comparePeriods);
  const domain = rawDomain.filter((period) => {
    if (periodKind !== "" || period.startsWith("FY:")) return true;
    const i = periods.indexOf(period);
    const hasPoint = i >= 0 && series.some((line) => line.transformedValues[i] != null);
    const hasCohort = summary.some(({ cohorts }) => Boolean(cohorts.get(period)?.bucket));
    return hasPoint || hasCohort;
  });
  const domainSet = new Set(domain);
  const offsets = domain.map((key) => periods.indexOf(key));
  const transformUnit = percent ? "%" : "Index";
  const renderCohort = (period: string, cohort: ReturnType<typeof trendCohort>) => {
    if (!cohort) return null;
    const { bucket, count, unit, operands } = cohort;
    const label = periodLabel(period);
    const props = { key: period, className: "mr-2" };
    if (!bucket)
      return h("span", props, `${label} · Cohort band hidden (n = ${String(count)} < 3)`);
    const amount = (value: string) =>
      indexed
        ? writtenUnit(value, transformUnit)
        : formatSeriesValue(value, unit, false, transformUnit);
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
    const includedLines = series.filter(included);
    const lines = includedLines.map((line) => {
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
    const noteItems = Array.from(cohorts, ([period, cohort]) =>
      domainSet.has(period) ? renderCohort(period, cohort) : null,
    ).filter(Boolean);
    const notes =
      noteItems.length > 0
        ? h(
            "div",
            {
              "data-cohort-notes": "",
              className:
                "mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-text-small-strong",
            },
            ...noteItems,
          )
        : null;
    const activeIndices = domain
      .map((_, index) => index)
      .filter(
        (index) =>
          lines.some((line) => line.values[index] != null) || bands.has(domain[index] ?? ""),
      );
    const hasPoints = activeIndices.length > 0;
    const buildPairedRows = (): PairedRow[] => {
      if (activeIndices.length !== 2) return [];
      const [j0 = 0, j1 = 0] = activeIndices;
      const o0 = offsets[j0] ?? -1;
      const o1 = offsets[j1] ?? -1;
      return includedLines.map((line) => {
        const v0 = o0 >= 0 ? line.transformedValues[o0] : null;
        const v1 = o1 >= 0 ? line.transformedValues[o1] : null;
        const u0 = line.units[o0];
        const u1 = line.units[o1];
        const sameUnit = indexed || (u0 ?? "") === (u1 ?? "");
        const rawDelta =
          v0 != null && v1 != null && sameUnit
            ? difference(plainDecimal(v1), plainDecimal(v0))
            : null;
        const deltaUnit = indexed ? transformUnit : (u1 ?? u0);
        const deltaDisplay = formatPairedDelta(rawDelta, deltaUnit, indexed, transformUnit);
        const sign = (rawDelta ? changeSign(rawDelta) : 0) ?? 0;
        const rowTone =
          !indexed && rawDelta != null && v0 != null && v1 != null
            ? tone(
                TONE_KEY[line.metric] ?? line.metric,
                rawDelta,
                plainDecimal(v1),
                plainDecimal(v0),
              )
            : "none";
        return {
          key: id(line),
          name: names.get(line.entity) ?? "",
          startValue:
            v0 == null ? "–" : formatSeriesValue(v0, u0, indexed, transformUnit, "inline"),
          endValue: v1 == null ? "–" : formatSeriesValue(v1, u1, indexed, transformUnit, "inline"),
          deltaDisplay,
          sign,
          tone: rowTone,
          traceId: line.traceId,
        };
      });
    };
    const pairedRows = activeIndices.length === 2 && !combo && !mixed ? buildPairedRows() : [];
    const primaryUnit = (indexed ? undefined : [...units(keys[0] ?? "")][0]) ?? undefined;
    const secondaryUnit =
      (combo && !indexed ? [...units(keys[1] ?? "")][0] : undefined) ?? undefined;
    const chart =
      mixed && !indexed
        ? h("p", null, caption + " · Mixed units. See Data Table.")
        : !hasPoints
          ? h(
              "p",
              { className: "text-small text-text-small-strong" },
              caption + " · No observations for this selection.",
            )
          : pairedRows.length > 0
            ? h(PairedDeltaCard, {
                caption,
                startLabel: periodLabel(domain[activeIndices[0] ?? 0] ?? ""),
                endLabel: periodLabel(domain[activeIndices[1] ?? 0] ?? ""),
                rows: pairedRows,
                onTrace: (traceId: string) => {
                  setTrace({ traceId, snapshotRevision: cohortRevision });
                },
              })
            : h(TrendPlot, {
                caption,
                periods: domain,
                lines,
                bands,
                showForecast,
                precision: indexed ? (percent ? 2 : 1) : undefined,
                leftUnit: primaryUnit,
                rightUnit: secondaryUnit,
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
      return [formatSeriesValue(value, line.units[i], false, transformUnit), line.origins[i]]
        .filter(Boolean)
        .join(" · ");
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
  const issuerControl = combo
    ? single("Issuer", entities[0] ?? "", [...names], (v) => {
        setPicked(v ? [v] : []);
      })
    : h(MultiSelectPicker, {
        key: "issuers",
        label: "Issuers",
        value: entities,
        options: [...names],
        onChange: setPicked,
      });
  const inputs = [
    single("Chart template", template, choices(Object.keys(PRESETS)), choose),
    issuerControl,
    !combo &&
      h(MultiSelectPicker, {
        key: "metrics",
        label: "Metrics",
        value: metrics,
        options: Object.entries(labels),
        onChange: pickMetrics,
      }),
    single(
      "Period kind",
      periodKind,
      [
        ["", "All (FY + Latest)"],
        ["FY", "FY"],
        ["FQ", "FQ"],
        ["9M", "9M"],
        ["LTM", "LTM"],
      ],
      selectPeriod,
    ),
    single("Transform", transform, transforms, setTransform),
    indexed && single("Anchor period", anchor, [["", "Auto"], ...anchors], setAnchor),
    h(
      "label",
      { className: "flex items-center gap-2 text-small text-text-small-strong" },
      clipInput,
      "P5–P95 display clip",
    ),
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
  const detail = data && trace?.snapshotRevision === cohortRevision ? trace : null;
  const { snapshot: shownTrace, clear: clearTrace } = useDrawerSnapshot(detail);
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
        {shownTrace && (
          <TraceDrawer
            {...shownTrace}
            key={`${shownTrace.snapshotRevision}:${shownTrace.traceId}`}
            peers={p.rows}
            isOpen={detail !== null}
            onClose={close}
            onDismissed={clearTrace}
            issuerInHeading
          />
        )}
      </section>
    </div>
  );
}
