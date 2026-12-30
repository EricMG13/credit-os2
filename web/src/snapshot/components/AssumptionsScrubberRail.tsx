// The docked assumptions matrix rail: Base and Downside drivers side-by-side across All and
// individual forecast years, with collapsible groups, discoverable clear pills, and armed reset.
import { Fragment, useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, RefreshCcw01, XClose } from "@untitledui/icons";
import {
  clearYearDriverDelta,
  copyBaseToDownside,
  countCaseChanges,
  DEFAULT_CASE_ASSUMPTIONS,
  DRIVER_BOUNDS,
  getAffectedCellKeys,
  materializeCase,
  parseFigure,
  plainLabel,
  readCaseMatrix,
  resetAllDriverDelta,
  setAllDriverDelta,
  setCapexMode,
  setYearDriverDelta,
  splitTaxSupplied,
} from "../engines/modelEngine";
import type {
  CaseAssumptions,
  DriverId,
  ForecastEngineSpec,
  ForecastYearBaseline,
  ModelAssumptionsState,
  SnapshotPayload,
  ViewMode,
} from "../types";
import { BUTTON } from "./Panel";
import { ScrubberCell } from "./ScrubberField";

type Model = SnapshotPayload["model"];
type CaseId = "base" | "downside";

interface DriverDef {
  id: DriverId;
  label: string;
  unit: "pp" | "bps" | null;
  supplied: (
    year: ForecastYearBaseline,
    idx: number,
    years: readonly ForecastYearBaseline[],
    spec: ForecastEngineSpec,
  ) => boolean;
}

const GROUPS: readonly { title: string; drivers: readonly DriverId[] }[] = [
  { title: "Operating", drivers: ["revenueGrowthPp", "ebitdaMarginPp"] },
  {
    title: "Cash flow",
    drivers: [
      "capexPctRevenuePp",
      "capexAmount",
      "taxWcPp",
      "cashTaxPct",
      "workingCapitalPct",
      "interestRateBps",
      "distributions",
      "acquisitions",
    ],
  },
  { title: "Debt & liquidity", drivers: ["debtRepayment"] },
];

const EBITDA_LABEL: Record<ForecastEngineSpec["ebitda_basis"], string> = {
  adj_ebitda: "Adj. EBITDA margin",
  structuring_ebitda: "Structuring EBITDA margin",
  reported_ebitda: "Reported EBITDA margin",
};

const hasRevenueDenominator = (y: ForecastYearBaseline): boolean => {
  const rev = parseFigure(y.revenue);
  return rev !== null && rev !== 0;
};

const hasSplitTax = (y: ForecastYearBaseline): boolean =>
  splitTaxSupplied(y, "cashTaxPct") || splitTaxSupplied(y, "workingCapitalPct");

function drivers(basis: ForecastEngineSpec["ebitda_basis"]): Record<DriverId, DriverDef> {
  const always = () => true;
  return {
    revenueGrowthPp: {
      id: "revenueGrowthPp",
      label: "Revenue growth",
      unit: "pp",
      supplied: (y) => parseFigure(y.revenue) !== null,
    },
    ebitdaMarginPp: {
      id: "ebitdaMarginPp",
      label: EBITDA_LABEL[basis],
      unit: "pp",
      supplied: (y) => parseFigure(y.ebitda) !== null && hasRevenueDenominator(y),
    },
    capexPctRevenuePp: {
      id: "capexPctRevenuePp",
      label: "Capex % revenue",
      unit: "pp",
      supplied: (y) => parseFigure(y.capex) !== null && hasRevenueDenominator(y),
    },
    capexAmount: {
      id: "capexAmount",
      label: "Capex amount change",
      unit: null,
      supplied: (y) => parseFigure(y.capex) !== null,
    },
    taxWcPp: {
      id: "taxWcPp",
      label: "Cash taxes & WC",
      unit: "pp",
      supplied: (y) =>
        !hasSplitTax(y) && parseFigure(y.tax_wc) !== null && hasRevenueDenominator(y),
    },
    cashTaxPct: {
      id: "cashTaxPct",
      label: "Cash tax",
      unit: "pp",
      supplied: (y) => hasRevenueDenominator(y) && splitTaxSupplied(y, "cashTaxPct"),
    },
    workingCapitalPct: {
      id: "workingCapitalPct",
      label: "Working capital",
      unit: "pp",
      supplied: (y) => hasRevenueDenominator(y) && splitTaxSupplied(y, "workingCapitalPct"),
    },
    interestRateBps: {
      id: "interestRateBps",
      label: "Effective interest rate",
      unit: "bps",
      supplied: (y, idx, years, spec) => {
        const openingDebt =
          idx === 0
            ? parseFigure(spec.anchor_closing_debt)
            : parseFigure(years[idx - 1]?.closing_debt);
        return parseFigure(y.interest) !== null && openingDebt !== null;
      },
    },
    distributions: {
      id: "distributions",
      label: "Distributions / dividends",
      unit: null,
      supplied: always,
    },
    acquisitions: {
      id: "acquisitions",
      label: "Acquisitions / disposals",
      unit: null,
      supplied: always,
    },
    debtRepayment: {
      id: "debtRepayment",
      label: "Voluntary debt repayment",
      unit: null,
      supplied: always,
    },
  };
}

