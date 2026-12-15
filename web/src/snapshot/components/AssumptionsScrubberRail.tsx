// The docked assumptions rail: one Base and one Downside set of drivers, each a cursor-drag
// scrubber, applied to every forecast year or to a single year.
import { useState } from "react";
import { DEFAULT_CASE_ASSUMPTIONS, getAffectedCellKeys } from "../engines/modelEngine";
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
import { ScrubberField } from "./ScrubberField";

type Model = SnapshotPayload["model"];
type CaseId = "base" | "downside";
type Scope = "all" | number;

interface Driver {
  id: DriverId;
  label: string;
  // null is money, in the Model's own unit.
  unit: "pp" | "bps" | null;
  step: number;
  min: number;
  max: number;
  // The baseline accounts the driver works on; a driver with none is always available.
  needs: (year: ForecastYearBaseline) => readonly (string | null)[];
}

const GROUPS: readonly { title: string; drivers: readonly DriverId[] }[] = [
  { title: "Operating", drivers: ["revenueGrowthPp", "ebitdaMarginPp"] },
  {
    title: "Cash flow",
    drivers: ["capexPctRevenuePp", "taxWcPp", "interestRateBps", "distributions", "acquisitions"],
  },
  { title: "Debt & liquidity", drivers: ["debtRepayment"] },
];

const EBITDA_LABEL: Record<ForecastEngineSpec["ebitda_basis"], string> = {
  adj_ebitda: "Adj. EBITDA margin",
  structuring_ebitda: "Structuring EBITDA margin",
  reported_ebitda: "Reported EBITDA margin",
};

function drivers(basis: ForecastEngineSpec["ebitda_basis"]): Record<DriverId, Driver> {
  const none = () => [];
  return {
    revenueGrowthPp: {
      id: "revenueGrowthPp",
      label: "Revenue growth",
      unit: "pp",
      step: 0.5,
      min: -25,
      max: 25,
      needs: (y) => [y.revenue],
    },
    ebitdaMarginPp: {
      id: "ebitdaMarginPp",
      label: EBITDA_LABEL[basis],
      unit: "pp",
      step: 0.25,
      min: -15,
      max: 15,
      needs: (y) => [y.ebitda],
    },
    capexPctRevenuePp: {
      id: "capexPctRevenuePp",
      label: "Capex % revenue",
      unit: "pp",
      step: 0.25,
      min: -10,
      max: 15,
      needs: (y) => [y.capex],
    },
    taxWcPp: {
      id: "taxWcPp",
      label: "Cash taxes & WC",
      unit: "pp",
      step: 0.5,
      min: -20,
      max: 20,
      needs: (y) => [y.tax_wc],
    },
    interestRateBps: {
      id: "interestRateBps",
      label: "Effective interest rate",
      unit: "bps",
      step: 25,
      min: -300,
      max: 500,
      needs: (y) => [y.interest, y.closing_debt],
    },
    distributions: {
      id: "distributions",
      label: "Distributions / dividends",
      unit: null,
      step: 5,
      min: -500,
      max: 500,
      needs: none,
    },
    acquisitions: {
      id: "acquisitions",
      label: "Acquisitions / disposals",
      unit: null,
      step: 5,
      min: -500,
      max: 500,
      needs: none,
    },
    debtRepayment: {
      id: "debtRepayment",
      label: "Voluntary debt repayment",
      unit: null,
      step: 10,
      min: -1000,
      max: 1000,
      needs: none,
    },
  };
}

const NO_KEYS: ReadonlySet<string> = new Set();

const moved = (list: readonly number[] | undefined): boolean =>
  list?.some((delta) => delta !== 0) === true;

const isChanged = (side: CaseAssumptions): boolean =>
  side.cashSweep || Object.values(side.deltas).some(moved);

