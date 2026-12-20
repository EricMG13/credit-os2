// Toggleable Cases right rail: Best/Base/Worst outcomes, memoized 1-way sensitivity Tornado,
// and temporary stress scenario presets with optional Undo-tracked Apply to Base.
import { useMemo, useState } from "react";
import { XClose } from "@untitledui/icons";
import {
  buildScenarioLens,
  SCENARIO_METRICS,
  SCENARIO_PRESETS,
  type ScenarioMetricKey,
  type ScenarioMetricMeta,
  type ScenarioPreset,
  type ScenarioPresetId,
  type TornadoBar,
  type TornadoIntensity,
} from "../engines/scenarioEngine";
import type { ModelAssumptionsState, SnapshotPayload, ViewMode } from "../types";
import { BUTTON } from "./Panel";

const METRIC_KEYS: readonly ScenarioMetricKey[] = ["netLevExit", "cumFcf", "minCash", "intCovExit"];
// A scrolling panel is a named landmark the keyboard can focus to scroll it.
const SCROLL_FOCUS = { tabIndex: 0 };

const SWING_OPTIONS: readonly { value: TornadoIntensity; label: string }[] = [
  { value: 0.5, label: "±½" },
  { value: 1, label: "±1" },
  { value: 1.5, label: "±1½" },
];

function fmtCaseValue(unit: "x" | "money", value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "–";
  const abs = Math.abs(value);
  const body =
    unit === "x"
      ? `${abs.toFixed(2)}x`
      : abs.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return value < 0 && /[1-9]/.test(body) ? `(${body})` : body;
}

// A bar's colour and, only where it is green or red, the word that says the same in text.
function barTone(
  meta: ScenarioMetricMeta,
  base: number,
  value: number,
): { color: string; word: "better" | "worse" | null } {
  if (!meta.directional || (meta.unit === "x" && (base < 0 || value < 0))) {
    return { color: value > base ? "bg-chart-1" : "bg-text-secondary", word: null };
  }
  const improves = meta.lowerIsBetter ? value < base : value > base;
  return improves
    ? { color: "bg-pastel-green-ink", word: "better" }
    : { color: "bg-pastel-red-ink", word: "worse" };
}

interface BarView {
  leftTextVal: number | null;
  rightTextVal: number | null;
  leftBarVal: number | null;
  rightBarVal: number | null;
}

function computeBarView(bar: TornadoBar, base: number | null): BarView {
  const { low, high } = bar;
  if (low !== null && high !== null) {
    const minVal = Math.min(low, high);
    const maxVal = Math.max(low, high);
    return {
      leftTextVal: minVal,
      rightTextVal: maxVal,
      leftBarVal: base !== null && minVal < base ? minVal : null,
      rightBarVal: base !== null && maxVal > base ? maxVal : null,
    };
  }
  const single = low ?? high;
  if (single === null || base === null) {
    return { leftTextVal: null, rightTextVal: null, leftBarVal: null, rightBarVal: null };
  }
  return single < base
    ? { leftTextVal: single, rightTextVal: null, leftBarVal: single, rightBarVal: null }
    : {
        leftTextVal: null,
        rightTextVal: single,
        leftBarVal: null,
        rightBarVal: single > base ? single : null,
      };
}

