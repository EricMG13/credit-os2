import { ChevronDown, Sliders04 } from "@untitledui/icons";
import { createElement as h, useEffect, useEffectEvent, useId, useRef, useState } from "react";
import { Alert } from "@/components/alert/Alert";
import { useDrawerSnapshot } from "@/components/application/slideout-menus/slideout-menu";
import { Button } from "@/components/base/buttons/button";
import { RemovableChips, type RemovableChipItem } from "@/components/kit/Chip";
import { DeltaBadge, type DeltaTone } from "@/components/kit/DeltaBadge";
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
    <div className="grid gap-1.5">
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
const ARROW = <span aria-hidden="true" className="text-caption text-text-small-strong">→</span>;
const MODES = [
  { key: "chart", label: "Chart" },
  { key: "table", label: "Data Table" },
];

function formatSummaryDelta(rawDelta: string | null, unit: string | null | undefined, tx: string) {
  if (rawDelta == null) return "–";
  const signVal = (s: string) => (s.startsWith("-") || s === "0" ? s : `+${s}`);
  if (tx === "pct_change") return formatPercentChange(rawDelta, "inline");
  if (tx === "indexed_100" || tx === "indexed") {
    return displayNumber(signVal(rawDelta), "Index", "inline");
  }
  const decDelta = readDecimal(rawDelta);
  const u = unit?.trim() ?? "";
  const shift = fractionUnit(u) ? 4 : /^(?:%|percent|percentage)$/i.test(u) ? 2 : 0;
  const scaled = decDelta && shift ? decimalText(decDelta.n, decDelta.places - shift) : rawDelta;
  return displayNumber(signVal(scaled), shift ? "bps" : unit, "inline");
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
  const allPeriods = [...new Set([...domain, ...periods, ...(anchorPeriod ? [anchorPeriod] : [])])];
  const renderCohort = (period: string, cohort: ReturnType<typeof trendCohort>) => {
    if (!cohort) return null;
    const { bucket, count, unit, operands } = cohort;
    const label = compactPeriodLabel(period, allPeriods);
    if (!bucket) {
      return h("span", { key: period }, `${label} · Cohort band hidden (n = ${String(count)} < 3)`);
    }
    const fmt = (value: string) => formatTrendValue(value, unit, transform, "table");
    const vals =
      `Median ${fmt(bucket.median)} · Q1 ${fmt(bucket.q1)} · ` +
      `Q3 ${fmt(bucket.q3)} · n = ${String(count)}`;
    return h(
      "span",
      { key: period, className: "inline-flex items-center gap-1.5" },
      table ? vals : label,
      traceButton(period, `Trace ${label}`, operands),
    );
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
        units: offsets.map((i) => line.units[i] ?? null),
      };
    });
    const buckets = [...cohorts].flatMap(([p, c]) => (c.bucket ? [[p, c.bucket] as const] : []));
    const bands = new Map(buckets);
    const bandUnit = [...cohorts.values()].find((c) => c.unit)?.unit ?? null;
    const noteItems = Array.from(cohorts, ([period, cohort]) =>
      domainSet.has(period) ? renderCohort(period, cohort) : null,
    ).filter(Boolean);
    const notes = noteItems.length > 0 && (
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border-hairline pt-2.5 text-caption text-text-small-strong">
        {noteItems}
      </div>
    );
    const activeIndices = domain
      .map((_, index) => index)
      .filter(
        (index) =>
          lines.some((line) => line.values[index] != null) || bands.has(domain[index] ?? ""),
      );
    const lineIndices = activeIndices.filter((i) => lines.some((line) => line.values[i] != null));
    const hasPoints = activeIndices.length > 0;
    const singlePoint = lineIndices.length === 1;
    const summaryList = (() => {
      if (lineIndices.length === 0 || (mixed && !indexed)) return null;
      const [j0, j1] = [lineIndices[0] ?? 0, lineIndices.at(-1) ?? 0];
      const [o0, o1] = [offsets[j0] ?? -1, offsets[j1] ?? -1];
      const startLabel = compactPeriodLabel(domain[j0] ?? "", allPeriods);
      const endLabel = compactPeriodLabel(domain[j1] ?? "", allPeriods);
      const pt = (p: string, val: string) => (
        <span className="inline-flex items-baseline gap-1.5">
          <span className="text-caption text-text-small-strong">{p}</span>
          <span className="font-medium">{val}</span>
        </span>
      );
      const rows = includedLines.map((line, i) => {
        const v0 = line.transformedValues[o0] ?? null;
        const v1 = line.transformedValues[o1] ?? null;
        const [u0, u1] = [line.units[o0], line.units[o1]];
        const ok = !singlePoint && v0 != null && v1 != null;
        const rawDelta =
          ok && (indexed || (u0 ?? "") === (u1 ?? ""))
            ? difference(plainDecimal(v1), plainDecimal(v0))
            : null;
        const deltaUnit = indexed ? transformUnit : (u1 ?? u0);
        const deltaDisplay = formatSummaryDelta(rawDelta, deltaUnit, transform);
        const sign = (rawDelta ? changeSign(rawDelta) : 0) ?? 0;
        const [r0, r1] = [line.rawValues[o0] ?? v0, line.rawValues[o1] ?? v1];
        const metricKey = TONE_KEY[line.metric] ?? line.metric;
        const p0 = r0 != null ? plainDecimal(r0) : null;
        const p1 = r1 != null ? plainDecimal(r1) : null;
        const rowTone: DeltaTone =
          rawDelta != null && p0 != null && p1 != null
            ? tone(metricKey, difference(p1, p0), p1, p0)
            : "none";
        const dropZero = ok && percent && readDecimal(plainDecimal(v0))?.n === 0n;
        const startVal = v0 == null ? "–" : formatTrendValue(v0, u0, transform, "inline");
        const endVal = v1 == null ? "–" : formatTrendValue(v1, u1, transform, "inline");
        const name = (combo ? labels[line.metric] : names.get(line.entity)) ?? "";
        const toneText = rowTone === "better" || rowTone === "worse" ? `, ${rowTone}` : "";
        const tail = deltaDisplay === "–" ? "change unavailable" : deltaDisplay + toneText;
        const deltaLabel = `${startLabel} to ${endLabel}: ${tail}`;
        const bars = combo && line.metric === "revenue";
        const swProps = { index: i, series: id(line), bars, showForecast, compact: true };
        return (
          <li
            key={id(line)}
            className="flex flex-wrap items-center justify-between gap-3 py-2 text-small text-text-primary tabular-nums"
          >
            <span className="flex min-w-0 items-center gap-2">
              <SeriesSwatch {...swProps} />
              <span className="truncate font-medium">{name}</span>
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {!dropZero && pt(startLabel, startVal)}
              {!singlePoint && !dropZero && ARROW}
              {!singlePoint && pt(endLabel, endVal)}
              {!singlePoint && (
                <DeltaBadge text={deltaDisplay} sign={sign} tone={rowTone} label={deltaLabel} />
              )}
              {line.traceId && traceButton(line.traceId, `Trace ${name}`)}
            </div>
          </li>
        );
      });
      return (
        <ul
          aria-label={summary.length > 1 ? `${caption} series summary` : "Series summary"}
          className="divide-y divide-border-hairline border-t border-border-hairline"
        >
          {rows}
        </ul>
      );
    })();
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
          : h(TrendPlot, {
              caption,
              periods: domain,
              lines,
              bands,
              showForecast,
              transform,
              precision: indexed && !percent ? 1 : undefined,
              leftUnit: primaryUnit,
              rightUnit: secondaryUnit,
              bandUnit,
            });
    const mixedNote =
      indexed && mixed && !series.some((line) => included(line) && line.note)
        ? h("p", null, "Mixed units. Each indexed line uses its own reporting unit.")
        : null;
    const cardProps = { key: metric, className: "grid min-w-0 gap-3" };
    return h("div", cardProps, mixedNote, chart, summaryList, notes);
  };
  const pCols = domain.map((p) => compactPeriodLabel(p, allPeriods));
  const cols = ["Issuer", "Metric", ...pCols, "Trace"];
  const head = cols.map((key, i) => h("th", { key: `${key}-${String(i)}`, scope: "col" }, key));
  const row = (key: string, name: string | undefined, values: React.ReactNode[]) => {
    const cells = values.map((v, i) => h("td", { key: i }, v));
    return h("tr", { key }, h("th", { scope: "row" }, name), cells);
  };
  const cells = series.map((line) => {
    const values = offsets.map((i) => {
      const value = line.transformedValues[i];
      if (value == null) return "–";
      if (indexed) return formatTrendValue(value, transformUnit, transform, "table");
      const origin = line.origins[i] && line.origins[i] !== "computed" ? line.origins[i] : null;
      return [formatTrendValue(value, line.units[i], "raw", "table"), origin]
        .filter(Boolean)
        .join(" · ");
    });
    const who = names.get(line.entity);
    const what = labels[line.metric] ?? line.metric;
    const trace = line.traceId && traceButton(line.traceId, `Trace ${who ?? line.entity} ${what}`);
    return row(id(line), who, [what, ...values, trace]);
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
  const anchors: Options = Array.from(dates, (p) => [p, compactPeriodLabel(p, allPeriods)]);
  const flipClip = setClip.bind(null, !clip);
  const clipInput = h("input", {
    type: "checkbox",
    checked: clip,
    onChange: flipClip,
    className: `size-4 accent-[var(--color-action)] ${focusRing}`,
  });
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
  const region: React.HTMLAttributes<HTMLDivElement> = scrollRegion(true, regionName);
  const scroll = {
    ...region,
    className: table ? "cs-cov-table-wrap grid gap-4" : "grid min-w-0 gap-6",
  };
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
  const anchorSub = anchorPeriod
    ? `Base: ${compactPeriodLabel(anchorPeriod, allPeriods)} = ${percent ? "0.0%" : "100"}`
    : null;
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
    <div className="@container grid grid-cols-12 items-start gap-4 tabular-nums">
      {controls && (
        <div className={`${grid} @4xl:col-span-3`}>
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-small font-semibold text-text-primary">Controls</h3>
            {toggleBtn}
          </div>
          {h("fieldset", rails, ...inputs)}
        </div>
      )}
      <section className={`${grid} ${controls ? "@4xl:col-span-9" : ""}`}>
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
            <Segmented
              label="Chart presentation"
              segments={MODES}
              current={table ? "table" : "chart"}
              onSelect={(next) => {
                setTable(next === "table");
              }}
            />
          </div>
        </header>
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
        {seriesNotes}
        {data && h("div", scroll, table ? exact : summary.map(plot))}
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
