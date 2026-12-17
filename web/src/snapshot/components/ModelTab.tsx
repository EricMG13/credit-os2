// The Model tab: toolbar (scenario view, quarters, expand/collapse, Inputs/Cases rails, history,
// CSV export, armed Reset all), FormulaBar, ModelSheet, and toggleable Inputs/Cases side rails.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BarChart04, Download01, Sliders04 } from "@untitledui/icons";
import { downloadModelCsv } from "../engines/exportModelCsv";
import {
  countModelChanges,
  DEFAULT_MODEL_ASSUMPTIONS,
  parseTsvPaste,
  type EvaluatedCell,
  type EvaluatedModel,
} from "../engines/modelEngine";
import type { ModelSnapshotUpdater } from "../engines/modelHistory";
import {
  applyPresetToCase,
  type ScenarioPreset,
  type ScenarioPresetId,
} from "../engines/scenarioEngine";
import type { AnalystState, ModelAssumptionsState, SnapshotPayload, ViewMode } from "../types";
import { AssumptionsScrubberRail, Segments } from "./AssumptionsScrubberRail";
import { FormulaBar, type CellRef } from "./FormulaBar";
import { ModelHistoryControls } from "./ModelHistoryControls";
import { ModelSheet } from "./ModelSheet";
import { BUTTON } from "./Panel";
import { ScenarioPanel } from "./ScenarioPanel";

type Scenario = "both" | "base" | "downside";
type SupportRail = "inputs" | "cases" | null;

const SCENARIOS: readonly { id: Scenario; text: string }[] = [
  { id: "both", text: "Base + Downside" },
  { id: "base", text: "Base only" },
  { id: "downside", text: "Downside only" },
];

const TOGGLE = `${BUTTON} border border-border-container hover:bg-surface-subtle`;
const EMPTY_KEYS: ReadonlySet<string> = new Set();

function figure(value: number | null, suffix: string): string {
  return value === null ? "–" : `${value.toFixed(2)}${suffix}`;
}

function diffCellKeys(
  prev: Readonly<Record<string, EvaluatedCell>>,
  next: Readonly<Record<string, EvaluatedCell>>,
): string[] {
  const keys = new Set([...Object.keys(prev), ...Object.keys(next)]);
  const changed: string[] = [];
  for (const key of keys) {
    if (
      prev[key]?.exactText !== next[key]?.exactText ||
      prev[key]?.display !== next[key]?.display
    ) {
      changed.push(key);
    }
  }
  return changed;
}

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

interface FlashState {
  cells: Readonly<Record<string, EvaluatedCell>>;
  flashed: ReadonlySet<string>;
  generation: number;
}