export function ScenarioPanel({
  model,
  kpis,
  assumptions,
  manualOverrides,
  mode,
  unitLabel,
  activePresetId,
  onSelectPreset,
  onApplyPresetToBase,
  onClose,
}: {
  model: SnapshotPayload["model"];
  kpis: SnapshotPayload["kpis"];
  assumptions: ModelAssumptionsState;
  manualOverrides: Readonly<Record<string, number>>;
  mode: ViewMode;
  unitLabel?: string;
  activePresetId: ScenarioPresetId | null;
  onSelectPreset: (id: ScenarioPresetId | null) => void;
  onApplyPresetToBase: (preset: ScenarioPreset) => void;
  onClose: () => void;
}) {
  const [metric, setMetric] = useState<ScenarioMetricKey>("netLevExit");
  const [intensity, setIntensity] = useState<TornadoIntensity>(1);
  const readOnly = mode === "reader";

  const activePreset = useMemo(
    () => SCENARIO_PRESETS.find((preset) => preset.id === activePresetId) ?? null,
    [activePresetId],
  );

  const lens = useMemo(
    () => buildScenarioLens(model, kpis, assumptions, manualOverrides, activePreset?.deltas),
    [model, kpis, assumptions, manualOverrides, activePreset],
  );

  const tornadoAll = useMemo(
    () => (lens === null ? null : lens.computeTornado(intensity)),
    [lens, intensity],
  );

  const moneyUnit = unitLabel ?? model.unit ?? "";
  const fcfLabel = moneyUnit !== "" ? `Cum. FCF (${moneyUnit})` : "Cum. FCF";
  const tornado = tornadoAll?.forMetric(metric) ?? null;
  const metricMeta = SCENARIO_METRICS[metric];
  const baseVal = tornado?.base ?? null;
  const maxDist =
    tornado === null || baseVal === null
      ? 0
      : Math.max(
          ...tornado.bars.flatMap((bar) => [
            bar.low !== null ? Math.abs(bar.low - baseVal) : 0,
            bar.high !== null ? Math.abs(bar.high - baseVal) : 0,
          ]),
          0,
        );

  return (
    <aside
      {...SCROLL_FOCUS}
      aria-label="Scenarios & sensitivity"
      className="w-full xl:w-[420px] xl:max-h-[70vh] xl:overflow-y-auto shrink-0 space-y-3 rounded-ds-sm border border-border-container bg-surface-card p-3 snap-no-print print:hidden"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-semibold text-text-primary">Scenarios &amp; sensitivity</h2>
          <span className="rounded-ds-xs bg-pastel-amber-fill px-1.5 py-0.5 text-xs font-medium text-pastel-amber-ink">
            What-if · computed
          </span>
        </div>
        <button
          type="button"
          aria-label="Collapse Cases panel"
          className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-ds-xs text-text-secondary hover:bg-surface-subtle"
          onClick={onClose}
        >
          <XClose className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      {lens === null ? (
        <p className="text-xs text-text-secondary">
          No forecast years in this run — scenario and sensitivity projections require a forward
          model.
        </p>
      ) : (
        <>
          <section aria-label="Best Base Worst comparison" className="space-y-2">
            {lens.ebitdaBasis !== "adj_ebitda" && (
              <p className="text-xs text-text-secondary">Ratios on {lens.basisLabel}</p>
            )}
            <p className="text-xs text-text-secondary">{lens.bestDisclosure}</p>
            {activePreset !== null && (
              <p className="inline-flex items-center rounded-ds-xs border border-warning-edge bg-pastel-amber-fill px-2 py-0.5 text-xs font-medium text-pastel-amber-ink">
                Lens: {activePreset.label}
              </p>
            )}
            <table className="w-full text-xs tabular-nums">
              <thead>
                <tr className="border-b border-border-hairline text-right">
                  <th scope="col" className="py-1 pr-2 text-left font-medium text-text-secondary">
                    Metric
                  </th>
                  <th scope="col" className="px-1 py-1 font-medium text-pastel-green-ink">
                    Best
                  </th>
                  <th scope="col" className="px-1 py-1 font-medium text-action">
                    Base
                  </th>
                  {lens.worst !== null && (
                    <th scope="col" className="pl-1 py-1 font-medium text-pastel-red-ink">
                      Worst
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {lens.years.map((year, idx) => {
                  const bestVal = lens.best.netLevByYear[idx] ?? null;
                  const baseYearVal = lens.base.netLevByYear[idx] ?? null;
                  const worstVal = lens.worst?.netLevByYear[idx] ?? null;
                  return (
                    <tr key={year.periodId} className="border-t border-border-hairline">
                      <th scope="row" className="py-1 pr-2 text-left font-normal text-text-primary">
                        Net leverage {year.compactLabel}
                      </th>
                      <td className="px-1 py-1 text-right font-mono text-text-primary">
                        {fmtCaseValue("x", bestVal)}
                      </td>
                      <td className="px-1 py-1 text-right font-mono text-text-primary">
                        {fmtCaseValue("x", baseYearVal)}
                      </td>
                      {lens.worst !== null && (
                        <td
                          className={`pl-1 py-1 text-right font-mono ${
                            worstVal === null || !Number.isFinite(worstVal)
                              ? "text-text-secondary"
                              : worstVal < 0
                                ? "text-text-primary"
                                : "text-pastel-red-ink"
                          }`}
                        >
                          {fmtCaseValue("x", worstVal)}
                        </td>
                      )}
                    </tr>
                  );
                })}
                <tr className="border-t border-border-hairline">
                  <th scope="row" className="py-1 pr-2 text-left font-normal text-text-primary">
                    {fcfLabel}
                  </th>
                  <td className="px-1 py-1 text-right font-mono text-text-primary">
                    {fmtCaseValue("money", lens.best.cumFcf)}
                  </td>
                  <td className="px-1 py-1 text-right font-mono text-text-primary">
                    {fmtCaseValue("money", lens.base.cumFcf)}
                  </td>
                  {lens.worst !== null && (
                    <td
                      className={`pl-1 py-1 text-right font-mono ${
                        lens.worst.cumFcf === null || !Number.isFinite(lens.worst.cumFcf)
                          ? "text-text-secondary"
                          : "text-pastel-red-ink"
                      }`}
                    >
                      {fmtCaseValue("money", lens.worst.cumFcf)}
                    </td>
                  )}
                </tr>
                <tr className="border-t border-border-hairline">
                  <th scope="row" className="py-1 pr-2 text-left font-normal text-text-primary">
                    Min cash
                  </th>
                  {[lens.best.minCash, lens.base.minCash].map((val, colIdx) => (
                    <td
                      key={colIdx}
                      className={`px-1 py-1 text-right font-mono ${
                        val !== null && val < 0
                          ? "font-medium text-pastel-red-ink"
                          : "text-text-primary"
                      }`}
                    >
                      {fmtCaseValue("money", val)}
                    </td>
                  ))}
                  {lens.worst !== null && (
                    <td
                      className={`pl-1 py-1 text-right font-mono ${
                        lens.worst.minCash !== null && lens.worst.minCash < 0
                          ? "font-medium text-pastel-red-ink"
                          : "text-text-primary"
                      }`}
                    >
                      {fmtCaseValue("money", lens.worst.minCash)}
                    </td>
                  )}
                </tr>
              </tbody>
            </table>
          </section>

          <section
            aria-label="1-way sensitivity"
            className="space-y-2 border-t border-border-hairline pt-2"
          >
            <h3 className="text-xs font-semibold text-text-primary">1-way sensitivity</h3>
            <div role="group" aria-label="Sensitivity metric" className="flex flex-wrap gap-1">
              {METRIC_KEYS.map((key) => {
                const meta = SCENARIO_METRICS[key];
                const active = metric === key;
                return (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={active}
                    className={`${BUTTON} px-2 text-xs ${
                      active
                        ? "bg-surface-selected text-action"
                        : "border border-border-container text-text-secondary hover:bg-surface-subtle"
                    }`}
                    onClick={() => {
                      setMetric(key);
                    }}
                  >
                    {meta.label}
                  </button>
                );
              })}
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div role="group" aria-label="Swing intensity" className="flex gap-1">
                {SWING_OPTIONS.map((opt) => {
                  const active = intensity === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      aria-pressed={active}
                      className={`${BUTTON} px-2 text-xs ${
                        active
                          ? "bg-surface-selected text-action"
                          : "border border-border-container text-text-secondary hover:bg-surface-subtle"
                      }`}
                      onClick={() => {
                        setIntensity(opt.value);
                      }}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
              <span className="font-mono text-xs text-text-secondary">
                Base {fmtCaseValue(metricMeta.unit, baseVal)}
              </span>
            </div>

            {tornado !== null && (
              <>
                <div className="space-y-2">
                  {tornado.bars.map((bar) => {
                    const { leftTextVal, rightTextVal, leftBarVal, rightBarVal } = computeBarView(
                      bar,
                      baseVal,
                    );
                    const baseFmt =
                      baseVal !== null ? fmtCaseValue(metricMeta.unit, baseVal) : null;
                    const leftPrintedSame =
                      leftBarVal !== null &&
                      baseFmt !== null &&
                      fmtCaseValue(metricMeta.unit, leftBarVal) === baseFmt;
                    const rightPrintedSame =
                      rightBarVal !== null &&
                      baseFmt !== null &&
                      fmtCaseValue(metricMeta.unit, rightBarVal) === baseFmt;
                    const leftPct =
                      !leftPrintedSame && leftBarVal !== null && baseVal !== null && maxDist > 0
                        ? Math.min(50, ((baseVal - leftBarVal) / maxDist) * 50)
                        : 0;
                    const rightPct =
                      !rightPrintedSame && rightBarVal !== null && baseVal !== null && maxDist > 0
                        ? Math.min(50, ((rightBarVal - baseVal) / maxDist) * 50)
                        : 0;
                    const leftTone =
                      leftPct > 0 && leftBarVal !== null && baseVal !== null
                        ? barTone(metricMeta, baseVal, leftBarVal)
                        : null;
                    const rightTone =
                      rightPct > 0 && rightBarVal !== null && baseVal !== null
                        ? barTone(metricMeta, baseVal, rightBarVal)
                        : null;
                    return (
                      <div key={bar.driver} className="space-y-1">
                        <div className="flex items-center justify-between gap-2 text-xs">
                          <span className="text-text-primary">
                            {bar.label}{" "}
                            <span className="text-text-secondary">({bar.swingLabel})</span>
                          </span>
                          <span className="font-mono tabular-nums text-text-secondary">
                            {fmtCaseValue(metricMeta.unit, leftTextVal)}
                            {leftTone?.word != null && ` ${leftTone.word}`} ·{" "}
                            {fmtCaseValue(metricMeta.unit, rightTextVal)}
                            {rightTone?.word != null && ` ${rightTone.word}`}
                          </span>
                        </div>
                        <div className="relative h-4 w-full rounded-ds-xs bg-surface-subtle">
                          {leftTone !== null && (
                            <span
                              data-tornado-bar="true"
                              className={`absolute top-0.5 bottom-0.5 rounded-l-ds-xs ${leftTone.color}`}
                              style={{ right: "50%", width: `${leftPct.toFixed(2)}%` }}
                            />
                          )}
                          {rightTone !== null && (
                            <span
                              data-tornado-bar="true"
                              className={`absolute top-0.5 bottom-0.5 rounded-r-ds-xs ${rightTone.color}`}
                              style={{ left: "50%", width: `${rightPct.toFixed(2)}%` }}
                            />
                          )}
                          <span
                            aria-hidden="true"
                            className="absolute top-0 bottom-0 left-1/2 z-10 w-0.5 -translate-x-1/2 bg-text-primary"
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
                <p className="text-xs text-text-secondary">{tornado.read}</p>
              </>
            )}
          </section>

          <section
            aria-label="Stress scenario presets"
            className="space-y-2 border-t border-border-hairline pt-2"
          >
            <h3 className="text-xs font-semibold text-text-primary">Stress presets</h3>
            <p className="text-xs text-text-secondary">
              Temporary lens overlay — does not modify model inputs unless applied.
            </p>
            {activePreset !== null && (
              <div className="space-y-2 rounded-ds-xs border border-warning-edge bg-pastel-amber-fill p-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="text-xs font-semibold text-pastel-amber-ink">
                      {activePreset.label}
                    </p>
                    <p className="text-xs text-text-secondary">{activePreset.summary}</p>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className={`${BUTTON} border border-border-container bg-surface-card px-2 text-xs text-text-primary hover:bg-surface-subtle`}
                    onClick={() => {
                      onSelectPreset(null);
                    }}
                  >
                    Reset
                  </button>
                  {!readOnly && (
                    <button
                      type="button"
                      className={`${BUTTON} bg-action px-2 text-xs text-text-on-action hover:bg-action-hover`}
                      onClick={() => {
                        onApplyPresetToBase(activePreset);
                        onSelectPreset(null);
                      }}
                    >
                      Apply to Base
                    </button>
                  )}
                </div>
              </div>
            )}
            <div role="group" aria-label="Preset stress scenarios" className="flex flex-wrap gap-1">
              {SCENARIO_PRESETS.map((preset) => {
                const active = activePreset?.id === preset.id;
                return (
                  <button
                    key={preset.id}
                    type="button"
                    aria-pressed={active}
                    title={preset.summary}
                    className={`${BUTTON} px-2 text-xs ${
                      active
                        ? "bg-surface-selected text-action"
                        : "border border-border-container text-text-primary hover:bg-surface-subtle"
                    }`}
                    onClick={() => {
                      onSelectPreset(active ? null : preset.id);
                    }}
                  >
                    {preset.label}
                  </button>
                );
              })}
            </div>
          </section>
        </>
      )}
    </aside>
  );
}
