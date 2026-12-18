import { ChevronDown, Sliders04 } from "@untitledui/icons";
import { createElement as h, useEffect, useEffectEvent, useId, useRef, useState } from "react";
import { Alert } from "@/components/alert/Alert";
import { useDrawerSnapshot } from "@/components/application/slideout-menus/slideout-menu";
import { Button } from "@/components/base/buttons/button";
import { RemovableChips, type RemovableChipItem } from "@/components/kit/Chip";
import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { Segmented } from "@/components/kit/Segmented";
import { TraceButton } from "@/pages/library/parts/TraceControl";
import { decimalText, readDecimal } from "@/utils/decimalText";
import { displayNumber, fractionUnit } from "@/utils/displayNumber";
import { serviceText } from "../api";
import { difference } from "../coverage/coverageMath";
import { unitLabel } from "../moneyUnits";
import { plainDecimal } from "../report/forecastDrivers";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { changeSign, tone } from "../signal";
import { errorText } from "../useResource";
import { TraceDrawer } from "./IssuerInspector";
import { RV_OPTIONS, RvHistoryPanel } from "./RvHistoryPanel";
import { SeriesSwatch, TrendPlot } from "./TrendPlot";
import {
  compactPeriodLabel,
  comparePeriods,
  datedRatios,
  forecastPoint,
  formatPercentChange,
  formatTrendValue,
  missingForecast,
  seriesDecimal,
  trendCohort,
} from "./trendsHelpers";
import { isEligibleRun, seriesWithRevisionRecovery } from "./workbenchApi";
import type { LocalTrace, QueryRow, SeriesRequest, TraceOperand } from "./workbenchTypes";

const DEFAULT_TEMPLATE = "Leverage Path";
const COMBO = "Revenue Bars + Margin Line";
const FORECAST = "Trailing vs Forecast Leverage";
const PRESETS: Record<string, string[]> = {
  [DEFAULT_TEMPLATE]: ["net_debt_to_ebitda"],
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
const focusRing = "outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2";
const field = [
  "min-h-8 rounded-ds-sm border border-border-control bg-surface-card px-2 text-small",
  "text-text-primary",
  focusRing,
].join(" ");
type Options = [string, string][];
const choices = (items: string[]): Options => items.map((key) => [key, key]);
const single = (label: string, value: string, options: Options, set: (v: string) => void) => {
  const onChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    set(e.target.value);
  };
  const items = options.map(([key, text]) => h("option", { key, value: key }, text));
  return h(
    "label",
    { className: "grid grid-cols-1 gap-1 text-small text-text-small-strong" },
    label,
    h("select", { className: field, value, onChange }, items),
  );
};

