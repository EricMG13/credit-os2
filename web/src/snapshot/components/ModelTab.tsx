// The Model tab: the toolbar, the formula bar, the spreadsheet and the assumptions rail. The
// analyst's overrides and scrubbed drivers live in the Snapshot's own state, so every other tab
// follows what is done here (W3).
import { useState, type Dispatch, type SetStateAction } from "react";
import {
  DEFAULT_MODEL_ASSUMPTIONS,
  parseTsvPaste,
  type EvaluatedModel,
} from "../engines/modelEngine";
import type { AnalystState, SnapshotPayload, ViewMode } from "../types";
import { AssumptionsScrubberRail, scrubbedDrivers, Segments } from "./AssumptionsScrubberRail";
import { FormulaBar, type CellRef } from "./FormulaBar";
import { ModelSheet } from "./ModelSheet";
import { BUTTON } from "./Panel";

type Scenario = "both" | "base" | "downside";

const SCENARIOS: readonly { id: Scenario; text: string }[] = [
  { id: "both", text: "Base + Downside" },
  { id: "base", text: "Base only" },
  { id: "downside", text: "Downside only" },
];

const TOGGLE = `${BUTTON} border border-border-container hover:bg-surface-subtle`;

function figure(value: number | null, suffix: string): string {
  return value === null ? "–" : `${value.toFixed(2)}${suffix}`;
}

export function ModelTab({
  model,
  evaluated,
  mode,
  unitLabel,
  analyst,
  setAnalyst,
}: {
  unitLabel?: string;
  model: SnapshotPayload["model"];
  evaluated: EvaluatedModel;
  mode: ViewMode;
  analyst: AnalystState;
  setAnalyst: Dispatch<SetStateAction<AnalystState>>;
}) {
  const quarters = model.periods.filter((period) => period.group === "quarterly").length;
  const [scenario, setScenario] = useState<Scenario>("both");
  // Four quarters or fewer are a short run of columns; more start folded away.
  const [showQuarters, setShowQuarters] = useState(quarters <= 4);
  const [railOpen, setRailOpen] = useState(true);
  const [selected, setSelected] = useState<CellRef | null>(null);
  const [highlighted, setHighlighted] = useState<ReadonlySet<string>>(new Set());
  const editable = mode === "edit";

  const periods = model.periods.filter(
    (period) =>
      (period.group !== "quarterly" || showQuarters) &&
      (period.group !== "base" || scenario !== "downside") &&
      (period.group !== "downside" || scenario !== "base"),
  );
  const rows = model.sections.flatMap((section) => section.rows);
  const selectedRow = rows.find((row) => row.id === selected?.rowId);

  const override = (patch: Record<string, number>) => {
    setAnalyst((state) => ({
      ...state,
      manualOverrides: { ...state.manualOverrides, ...patch },
    }));
  };
  const clear = (cell: CellRef) => {
    const key = `${cell.rowId}:${cell.periodId}`;
    setAnalyst((state) => ({
      ...state,
      manualOverrides: Object.fromEntries(
        Object.entries(state.manualOverrides).filter(([name]) => name !== key),
      ),
    }));
  };
  const commit = (cell: CellRef, text: string) => {
    // A blank, a dash or anything unreadable changes nothing.
    const value = parseTsvPaste(text)[0]?.[0];
    if (value !== undefined && value !== null)
      override({ [`${cell.rowId}:${cell.periodId}`]: value });
  };
  const resetAll = () => {
    setAnalyst((state) => ({
      ...state,
      assumptions: DEFAULT_MODEL_ASSUMPTIONS,
      manualOverrides: {},
    }));
  };

  const last = evaluated.leverageSeries.at(-1);
  const changed = evaluated.hasAnyChanges || evaluated.overrideCount > 0;

  return (
    <section aria-label="Model and forecast" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 print:hidden">
        <Segments label="Scenario view" value={scenario} options={SCENARIOS} onPick={setScenario} />
        {quarters > 0 && (
          <button
            type="button"
            aria-pressed={showQuarters}
            className={TOGGLE}
            onClick={() => {
              setShowQuarters((on) => !on);
            }}
          >
            Show quarters
          </button>
        )}
        <button
          type="button"
          aria-pressed={railOpen}
          className={TOGGLE}
          onClick={() => {
            setRailOpen((open) => !open);
          }}
        >
          Assumptions
        </button>
        {editable && changed && (
          <button type="button" className={TOGGLE} onClick={resetAll}>
            Reset all overrides
            <span className="rounded-ds-xs bg-surface-subtle px-1.5 font-mono text-xs">
              {evaluated.overrideCount + scrubbedDrivers(analyst.assumptions)}
            </span>
          </button>
        )}
        {last !== undefined && (
          <p
            aria-label="Scenario summary"
            className="ml-auto text-xs text-text-secondary"
            data-testid="scenario-summary"
          >
            {last.compactLabel}: Net leverage Base {figure(last.baseNetLeverage, "x")} · Downside{" "}
            {figure(last.downsideNetLeverage, "x")} · FCF Base {figure(last.baseFcf, "")} · Downside{" "}
            {figure(last.downsideFcf, "")}
          </p>
        )}
      </div>
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1 space-y-2">
          <FormulaBar
            model={model}
            evaluated={evaluated}
            selected={selected}
            canEdit={editable && selectedRow?.editable === true}
            onCommit={(text) => {
              if (selected !== null) commit(selected, text);
            }}
            onReset={() => {
              if (selected !== null) clear(selected);
            }}
          />
          <ModelSheet
            model={model}
            evaluated={evaluated}
            periods={periods}
            editable={editable}
            selected={selected}
            onSelect={setSelected}
            highlighted={highlighted}
            onCommit={commit}
            onClear={clear}
            onPaste={override}
          />
        </div>
        {railOpen && (
          <AssumptionsScrubberRail
            model={model}
            assumptions={analyst.assumptions}
            mode={mode}
            unitLabel={unitLabel}
            onAssumptions={(assumptions) => {
              setAnalyst((state) => ({ ...state, assumptions }));
            }}
            onHighlightKeys={setHighlighted}
          />
        )}
      </div>
    </section>
  );
}