const NO_KEYS: ReadonlySet<string> = new Set();
// A scrolling rail is a named landmark the keyboard can focus to scroll it.
const SCROLL_FOCUS = { tabIndex: 0 };

export function Segments<T extends string | number>({
  label,
  options,
  value,
  onPick,
}: {
  label: string;
  options: readonly { id: T; text: string }[];
  value: T;
  onPick: (id: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="flex gap-1">
      {options.map((option) => (
        <button
          key={option.id}
          type="button"
          aria-pressed={option.id === value}
          className={`${BUTTON} flex-1 whitespace-nowrap ${option.id === value ? "bg-surface-selected text-action" : "text-text-secondary hover:bg-surface-subtle"}`}
          onClick={() => {
            onPick(option.id);
          }}
        >
          {option.text}
        </button>
      ))}
    </div>
  );
}

export function AssumptionsScrubberRail({
  model,
  assumptions,
  mode,
  unitLabel,
  onCommitAssumptions,
  onPreviewAssumptions,
  onCommitDrag,
  onHighlightKeys,
  onClose,
}: {
  model: Model;
  unitLabel?: string;
  assumptions: ModelAssumptionsState;
  mode: ViewMode;
  onCommitAssumptions: (updater: (prev: ModelAssumptionsState) => ModelAssumptionsState) => void;
  onPreviewAssumptions: (updater: (prev: ModelAssumptionsState) => ModelAssumptionsState) => void;
  onCommitDrag: () => void;
  onHighlightKeys: (keys: ReadonlySet<string>) => void;
  onClose: () => void;
}) {
  const [caseId, setCaseId] = useState<CaseId>("base");
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(() => new Set());
  const [armedCase, setArmedCase] = useState<CaseId | null>(null);
  const draggingRef = useRef(false);

  const spec = model.forecastEngine;
  const years = caseId === "base" ? spec.base_years : spec.downside_years;
  const current = assumptions[caseId];
  const reader = mode === "reader";
  const table = drivers(spec.ebitda_basis);
  const matrix = readCaseMatrix(current, years.length);
  const capexMode = current.capexMode ?? "percent";
  const capexDriver = capexMode === "absolute" ? "capexAmount" : "capexPctRevenuePp";
  const hasCapex = years.some((year) => parseFigure(year.capex) !== null);
  const hasCapexEdits =
    matrix.all[capexDriver] !== undefined || matrix.years[capexDriver] !== undefined;
  const changedCount = countCaseChanges(current, years.length);
  const baseChangedCount = countCaseChanges(assumptions.base, spec.base_years.length);

  if (armedCase !== null && (reader || changedCount === 0 || armedCase !== caseId)) {
    setArmedCase(null);
  }

  useEffect(() => {
    if (armedCase === null) return;
    const timer = window.setTimeout(() => {
      setArmedCase(null);
    }, 3000);
    return () => {
      window.clearTimeout(timer);
    };
  }, [armedCase]);

  useEffect(() => {
    return () => {
      if (draggingRef.current) {
        draggingRef.current = false;
        onCommitDrag();
      }
      onHighlightKeys(NO_KEYS);
    };
  }, [onCommitDrag, onHighlightKeys]);

  const applyCase = (
    fn: (side: CaseAssumptions, yearCount: number) => CaseAssumptions,
    previewable: boolean,
  ) => {
    const targetCase = caseId;
    const updater = (prev: ModelAssumptionsState): ModelAssumptionsState => {
      const count = targetCase === "base" ? spec.base_years.length : spec.downside_years.length;
      return { ...prev, [targetCase]: fn(prev[targetCase], count) };
    };
    if (previewable && draggingRef.current) onPreviewAssumptions(updater);
    else onCommitAssumptions(updater);
  };

  const startDrag = () => {
    draggingRef.current = true;
  };
  const endDrag = () => {
    if (!draggingRef.current) return;
    draggingRef.current = false;
    onCommitDrag();
  };

  const light = (id: DriverId, scope: "all" | number, active: boolean) => {
    onHighlightKeys(active ? getAffectedCellKeys(model, id, caseId, scope) : NO_KEYS);
  };

  const yearSupplied = (driver: DriverDef, year: ForecastYearBaseline, idx: number) =>
    driver.supplied(year, idx, years, spec);
  const showDriver = (id: DriverId): boolean => {
    if (matrix.all[id] !== undefined || matrix.years[id] !== undefined) return true;
    if (id === "capexAmount" || id === "capexPctRevenuePp") return id === capexDriver;
    if (id === "taxWcPp")
      return (
        !years.some(hasSplitTax) ||
        years.some((y) => !hasSplitTax(y) && parseFigure(y.tax_wc) !== null)
      );
    if (id === "cashTaxPct" || id === "workingCapitalPct") {
      return years.some((year) => splitTaxSupplied(year, id));
    }
    return true;
  };
  const yearLabel = (year: ForecastYearBaseline) => {
    const raw =
      model.periods.find((period) => period.id === year.period_id)?.compactLabel ?? year.period_id;
    return plainLabel(raw);
  };

  const toggleGroup = (title: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (!next.delete(title)) next.add(title);
      return next;
    });
  };

  return (
    <aside
      {...SCROLL_FOCUS}
      aria-label="Assumptions"
      className="w-full xl:w-[420px] xl:max-h-[70vh] overflow-x-auto xl:overflow-auto shrink-0 space-y-3 rounded-ds-sm border border-border-container bg-surface-card p-3 snap-no-print print:hidden"
    >
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-text-primary">Assumptions</h2>
        <button
          type="button"
          aria-label="Collapse Inputs panel"
          className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-ds-xs text-text-secondary hover:bg-surface-subtle"
          onClick={onClose}
        >
          <XClose className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      <p className="text-xs text-text-secondary">
        Drag or type to adjust. All broadcasts to unpinned years; a year column pins that year only.
      </p>
      <Segments
        label="Case"
        value={caseId}
        options={[
          { id: "base", text: "Base" },
          { id: "downside", text: "Downside" },
        ]}
        onPick={(nextCase) => {
          setArmedCase(null);
          onHighlightKeys(NO_KEYS);
          setCaseId(nextCase);
        }}
      />
      {!reader && hasCapex && (
        <div className="space-y-1">
          <Segments
            label="Capex input"
            value={capexMode}
            options={[
              { id: "percent", text: "% of revenue" },
              { id: "absolute", text: "Fixed amount" },
            ]}
            onPick={(mode) => {
              onHighlightKeys(NO_KEYS);
              applyCase((side, count) => setCapexMode(side, mode, count), false);
            }}
          />
          {hasCapexEdits && (
            <p className="text-xs text-text-secondary">
              Switching Capex mode clears its adjustments.
            </p>
          )}
        </div>
      )}
      <table className="w-full border-separate border-spacing-0 text-xs">
        <thead>
          <tr>
            <th
              scope="col"
              className="sticky top-0 z-10 min-w-[120px] border-b border-border-hairline bg-surface-card py-1 pr-2 text-left font-medium text-text-secondary"
            >
              {!reader && changedCount > 0 ? (
                <>
                  <span className="sr-only">Driver </span>
                  {armedCase === caseId ? (
                    <button
                      type="button"
                      className={`${BUTTON} border border-error-edge bg-error-fill px-2 text-xs text-error-text whitespace-nowrap`}
                      onBlur={() => {
                        setArmedCase(null);
                      }}
                      onClick={() => {
                        setArmedCase(null);
                        applyCase(() => DEFAULT_CASE_ASSUMPTIONS, false);
                      }}
                    >
                      Confirm reset {caseId}?
                    </button>
                  ) : (
                    <button
                      type="button"
                      aria-label={`Reset ${String(changedCount)} ${caseId} ${changedCount === 1 ? "change" : "changes"}`}
                      className={`${BUTTON} border border-border-container px-2 text-xs text-text-primary hover:bg-surface-subtle whitespace-nowrap`}
                      onClick={() => {
                        setArmedCase(caseId);
                      }}
                    >
                      <RefreshCcw01 className="h-4 w-4" aria-hidden="true" />
                      Reset {changedCount}
                    </button>
                  )}
                </>
              ) : (
                "Driver"
              )}
            </th>
            <th
              scope="col"
              className="sticky top-0 z-10 min-w-[60px] border-b border-border-hairline bg-surface-card px-1 py-1 text-right font-medium text-text-secondary"
            >
              All
            </th>
            {years.map((year) => (
              <th
                key={year.period_id}
                scope="col"
                className="sticky top-0 z-10 min-w-[60px] border-b border-border-hairline bg-surface-card px-1 py-1 text-right font-medium text-text-secondary"
              >
                {yearLabel(year)}
              </th>
            ))}
          </tr>
        </thead>
        {GROUPS.map((group) => {
          const expanded = !collapsed.has(group.title);
          return (
            <tbody key={group.title} aria-label={group.title}>
              <tr>
                <th
                  scope="rowgroup"
                  colSpan={2 + years.length}
                  className="border-b border-border-hairline pt-2 pb-1 text-left font-medium"
                >
                  <button
                    type="button"
                    aria-expanded={expanded}
                    className="flex min-h-8 w-full items-center justify-between text-xs font-medium text-text-secondary hover:text-text-primary"
                    onClick={() => {
                      toggleGroup(group.title);
                    }}
                  >
                    <span>{group.title}</span>
                    {expanded ? (
                      <ChevronDown className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <ChevronRight className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                </th>
              </tr>
              {expanded &&
                group.drivers.filter(showDriver).map((id) => {
                  const driver = table[id];
                  const bounds = DRIVER_BOUNDS[id];
                  const unit = driver.unit ?? unitLabel ?? model.unit ?? "";
                  const allVal = matrix.all[id] ?? 0;
                  const pins = matrix.years[id];
                  const allSupplied =
                    years.length > 0 && years.some((year, idx) => yearSupplied(driver, year, idx));
                  const pinEntries =
                    pins === undefined
                      ? []
                      : Object.entries(pins).sort(([a], [b]) => Number(a) - Number(b));

                  return (
                    <Fragment key={id}>
                      <tr>
                        <th
                          scope="row"
                          className="min-w-[120px] py-1 pr-2 text-left align-middle font-normal"
                        >
                          <span
                            className={`block text-xs font-medium ${allSupplied ? "text-text-primary" : "text-text-secondary"}`}
                          >
                            {driver.label}
                          </span>
                          {unit !== "" && (
                            <span className="text-xs text-text-secondary">{unit}</span>
                          )}
                        </th>
                        <td className="min-w-[60px] px-0.5 py-1 align-middle">
                          <ScrubberCell
                            ariaLabel={`${driver.label} — all years`}
                            value={allVal}
                            caseId={caseId}
                            step={bounds.step}
                            min={bounds.min}
                            max={bounds.max}
                            disabled={!allSupplied}
                            changed={allVal !== 0}
                            readOnly={reader}
                            onChange={(val) => {
                              applyCase(
                                (side, count) => setAllDriverDelta(side, id, val, count),
                                true,
                              );
                            }}
                            onClear={() => {
                              applyCase(
                                (side, count) => resetAllDriverDelta(side, id, count),
                                false,
                              );
                            }}
                            onActive={(active) => {
                              light(id, "all", active);
                            }}
                            onDragStart={startDrag}
                            onDragEnd={endDrag}
                          />
                        </td>
                        {years.map((year, idx) => {
                          const lbl = yearLabel(year);
                          const pinVal = pins?.[idx];
                          const isPinned = pinVal !== undefined;
                          const effective = pinVal ?? allVal;
                          const supplied = yearSupplied(driver, year, idx);
                          return (
                            <td
                              key={year.period_id}
                              className="min-w-[60px] px-0.5 py-1 align-middle"
                            >
                              <ScrubberCell
                                ariaLabel={`${driver.label} — ${lbl}`}
                                value={effective}
                                caseId={caseId}
                                step={bounds.step}
                                min={bounds.min}
                                max={bounds.max}
                                disabled={!supplied}
                                changed={isPinned || effective !== 0}
                                isPinned={isPinned}
                                readOnly={reader}
                                onChange={(val) => {
                                  applyCase(
                                    (side, count) => setYearDriverDelta(side, id, idx, val, count),
                                    true,
                                  );
                                }}
                                onClear={() => {
                                  applyCase(
                                    (side, count) => clearYearDriverDelta(side, id, idx, count),
                                    false,
                                  );
                                }}
                                onActive={(active) => {
                                  light(id, idx, active);
                                }}
                                onDragStart={startDrag}
                                onDragEnd={endDrag}
                              />
                            </td>
                          );
                        })}
                      </tr>
                      {!reader && (allVal !== 0 || pinEntries.length > 0) && (
                        <tr>
                          <td colSpan={2 + years.length} className="pt-0.5 pb-1.5">
                            <div className="flex flex-wrap gap-1">
                              {allVal !== 0 && (
                                <button
                                  type="button"
                                  aria-label={`Clear all — ${driver.label}`}
                                  className="inline-flex min-h-8 min-w-8 items-center gap-1 rounded-ds-xs border border-border-container bg-surface-subtle px-2 text-xs text-text-primary hover:bg-surface-card"
                                  onClick={() => {
                                    applyCase(
                                      (side, count) => resetAllDriverDelta(side, id, count),
                                      false,
                                    );
                                  }}
                                >
                                  Clear all
                                  <XClose className="h-4 w-4" aria-hidden="true" />
                                </button>
                              )}
                              {pinEntries.map(([idxStr]) => {
                                const idx = Number(idxStr);
                                const yr = years[idx];
                                if (yr === undefined) return null;
                                const lbl = yearLabel(yr);
                                return (
                                  <button
                                    key={idx}
                                    type="button"
                                    aria-label={`Clear ${lbl} — ${driver.label}`}
                                    className="inline-flex min-h-8 min-w-8 items-center gap-1 rounded-ds-xs border border-border-container bg-surface-subtle px-2 text-xs text-text-primary hover:bg-surface-card"
                                    onClick={() => {
                                      applyCase(
                                        (side, count) => clearYearDriverDelta(side, id, idx, count),
                                        false,
                                      );
                                    }}
                                  >
                                    Clear {lbl}
                                    <XClose className="h-4 w-4" aria-hidden="true" />
                                  </button>
                                );
                              })}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
            </tbody>
          );
        })}
      </table>
      {years.length === 0 && (
        <p className="text-xs text-text-secondary">No forecast years in this run.</p>
      )}
      <label
        className={`flex min-h-8 items-center gap-2 text-sm ${
          years.length === 0 ? "text-text-secondary" : "text-text-primary"
        }`}
      >
        <input
          type="checkbox"
          className="h-4 w-4"
          checked={current.cashSweep}
          disabled={reader || years.length === 0}
          onChange={(event) => {
            const checked = event.currentTarget.checked;
            applyCase((side, count) => {
              const m = readCaseMatrix(side, count);
              return materializeCase(m.all, m.years, checked, count, side.capexMode);
            }, false);
          }}
        />
        Automatic cash sweep
      </label>
      {!reader && caseId === "base" && spec.downside_years.length > 0 && baseChangedCount > 0 && (
        <div className="flex flex-col gap-2">
          <button
            type="button"
            className={`${BUTTON} whitespace-nowrap border border-border-container text-text-primary hover:bg-surface-subtle`}
            onClick={() => {
              onCommitAssumptions((prev) => ({
                ...prev,
                downside: copyBaseToDownside(
                  prev.base,
                  spec.base_years.length,
                  spec.downside_years.length,
                  (id) =>
                    spec.downside_years.some((year, idx, target) =>
                      table[id].supplied(year, idx, target, spec),
                    ),
                ),
              }));
            }}
          >
            Copy Base to Downside
          </button>
        </div>
      )}
    </aside>
  );
}