export function ModelTab({
  model,
  kpis,
  meta,
  evaluated,
  mode,
  unitLabel,
  analyst,
  historyOpenModalDisabled,
  canUndo,
  canRedo,
  onUndo,
  onRedo,
  onCommitModel,
  onPreviewModel,
  onCommitDrag,
  onSaveCheckpoint,
  onRestoreCheckpoint,
  onDeleteCheckpoint,
}: {
  unitLabel?: string;
  model: SnapshotPayload["model"];
  kpis: SnapshotPayload["kpis"];
  meta: SnapshotPayload["meta"];
  evaluated: EvaluatedModel;
  mode: ViewMode;
  analyst: AnalystState;
  historyOpenModalDisabled: boolean;
  canUndo: boolean;
  canRedo: boolean;
  onUndo: () => void;
  onRedo: () => void;
  onCommitModel: (next: ModelSnapshotUpdater) => void;
  onPreviewModel: (next: ModelSnapshotUpdater) => void;
  onCommitDrag: () => void;
  onSaveCheckpoint: (name: string) => void;
  onRestoreCheckpoint: (id: string) => void;
  onDeleteCheckpoint: (id: string) => void;
}) {
  const quarters = model.periods.filter((period) => period.group === "quarterly").length;
  const [scenario, setScenario] = useState<Scenario>("both");
  // Four quarters or fewer are a short run of columns; more start folded away.
  const [showQuarters, setShowQuarters] = useState(quarters <= 4);
  const [activeRail, setActiveRail] = useState<SupportRail>("inputs");
  const [activePresetId, setActivePresetId] = useState<ScenarioPresetId | null>(null);
  const [selected, setSelected] = useState<CellRef | null>(null);
  const [highlighted, setHighlighted] = useState<ReadonlySet<string>>(EMPTY_KEYS);
  const [folded, setFolded] = useState<ReadonlySet<string>>(EMPTY_KEYS);
  const [formulaResetNonce, setFormulaResetNonce] = useState(0);
  const [invalidAlert, setInvalidAlert] = useState<string | null>(null);
  const [pasteStatus, setPasteStatus] = useState<string | null>(null);
  const [resetAllArmed, setResetAllArmed] = useState(false);

  const invalidTimerRef = useRef<number | null>(null);
  const pasteTimerRef = useRef<number | null>(null);
  const inputsBtnRef = useRef<HTMLButtonElement>(null);
  const casesBtnRef = useRef<HTMLButtonElement>(null);

  const [flashState, setFlashState] = useState<FlashState>(() => ({
    cells: evaluated.cells,
    flashed: EMPTY_KEYS,
    generation: 0,
  }));

  if (flashState.cells !== evaluated.cells) {
    const changedKeys = diffCellKeys(flashState.cells, evaluated.cells);
    if (changedKeys.length > 0 && !prefersReducedMotion()) {
      setFlashState({
        cells: evaluated.cells,
        flashed: new Set(changedKeys),
        generation: flashState.generation + 1,
      });
    } else {
      setFlashState({
        cells: evaluated.cells,
        flashed: flashState.flashed,
        generation: flashState.generation,
      });
    }
  }

  useEffect(() => {
    if (flashState.flashed.size === 0) return;
    const gen = flashState.generation;
    const timer = window.setTimeout(() => {
      setFlashState((current) =>
        current.generation === gen ? { ...current, flashed: EMPTY_KEYS } : current,
      );
    }, 450);
    return () => {
      window.clearTimeout(timer);
    };
  }, [flashState.generation, flashState.flashed.size]);

  useEffect(() => {
    if (!resetAllArmed) return;
    const timer = window.setTimeout(() => {
      setResetAllArmed(false);
    }, 3000);
    return () => {
      window.clearTimeout(timer);
    };
  }, [resetAllArmed]);

  useEffect(() => {
    return () => {
      if (invalidTimerRef.current !== null) window.clearTimeout(invalidTimerRef.current);
      if (pasteTimerRef.current !== null) window.clearTimeout(pasteTimerRef.current);
    };
  }, []);

  const editable = mode === "edit";

  useEffect(() => {
    if (!editable || historyOpenModalDisabled) return;
    const onKeyDown = (event: KeyboardEvent) => {
      const key = event.key.toLowerCase();
      const isZ = (event.metaKey || event.ctrlKey) && !event.altKey && key === "z";
      const isCtrlY =
        event.ctrlKey && !event.metaKey && !event.altKey && !event.shiftKey && key === "y";
      if (!isZ && !isCtrlY) return;
      const target = event.target;
      if (target instanceof HTMLElement) {
        const tag = target.tagName;
        if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable) {
          return;
        }
        if (target.closest('[role="dialog"]') !== null) return;
      }
      if (document.querySelector('[role="dialog"]') !== null) return;
      if (isCtrlY || event.shiftKey) {
        if (canRedo) {
          event.preventDefault();
          onRedo();
        }
      } else if (canUndo) {
        event.preventDefault();
        onUndo();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [editable, historyOpenModalDisabled, canUndo, canRedo, onUndo, onRedo]);

  const showInvalidAlert = useCallback((message: string) => {
    if (invalidTimerRef.current !== null) window.clearTimeout(invalidTimerRef.current);
    setInvalidAlert(message);
    invalidTimerRef.current = window.setTimeout(() => {
      setInvalidAlert(null);
      invalidTimerRef.current = null;
    }, 2500);
  }, []);

  const clearInvalidAlert = useCallback(() => {
    if (invalidTimerRef.current !== null) {
      window.clearTimeout(invalidTimerRef.current);
      invalidTimerRef.current = null;
    }
    setInvalidAlert(null);
  }, []);

  const showPasteStatus = useCallback((message: string) => {
    if (pasteTimerRef.current !== null) window.clearTimeout(pasteTimerRef.current);
    setPasteStatus(message);
    pasteTimerRef.current = window.setTimeout(() => {
      setPasteStatus(null);
      pasteTimerRef.current = null;
    }, 3500);
  }, []);

  const effectiveScenario = editable ? scenario : "both";
  const effectiveQuarters = editable ? showQuarters : quarters <= 4;
  const periods = model.periods.filter(
    (period) =>
      (period.group !== "quarterly" || effectiveQuarters) &&
      (period.group !== "base" || effectiveScenario !== "downside") &&
      (period.group !== "downside" || effectiveScenario !== "base"),
  );
  const rows = model.sections.flatMap((section) => section.rows);
  const selectedRow = rows.find((row) => row.id === selected?.rowId);

  const collapsibleParentIds = useMemo(() => {
    const referenced = new Set(
      model.sections
        .flatMap((section) => section.rows)
        .map((row) => row.groupParentId)
        .filter((id): id is string => id !== null),
    );
    return model.sections
      .filter((section) => section.title !== "As reported")
      .flatMap((section) => section.rows)
      .filter((row) => referenced.has(row.id))
      .map((row) => row.id);
  }, [model.sections]);

  const allCollapsed =
    collapsibleParentIds.length > 0 && collapsibleParentIds.every((id) => folded.has(id));

  const toggleFold = useCallback((id: string) => {
    setFolded((now) => {
      const next = new Set(now);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }, []);

  const override = (patch: Record<string, number>) => {
    clearInvalidAlert();
    onCommitModel((current) => ({
      ...current,
      manualOverrides: { ...current.manualOverrides, ...patch },
    }));
  };

  const clear = (cell: CellRef) => {
    const key = `${cell.rowId}:${cell.periodId}`;
    clearInvalidAlert();
    onCommitModel((current) => ({
      ...current,
      manualOverrides: Object.fromEntries(
        Object.entries(current.manualOverrides).filter(([name]) => name !== key),
      ),
    }));
  };

  const commit = (cell: CellRef, text: string) => {
    const trimmed = text.trim();
    if (trimmed === "" || trimmed === "–") {
      setFormulaResetNonce((n) => n + 1);
      return;
    }
    const value = parseTsvPaste(text)[0]?.[0];
    if (value === undefined || value === null) {
      setFormulaResetNonce((n) => n + 1);
      showInvalidAlert(`"${trimmed}" is not a valid number.`);
      return;
    }
    override({ [`${cell.rowId}:${cell.periodId}`]: value });
  };

  const handleCommitAssumptions = useCallback(
    (updater: (prev: ModelAssumptionsState) => ModelAssumptionsState) => {
      onCommitModel((current) => ({
        ...current,
        assumptions: updater(current.assumptions),
      }));
    },
    [onCommitModel],
  );

  const handlePreviewAssumptions = useCallback(
    (updater: (prev: ModelAssumptionsState) => ModelAssumptionsState) => {
      onPreviewModel((current) => ({
        ...current,
        assumptions: updater(current.assumptions),
      }));
    },
    [onPreviewModel],
  );

  const handleApplyPresetToBase = useCallback(
    (preset: ScenarioPreset) => {
      const yearCount = model.forecastEngine.base_years.length;
      onCommitModel((current) => ({
        ...current,
        assumptions: {
          ...current.assumptions,
          base: applyPresetToCase(current.assumptions.base, preset.deltas, yearCount),
        },
      }));
    },
    [model.forecastEngine.base_years.length, onCommitModel],
  );

  const closeRail = useCallback((rail: Exclude<SupportRail, null>) => {
    setHighlighted(EMPTY_KEYS);
    setActiveRail(null);
    (rail === "inputs" ? inputsBtnRef.current : casesBtnRef.current)?.focus();
  }, []);

  const closeInputsRail = useCallback(() => {
    closeRail("inputs");
  }, [closeRail]);

  const closeCasesRail = useCallback(() => {
    closeRail("cases");
  }, [closeRail]);

  const toggleRail = (target: "inputs" | "cases") => {
    setHighlighted(EMPTY_KEYS);
    setActiveRail((current) => (current === target ? null : target));
  };

  const resetAll = () => {
    setResetAllArmed(false);
    clearInvalidAlert();
    setActivePresetId(null);
    onCommitModel({
      assumptions: DEFAULT_MODEL_ASSUMPTIONS,
      manualOverrides: {},
    });
  };

  const modelChangeCount = countModelChanges(
    analyst.assumptions,
    model.forecastEngine.base_years.length,
    model.forecastEngine.downside_years.length,
  );
  const badgeCount = evaluated.overrideCount + modelChangeCount;
  const changed = evaluated.hasAnyChanges || evaluated.overrideCount > 0 || modelChangeCount > 0;
  if (resetAllArmed && (!editable || !changed)) {
    setResetAllArmed(false);
  }
  const last = evaluated.leverageSeries.at(-1);
  const scenarioLabel = SCENARIOS.find((s) => s.id === scenario)?.text ?? "Base + Downside";

  if (!editable) {
    return (
      <section aria-label="Model and forecast" className="space-y-3">
        <ModelSheet
          model={model}
          evaluated={evaluated}
          periods={periods}
          editable={false}
          selected={null}
          onSelect={setSelected}
          highlighted={EMPTY_KEYS}
          folded={EMPTY_KEYS}
          onToggleFold={toggleFold}
          flashed={EMPTY_KEYS}
          onCommit={commit}
          onClear={clear}
          onPaste={override}
          onPasteStatus={showPasteStatus}
        />
        {changed && (
          <p data-testid="model-reader-edits-note" className="text-xs text-pastel-amber-ink">
            Highlighted amber figures reflect analyst edits layered over the run baseline.
          </p>
        )}
      </section>
    );
  }

  return (
    <section aria-label="Model and forecast" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 snap-no-print print:hidden">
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
        {collapsibleParentIds.length > 0 && (
          <button
            type="button"
            className={TOGGLE}
            onClick={() => {
              setFolded(allCollapsed ? EMPTY_KEYS : new Set(collapsibleParentIds));
            }}
          >
            {allCollapsed ? "Expand all" : "Collapse all"}
          </button>
        )}
        <div role="group" aria-label="Model panels" className="inline-flex items-center gap-1">
          <button
            ref={inputsBtnRef}
            type="button"
            aria-pressed={activeRail === "inputs"}
            className={`${BUTTON} border border-border-container ${
              activeRail === "inputs"
                ? "bg-surface-selected text-action"
                : "text-text-primary hover:bg-surface-subtle"
            }`}
            onClick={() => {
              toggleRail("inputs");
            }}
          >
            <Sliders04 className="h-4 w-4" aria-hidden="true" />
            Inputs
          </button>
          <button
            ref={casesBtnRef}
            type="button"
            aria-pressed={activeRail === "cases"}
            className={`${BUTTON} border border-border-container ${
              activeRail === "cases"
                ? "bg-surface-selected text-action"
                : "text-text-primary hover:bg-surface-subtle"
            }`}
            onClick={() => {
              toggleRail("cases");
            }}
          >
            <BarChart04 className="h-4 w-4" aria-hidden="true" />
            Cases
          </button>
        </div>
        <ModelHistoryControls
          canUndo={canUndo}
          canRedo={canRedo}
          readOnly={false}
          modalDisabled={historyOpenModalDisabled}
          checkpoints={analyst.checkpoints ?? []}
          onUndo={onUndo}
          onRedo={onRedo}
          onSaveCheckpoint={onSaveCheckpoint}
          onRestoreCheckpoint={onRestoreCheckpoint}
          onDeleteCheckpoint={onDeleteCheckpoint}
        />
        <button
          type="button"
          className={TOGGLE}
          onClick={() => {
            downloadModelCsv({
              meta,
              model,
              evaluated,
              periods,
              scenarioLabel,
              assumptions: analyst.assumptions,
              manualOverrides: analyst.manualOverrides,
            });
          }}
        >
          <Download01 className="h-4 w-4" aria-hidden="true" />
          Export CSV
        </button>
        {changed &&
          (resetAllArmed ? (
            <button
              type="button"
              className={`${BUTTON} border border-error-edge bg-error-fill text-error-text`}
              onBlur={() => {
                setResetAllArmed(false);
              }}
              onClick={resetAll}
            >
              Confirm reset?
            </button>
          ) : (
            <button
              type="button"
              className={TOGGLE}
              onClick={() => {
                setResetAllArmed(true);
              }}
            >
              Reset all
              <span className="rounded-ds-xs bg-surface-subtle px-1.5 font-mono text-xs">
                {badgeCount}
              </span>
            </button>
          ))}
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
      <div className="flex flex-col items-start gap-3 xl:flex-row">
        <div className="w-full min-w-0 space-y-2 xl:flex-1">
          {invalidAlert !== null && (
            <p
              role="alert"
              className="rounded-ds-xs border border-error-edge bg-error-fill px-3 py-1.5 text-xs text-error-text snap-no-print print:hidden"
            >
              {invalidAlert}
            </p>
          )}
          <FormulaBar
            model={model}
            evaluated={evaluated}
            selected={selected}
            canEdit={selectedRow?.editable === true}
            resetNonce={formulaResetNonce}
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
            folded={folded}
            onToggleFold={toggleFold}
            flashed={flashState.flashed}
            onCommit={commit}
            onClear={clear}
            onPaste={override}
            onPasteStatus={showPasteStatus}
          />
          {pasteStatus !== null && (
            <p role="status" className="text-xs text-text-secondary snap-no-print print:hidden">
              {pasteStatus}
            </p>
          )}
        </div>
        {activeRail === "inputs" && (
          <AssumptionsScrubberRail
            model={model}
            assumptions={analyst.assumptions}
            mode={mode}
            unitLabel={unitLabel}
            onCommitAssumptions={handleCommitAssumptions}
            onPreviewAssumptions={handlePreviewAssumptions}
            onCommitDrag={onCommitDrag}
            onHighlightKeys={setHighlighted}
            onClose={closeInputsRail}
          />
        )}
        {activeRail === "cases" && (
          <ScenarioPanel
            model={model}
            kpis={kpis}
            assumptions={analyst.assumptions}
            manualOverrides={analyst.manualOverrides}
            mode={mode}
            unitLabel={unitLabel}
            activePresetId={activePresetId}
            onSelectPreset={setActivePresetId}
            onApplyPresetToBase={handleApplyPresetToBase}
            onClose={closeCasesRail}
          />
        )}
      </div>
    </section>
  );
}