// Drivers the analyst has moved off the baseline, counted across both cases.
export function scrubbedDrivers({ base, downside }: ModelAssumptionsState): number {
  return [base, downside].reduce(
    (total, side) =>
      total + Object.values(side.deltas).filter(moved).length + (side.cashSweep ? 1 : 0),
    0,
  );
}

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
  onAssumptions,
  onHighlightKeys,
}: {
  model: Model;
  unitLabel?: string;
  assumptions: ModelAssumptionsState;
  mode: ViewMode;
  onAssumptions: (next: ModelAssumptionsState) => void;
  onHighlightKeys: (keys: ReadonlySet<string>) => void;
}) {
  const [caseId, setCaseId] = useState<CaseId>("base");
  const [picked, setScope] = useState<Scope>("all");
  const spec = model.forecastEngine;
  const years = caseId === "base" ? spec.base_years : spec.downside_years;
  const scope: Scope = picked === "all" || picked < years.length ? picked : "all";
  const current = assumptions[caseId];
  const reader = mode === "reader";
  const table = drivers(spec.ebitda_basis);
  const inScope = scope === "all" ? years : years.slice(scope, scope + 1);

  const update = (next: CaseAssumptions) => {
    onAssumptions({ ...assumptions, [caseId]: next });
  };
  const read = (id: DriverId) => current.deltas[id]?.[scope === "all" ? 0 : scope] ?? 0;
  const write = (id: DriverId, value: number) => {
    // One delta per forecast year; "All" sets every year to the one figure.
    const list = years.map((_, index) =>
      scope === "all" || scope === index ? value : (current.deltas[id]?.[index] ?? 0),
    );
    update({ ...current, deltas: { ...current.deltas, [id]: list } });
  };
  const light = (id: DriverId, active: boolean) => {
    onHighlightKeys(active ? getAffectedCellKeys(model, id, caseId, scope) : NO_KEYS);
  };
  const supplied = (driver: Driver) =>
    inScope.length > 0 && inScope.some((year) => driver.needs(year).every((v) => v !== null));
  const yearLabel = (year: ForecastYearBaseline) =>
    model.periods.find((period) => period.id === year.period_id)?.compactLabel ?? year.period_id;

  const scopes: { id: Scope; text: string }[] = [
    { id: "all", text: "All" },
    ...years.map((year, index) => ({ id: index, text: yearLabel(year) })),
  ];

  return (
    <aside
      aria-label="Assumptions"
      className="w-[340px] shrink-0 space-y-3 rounded-ds-sm border border-border-container bg-surface-card p-3 print:hidden"
    >
      <Segments
        label="Case"
        value={caseId}
        options={[
          { id: "base", text: "Base" },
          { id: "downside", text: "Downside" },
        ]}
        onPick={setCaseId}
      />
      <Segments label="Period scope" value={scope} options={scopes} onPick={setScope} />
      {GROUPS.map((group) => (
        <section key={group.title} aria-label={group.title} className="space-y-1">
          <h3 className="text-xs font-medium text-text-secondary">{group.title}</h3>
          {group.drivers.map((id) => {
            const driver = table[id];
            return (
              <ScrubberField
                key={id}
                label={driver.label}
                value={read(id)}
                changed={scope === "all" ? moved(current.deltas[id]) : undefined}
                unit={driver.unit ?? unitLabel ?? model.unit ?? ""}
                step={driver.step}
                min={driver.min}
                max={driver.max}
                disabled={!supplied(driver)}
                readOnly={reader}
                onChange={(value) => {
                  write(id, value);
                }}
                onActive={(active) => {
                  light(id, active);
                }}
              />
            );
          })}
          {group.title === "Debt & liquidity" && (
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
                  update({ ...current, cashSweep: event.currentTarget.checked });
                }}
              />
              Automatic cash sweep
            </label>
          )}
        </section>
      ))}
      {!reader && isChanged(current) && (
        <div className="flex flex-wrap gap-2">
          {caseId === "base" && spec.downside_years.length > 0 && (
            <button
              type="button"
              className={`${BUTTON} flex-1 whitespace-nowrap border border-border-container text-text-primary hover:bg-surface-subtle`}
              onClick={() => {
                const keep = spec.downside_years.length;
                onAssumptions({
                  ...assumptions,
                  downside: {
                    ...current,
                    deltas: Object.fromEntries(
                      Object.entries(current.deltas).map(([id, list]) => [id, list.slice(0, keep)]),
                    ),
                  },
                });
              }}
            >
              Copy Base to Downside
            </button>
          )}
          <button
            type="button"
            className={`${BUTTON} flex-1 whitespace-nowrap border border-border-container text-text-primary hover:bg-surface-subtle`}
            onClick={() => {
              update(DEFAULT_CASE_ASSUMPTIONS);
            }}
          >
            Reset case
          </button>
        </div>
      )}
    </aside>
  );
}