function MultiSelectPicker({
  label,
  value,
  options,
  onChange,
  showChips = false,
  allowClear = false,
  max,
}: {
  label: string;
  value: string[];
  options: Options;
  onChange: (next: string[]) => void;
  showChips?: boolean;
  allowClear?: boolean;
  max?: number;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const focusFirstRef = useRef(false);
  const labelId = useId();
  const panelId = useId();
  const close = () => {
    setOpen(false);
    setQuery("");
  };
  const onBlur = ({ currentTarget, relatedTarget }: React.FocusEvent<HTMLDivElement>) => {
    if (open && relatedTarget instanceof Node && !currentTarget.contains(relatedTarget)) close();
  };
  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!(event.target instanceof Node && rootRef.current?.contains(event.target))) close();
    };
    const onDocKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      close();
      triggerRef.current?.focus();
    };
    const onPanelKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      const panel = panelRef.current;
      if (!panel) return;
      const inputs = Array.from(
        panel.querySelectorAll<HTMLInputElement>('input[type="checkbox"]:not(:disabled)'),
      );
      if (!inputs.length) return;
      event.preventDefault();
      const active = document.activeElement;
      const current = active instanceof HTMLInputElement ? inputs.indexOf(active) : -1;
      const delta = event.key === "ArrowDown" ? 1 : -1;
      const fb = delta > 0 ? 0 : inputs.length - 1;
      const next = current < 0 ? fb : (current + delta + inputs.length) % inputs.length;
      inputs[next]?.focus();
    };
    const panel = panelRef.current;
    if (focusFirstRef.current && panel) {
      focusFirstRef.current = false;
      panel.querySelector<HTMLInputElement>('input[type="checkbox"]:not(:disabled)')?.focus();
    }
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onDocKeyDown);
    panel?.addEventListener("keydown", onPanelKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onDocKeyDown);
      panel?.removeEventListener("keydown", onPanelKeyDown);
    };
  }, [open]);

  const atCap = max !== undefined && value.length >= max;
  const toggleOption = (key: string) => {
    if (value.includes(key)) {
      onChange(value.filter((item) => item !== key));
      return;
    }
    if (atCap) return;
    const next = options.map(([k]) => k).filter((k) => value.includes(k) || k === key);
    onChange(max !== undefined ? next.slice(0, max) : next);
  };

  const trimmed = query.trim().toLowerCase();
  const filtered = trimmed
    ? options.filter(([, text]) => text.toLowerCase().includes(trimmed))
    : options;
  const selOpts = options.filter(([key]) => value.includes(key));
  const selectedLabels = selOpts.map(([, text]) => text);
  const summary =
    selectedLabels.length === 0
      ? "None selected"
      : selectedLabels.length <= 2
        ? selectedLabels.join(", ")
        : `${String(selectedLabels.length)} of ${String(options.length)} selected`;
  const triggerText = showChips
    ? selectedLabels.length
      ? `${String(selectedLabels.length)} selected`
      : `Select ${label.toLowerCase()}`
    : summary;
  const chipItems: RemovableChipItem[] = showChips
    ? selOpts.map(([key, text]) => ({
        key,
        label: text,
        onRemove: () => {
          onChange(value.filter((item) => item !== key));
        },
      }))
    : [];
  const selectAll = () => {
    const picks = filtered.map(([k]) => k).filter((k) => !value.includes(k));
    const combined = value.concat(picks);
    const keep = new Set(max !== undefined ? combined.slice(0, max) : combined);
    onChange(options.map(([k]) => k).filter((k) => keep.has(k)));
  };
  const actCls =
    "inline-flex min-h-8 min-w-8 cursor-pointer items-center justify-center rounded-ds-xs px-2 font-medium hover:bg-surface-subtle disabled:cursor-not-allowed disabled:text-text-disabled outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2";
  const capNote = max !== undefined ? ` (max ${String(max)})` : "";
  return (
    <div className="grid grid-cols-1 gap-1.5">
      <span id={labelId} className="text-small text-text-small-strong">
        {label}
      </span>
      <div ref={rootRef} className="relative" onBlur={onBlur}>
        <button
          ref={triggerRef}
          type="button"
          aria-expanded={open}
          aria-controls={panelId}
          aria-label={`${label}: ${summary}`}
          className="inline-flex min-h-8 w-fit max-w-full cursor-pointer items-center justify-between gap-2 rounded-ds-sm border border-border-control bg-surface-card px-2.5 text-left text-small text-text-primary outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2"
          onClick={() => {
            if (open) close();
            else setOpen(true);
          }}
          onKeyDown={(event) => {
            if (event.key !== "ArrowDown") return;
            event.preventDefault();
            if (open) {
              panelRef.current
                ?.querySelector<HTMLInputElement>('input[type="checkbox"]:not(:disabled)')
                ?.focus();
            } else {
              focusFirstRef.current = true;
              setOpen(true);
            }
          }}
        >
          <span className="truncate" title={triggerText}>
            {triggerText}
          </span>
          <ChevronDown
            aria-hidden="true"
            className={
              open
                ? "size-4 shrink-0 rotate-180 text-text-secondary transition-transform duration-150"
                : "size-4 shrink-0 text-text-secondary transition-transform duration-150"
            }
          />
        </button>
        {open && (
          <div
            ref={panelRef}
            id={panelId}
            role="group"
            aria-labelledby={labelId}
            className="absolute top-full left-0 z-40 mt-1 grid w-[300px] min-w-[280px] max-w-[340px] gap-2 rounded-ds-md border border-border-subtle bg-surface-card p-2.5 shadow-2"
          >
            <input
              ref={searchRef}
              type="search"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
              }}
              placeholder={`Search ${label.toLowerCase()}`}
              aria-label={`Search ${label}`}
              className={`${field} w-full px-2.5 placeholder:text-text-small-strong`}
            />
            <div className="flex items-center justify-between gap-2 border-b border-border-hairline pb-1.5 text-caption">
              <span className="text-text-small-strong tabular-nums">
                {`${String(value.length)} of ${String(options.length)}${capNote}`}
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={atCap}
                  className={`${actCls} text-text-link`}
                  onClick={selectAll}
                >
                  Select all
                </button>
                {allowClear && (
                  <button
                    type="button"
                    disabled={value.length === 0}
                    className={`${actCls} text-text-small-strong`}
                    onClick={() => {
                      searchRef.current?.focus();
                      onChange([]);
                    }}
                  >
                    Clear
                  </button>
                )}
              </div>
            </div>
            <div className="grid max-h-56 gap-0.5 overflow-y-auto">
              {!filtered.length && (
                <p className="px-2 py-2 text-caption text-text-small-strong">
                  {`No matching ${label.toLowerCase()}.`}
                </p>
              )}
              {filtered.map(([key, text]) => {
                const checked = value.includes(key);
                return (
                  <label
                    key={key}
                    className="flex min-h-8 cursor-pointer items-center gap-2 rounded-ds-sm px-2 py-1 text-small text-text-primary hover:bg-surface-subtle has-[:disabled]:cursor-not-allowed has-[:disabled]:text-text-disabled"
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={!checked && atCap}
                      onChange={() => {
                        toggleOption(key);
                      }}
                      className={`size-4 accent-[var(--color-action)] ${focusRing}`}
                    />
                    <span className="truncate" title={text}>
                      {text}
                    </span>
                  </label>
                );
              })}
            </div>
          </div>
        )}
      </div>
      {showChips && (
        <RemovableChips
          label={`Selected ${label}`}
          items={chipItems}
          focusFallback={() => triggerRef.current}
          className={(has) => (has ? "gap-1.5" : "pointer-events-none -mt-1.5 h-0 overflow-hidden")}
        />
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
const CAPTION_CLASS = "text-caption text-text-small-strong";
const ARROW = h("span", { "aria-hidden": "true", className: CAPTION_CLASS }, "→");
const MODES = [
  { key: "chart", label: "Figure" },
  { key: "table", label: "Table" },
];

function formatSummaryDelta(rawDelta: string | null, unit?: string | null) {
  if (rawDelta == null) return "–";
  const decDelta = readDecimal(rawDelta);
  const trimmedUnit = unit?.trim() ?? "";
  const pctUnit = /^(?:%|percent|percentage)$/i.test(trimmedUnit);
  const shift = fractionUnit(trimmedUnit) ? 4 : pctUnit ? 2 : 0;
  const scaled = decDelta && shift ? decimalText(decDelta.n, decDelta.places - shift) : rawDelta;
  const signed = scaled.startsWith("-") || scaled === "0" ? scaled : `+${scaled}`;
  const value = unit === "Index" && !signed.includes(".") ? `${signed}.0` : signed;
  return displayNumber(value, shift ? "bps" : unit, "inline");
}

const id = (line: { entity: string; metric: string }) => JSON.stringify([line.entity, line.metric]);

export function OverlaidTrendsView(p: Props) {
  const { snapshotRevision, cohortRevision, getRevision, reloadRevision } = p;
  const [template, setTemplate] = useState(DEFAULT_TEMPLATE);
  const [custom, setMetrics] = useState<string[]>();
  const [periodKind, setPeriodKind] = useState("");
  const [controls, setControls] = useState(true);
  const [picked, setPicked] = useState<string[]>();
  const [transform, setTransform] = useState("raw");
  const [anchor, setAnchor] = useState("");
  const [clip, setClip] = useState(false);
  const [showForecast, setShowForecast] = useState(false);
  const [rvOverlay, setRvOverlay] = useState("None");
  const [current, setMode] = useState("chart");
  const table = current === "table";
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
  const traceButton = (traceId: string, label: string, cohort?: TraceOperand[]) => {
    const localTrace = cohort && {
      formula: "Cohort median and interquartile range · computed",
      operands: cohort,
    };
    const open = setTrace.bind(null, { traceId, snapshotRevision: cohortRevision, localTrace });
    return <TraceButton label={label} open={open} />;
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
      const compatible = table || indexed || !raw.size || raw.has(band?.unit ?? null);
      if (band?.count && compatible) cohorts.set(key, band);
    }
    return { metric, cohorts };
  });
  const bandPeriods = summary.flatMap(({ cohorts }) => [...cohorts.keys()]);
  const rawDomain = [...new Set(periods.concat(bandPeriods))].sort(comparePeriods);
  const active = rawDomain.map((period) => {
    const i = periods.indexOf(period);
    const hasPoint = i >= 0 && series.some((line) => line.transformedValues[i] != null);
    const hasCohort = summary.some(({ cohorts }) => Boolean(cohorts.get(period)?.bucket));
    return hasPoint || hasCohort;
  });
  const [firstActive, lastActive] = [active.indexOf(true), active.lastIndexOf(true)];
  const domain = rawDomain.filter(
    (key, i) => (i >= firstActive && i <= lastActive) || periodKind !== "" || key.startsWith("FY:"),
  );
  const offsets = domain.map((key) => periods.indexOf(key));
  const transformUnit = percent ? "%" : "Index";
  const allPeriods = rawDomain.concat(anchorPeriod ?? []);
  const periodLabel = (p: string) => compactPeriodLabel(p, allPeriods);
  const renderCohort = (period: string, cohort: ReturnType<typeof trendCohort>) => {
    if (!cohort) return null;
    const { bucket, count, unit, operands } = cohort;
    const label = periodLabel(period);
    if (!bucket)
      return h("span", { key: period }, `${label} · Cohort band hidden (n = ${String(count)} < 3)`);
    const fmt = (value: string) => formatTrendValue(value, unit, transform, "table");
    const stats = [
      `Median ${fmt(bucket.median)}`,
      `Q1 ${fmt(bucket.q1)}`,
      `Q3 ${fmt(bucket.q3)}`,
      `n = ${String(count)}`,
    ].flatMap((text, i) => [i ? " · " : "", h("span", { key: text }, text)]);
    const props = { key: period, className: "inline-flex items-center gap-1.5" };
    return h("span", props, table ? stats : label, traceButton(period, `Trace ${label}`, operands));
  };
  const plot = ({ metric, cohorts }: (typeof summary)[number]) => {
    const keys = combo ? metrics : [metric];
    const title = (key: string) => {
      const unit = indexed ? transformUnit : unitLabel([...units(key)][0] ?? "");
      return [labels[key], unit].filter(Boolean).join(" · ");
    };
    const caption = keys.map(title).join(" | ");
    const mixedSeries = keys.some((key) => units(key).size > 1);
    const included = (line: (typeof series)[number]) =>
      keys.includes(line.metric) && !line.excludedFromTransform;
    const includedLines = series.filter(included);
    const identity = (line: (typeof series)[number]) => ({
      key: id(line),
      name: (combo ? labels[line.metric] : names.get(line.entity)) ?? "",
      bars: combo && line.metric === "revenue",
    });
    const onDomain = (values: (string | null)[]) => offsets.map((i) => values[i] ?? null);
    const lines = includedLines.map((line) => ({
      ...identity(line),
      values: onDomain(clip ? line.displayValues : line.transformedValues),
      exactValues: onDomain(line.transformedValues),
      units: onDomain(line.units),
    }));
    const buckets = [...cohorts].flatMap(([p, c]) => (c.bucket ? [[p, c.bucket] as const] : []));
    const bands = new Map(buckets);
    const bandUnits = [...cohorts.values()].flatMap((c) => (c.bucket ? [c.unit] : []));
    const [bandUnit] = bandUnits;
    // Without revenue bars, TrendPlot puts the margin line and bands on the left axis.
    const marginUnits =
      combo && !lines.some((line) => line.bars) ? [...units("ebitda_margin")] : [];
    const mixed = !indexed && (mixedSeries || new Set([...bandUnits, ...marginUnits]).size > 1);
    const noteItems = domain.map((p) => renderCohort(p, cohorts.get(p))).filter(Boolean);
    const notes =
      noteItems.length > 0
        ? h(
            "div",
            {
              className:
                "flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border-hairline pt-2.5 text-caption text-text-small-strong",
            },
            ...noteItems,
          )
        : null;
    const lineIndices = offsets.filter((_, i) => lines.some((l) => l.exactValues[i] != null));
    const hasPoints = lineIndices.length > 0 || bands.size > 0;
    const pt = (label: string, val: string | null | undefined, unit?: string | null) => {
      const date = h("span", { className: CAPTION_CLASS }, label);
      const value = val == null ? "–" : formatTrendValue(val, unit, transform, "inline");
      const figure = h("span", { className: "font-medium" }, value);
      return h("span", { className: "inline-flex items-baseline gap-1.5" }, date, figure);
    };
    const summaryRow = (line: (typeof series)[number], i: number) => {
      const observed = lineIndices.filter((j) => line.transformedValues[j] != null);
      const ends = observed.length ? observed : lineIndices;
      const singlePoint = ends.length === 1;
      const [o0, o1] = [ends[0] ?? -1, ends.at(-1) ?? -1];
      const [v0, v1] = [o0, o1].map((j) => line.transformedValues[j]);
      const [u0, u1] = [o0, o1].map((j) => line.units[j]);
      const p0 = plainDecimal((indexed ? line.rawValues[o0] : v0) ?? "");
      const p1 = plainDecimal((indexed ? line.rawValues[o1] : v1) ?? "");
      const move = indexed || (u0 ?? "") === (u1 ?? "") ? difference(p1, p0) : null;
      const ok = !singlePoint && v0 != null && v1 != null;
      const plotted = ok && percent;
      const baseRaw = plotted ? line.rawValues[periods.indexOf(anchorPeriod ?? "")] : undefined;
      const pFrom = plotted ? plainDecimal(baseRaw ?? "") : p0;
      const delta =
        indexed && !percent && ok ? difference(plainDecimal(v1), plainDecimal(v0)) : move;
      const rawDelta = plotted ? v1 : ok ? delta : null;
      const deltaUnit = indexed ? transformUnit : (u1 ?? u0);
      const deltaDisplay = plotted
        ? formatPercentChange(v1)
        : formatSummaryDelta(rawDelta, deltaUnit);
      const sign: -1 | 0 | 1 =
        deltaDisplay !== "–" && rawDelta !== null ? (changeSign(rawDelta) ?? 0) : 0;
      const toneKey = TONE_KEY[line.metric] ?? line.metric;
      const rowTone = sign
        ? tone(toneKey, rawDelta, p1, pFrom)
        : deltaDisplay === "–"
          ? "none"
          : "flat";
      const toneText = rowTone === "better" || rowTone === "worse" ? `, ${rowTone}` : "";
      const tail = deltaDisplay === "–" ? "change unavailable" : deltaDisplay + toneText;
      const from = plotted && anchorPeriod ? anchorPeriod : (periods[o0] ?? "");
      const [start, end] = [periodLabel(from), periodLabel(periods[o1] ?? "")];
      const label = `${start} to ${end}: ${tail}`;
      const props = { text: deltaDisplay, sign, tone: rowTone, label };
      const { key, name, bars } = identity(line);
      const sw = h(SeriesSwatch, { index: i, series: key, bars, showForecast, compact: true });
      const who = h("span", { className: "truncate font-medium" }, name);
      const seriesName = h("span", { className: "flex min-w-0 items-center gap-2" }, sw, who);
      const badges = h(
        "div",
        { className: "flex flex-wrap items-center gap-2" },
        !plotted && pt(start, v0, u0),
        !singlePoint && !plotted && ARROW,
        !singlePoint && pt(end, v1, u1),
        !singlePoint && h(DeltaBadge, props),
        line.traceId && traceButton(line.traceId, `Trace ${name}`),
      );
      const className =
        "flex flex-wrap items-center justify-between gap-3 py-2 text-small text-text-primary tabular-nums";
      return h("li", { key, className }, seriesName, badges);
    };
    const strip = {
      "aria-label": summary.length > 1 ? `${caption} series summary` : "Series summary",
      className: "divide-y divide-border-hairline border-t border-border-hairline",
    };
    const showSummary = lineIndices.length > 0 && !mixed;
    const summaryList = showSummary && h("ul", strip, includedLines.map(summaryRow));
    const [leftUnit, rightUnit] = indexed ? [] : keys.map((key) => [...units(key)][0] ?? undefined);
    const chart = mixed
      ? h("p", null, caption + " · Mixed units. See Table.")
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
            transform,
            precision: indexed && !percent ? 1 : undefined,
            leftUnit,
            rightUnit,
            bandUnit,
          });
    const mixedNote =
      indexed && mixedSeries && !includedLines.some((line) => line.note)
        ? h("p", null, "Mixed units. Each indexed line uses its own reporting unit.")
        : null;
    const props = { key: metric, className: "grid min-w-0 gap-3" };
    const footer = (summaryList || notes) && h("footer", null, summaryList, notes);
    return h("div", props, mixedNote, chart, footer);
  };
  const columns = ["Issuer", "Metric", ...domain.map(periodLabel), "Trace"];
  const head = columns.map((key, i) => h("th", { key: i, scope: "col" }, key));
  const row = (
    key: string,
    name: string | undefined,
    measure: string | undefined,
    values: React.ReactNode[],
  ) => {
    const cells = values.map((v, i) => h("td", { key: i }, v));
    const heads = [name, measure].map((text, i) => h("th", { key: i, scope: "row" }, text));
    return h("tr", { key }, heads, cells);
  };
  const cells = series.map((line) => {
    const values = offsets.map((i) => {
      const value = line.transformedValues[i];
      if (value == null) return "–";
      const origin = !indexed && line.origins[i] !== "computed" ? line.origins[i] : null;
      return [formatTrendValue(value, line.units[i], transform), origin]
        .filter(Boolean)
        .join(" · ");
    });
    const who = names.get(line.entity);
    const what = labels[line.metric] ?? line.metric;
    const trace = line.traceId && traceButton(line.traceId, `Trace ${who ?? line.entity} ${what}`);
    return row(id(line), who, what, [...values, trace]);
  });
  const cohortRows = summary.map(({ metric, cohorts }) => {
    const values = domain.map((key) => renderCohort(key, cohorts.get(key)));
    return cohorts.size > 0 && row(metric, "Cohort band", labels[metric], [...values, null]);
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
  const clipInput = h("input", {
    type: "checkbox",
    checked: clip,
    onChange: flipClip,
    className: `size-4 accent-[var(--color-action)] ${focusRing}`,
  });
  const grid = "cs-cov-card col-span-12 grid min-w-0 gap-3";
  const rails = { disabled: revisionPending, className: "grid min-w-0 grid-cols-1 gap-3" };
  const issuerControl = combo
    ? single("Issuer", entities[0] ?? "", [...names], (v) => {
        setPicked(v ? [v] : []);
      })
    : h(MultiSelectPicker, {
        key: "issuers",
        label: "Issuers",
        value: entities,
        options: [...names],
        onChange: (next: string[]) => {
          setPicked(next.slice(0, 10));
        },
        showChips: true,
        allowClear: true,
        max: 10,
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
        max: 6,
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
  const region = { role: "region", "aria-label": regionName, ...scrollRegion(table, regionName) };
  const scrollClass = table ? "cs-cov-table-wrap grid gap-4" : "grid min-w-0 gap-6";
  const retry = setAttempt.bind(null, attempt + 1);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const restoreToggleFocusRef = useRef(false);
  useEffect(() => {
    if (!restoreToggleFocusRef.current) return;
    restoreToggleFocusRef.current = false;
    toggleRef.current?.focus();
  }, [controls]);
  const onClick = () => {
    restoreToggleFocusRef.current = true;
    setControls((was) => !was);
  };
  const viewRef = useRef<HTMLDivElement>(null);
  const focusPickerRef = useRef(false);
  const pickerTrigger = 'button[aria-label^="Issuers:"]';
  useEffect(() => {
    if (!focusPickerRef.current || !controls) return;
    focusPickerRef.current = false;
    viewRef.current?.querySelector<HTMLButtonElement>(pickerTrigger)?.focus();
  }, [controls]);
  const openPicker = () => {
    if (controls) viewRef.current?.querySelector<HTMLButtonElement>(pickerTrigger)?.focus();
    else {
      focusPickerRef.current = true;
      setControls(true);
    }
  };
  const choosePrompt = (
    <div className="flex flex-wrap items-center gap-2">
      <p className="text-small text-text-small-strong">Choose issuers to plot.</p>
      <Button onPress={openPicker}>Open issuer picker</Button>
    </div>
  );
  const figure = () => (entities.length ? summary.map(plot) : choosePrompt);
  const close = setTrace.bind(null, undefined);
  const detail = data && trace?.snapshotRevision === cohortRevision ? trace : null;
  const { snapshot: shownTrace, clear: clearTrace } = useDrawerSnapshot(detail);
  const diffList = (a: readonly string[], b: readonly string[]) =>
    a.length !== b.length || a.some((v) => !b.includes(v));
  const activeCount = [
    template !== DEFAULT_TEMPLATE ||
      (custom !== undefined && diffList(custom, PRESETS[DEFAULT_TEMPLATE] ?? [])),
    picked !== undefined && diffList(entities, defaults.slice(0, combo ? 1 : 10)),
    periodKind !== "",
    transform !== "raw",
    indexed && anchor !== "",
    clip,
    showForecast !== (template === FORECAST),
    rvOverlay !== "None",
  ].filter(Boolean).length;
  const anchorSub =
    anchorPeriod && `Base: ${periodLabel(anchorPeriod)} = ${percent ? "0.0%" : "100"}`;
  const mode = { label: "Chart presentation", segments: MODES, current, onSelect: setMode };
  const toggleBtn = (
    <button
      ref={toggleRef}
      type="button"
      aria-expanded={controls}
      aria-label={controls ? "Hide controls" : "Show controls"}
      title={controls ? "Hide controls" : "Show controls"}
      className="inline-flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-ds-sm border border-border-hairline bg-surface-card text-text-secondary shadow-none transition-colors hover:bg-surface-subtle hover:text-text-primary outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2"
      onClick={onClick}
    >
      <Sliders04 aria-hidden="true" className="size-4" />
    </button>
  );
  return (
    <div ref={viewRef} className="@container grid grid-cols-12 items-start gap-4 tabular-nums">
      {controls && (
        <div className={`${grid} @4xl:col-span-3 @4xl:@max-5xl:col-span-4`}>
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-small font-semibold text-text-primary">Controls</h3>
            {toggleBtn}
          </div>
          {h("fieldset", rails, ...inputs)}
        </div>
      )}
      <section className={`${grid} ${controls ? "@4xl:col-span-9 @4xl:@max-5xl:col-span-8" : ""}`}>
        <header className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            {!controls && toggleBtn}
            {!controls && activeCount > 0 && (
              <span
                data-testid="active-controls-count"
                className="inline-flex h-6 items-center rounded-ds-xs border border-border-hairline bg-surface-subtle px-2 text-caption font-medium text-text-small-strong tabular-nums"
              >
                {`${String(activeCount)} active`}
              </span>
            )}
            {anchorSub && <p className="text-small text-text-small-strong">{anchorSub}</p>}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {clip && <span className="cs-cov-flag">P5–P95 display clip active</span>}
            {h(Segmented, mode)}
          </div>
        </header>
        {error && (
          <div role="alert" className="flex flex-wrap items-center gap-2 text-small">
            <span>{serviceText(error)}</span>
            <Button onPress={retry}>Retry</Button>
          </div>
        )}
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
        {seriesNotes}
        {data && h("div", { ...region, className: scrollClass }, table ? exact : figure())}
        {data && rvOverlay !== "None" && <RvHistoryPanel history={rvHistory} table={table} />}
        {shownTrace && (
          <TraceDrawer
            {...shownTrace}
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
