// The interactive Credit Snapshot: header, four hash-addressed tabs, the analyst's state and the
// trace drawer, with optional render-slot overrides for tests.
import {
  useCallback,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  useSyncExternalStore,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
} from "react";
import { flushSync } from "react-dom";
import { TrancheProposalRows } from "@/components/TrancheProposalRows";
import { TrustStrip } from "@/components/TrustStrip";
import { BusinessMixCard } from "./components/BusinessMixCard";
import { CapitalStructureTable } from "./components/CapitalStructureTable";
import { CreditSummaryCard } from "./components/CreditSummaryCard";
import { EbitdaBridgeChart } from "./components/EbitdaBridgeChart";
import { HeaderBar } from "./components/HeaderBar";
import { KpiStrip } from "./components/KpiStrip";
import { LeverageChart } from "./components/LeverageChart";
import { MaturityWallChart } from "./components/MaturityWallChart";
import { ModelTab } from "./components/ModelTab";
import { Panel } from "./components/Panel";
import { ProfileAssessments } from "./components/ProfileAssessments";
import { RecommendationsStrip } from "./components/RecommendationsStrip";
import { RelativeValueSection } from "./components/RelativeValueSection";
import { RiskRubricStrip } from "./components/RiskRubricStrip";
import { SourcesTab } from "./components/SourcesTab";
import { ThesisCatalysts } from "./components/ThesisCatalysts";
import { TraceContext } from "./components/TraceButton";
import { TraceDrawer } from "./components/TraceDrawer";
import { TransactionSummaryCard } from "./components/TransactionSummaryCard";
import { ValuationMatrixTab } from "./components/ValuationMatrixTab";
import {
  canonicalInputs,
  clearManagedTextOverrides,
  countTextOverrides,
  hasEffectiveInputEdit,
} from "./engines/editableFields";
import { countModelChanges, evaluateModel, type EvaluatedModel } from "./engines/modelEngine";
import {
  createWorkbenchState,
  modelWorkbenchReducer,
  type ModelSnapshotUpdater,
} from "./engines/modelHistory";
import { CONNECTED_SNAPSHOT_ID, downloadFinalizedHtml } from "./engines/saveFinalizedHtml";
import type { AnalystState, SnapshotPayload, ViewMode } from "./types";

const TAB_LABELS = {
  snapshot: "Snapshot",
  model: "Model and forecast",
  valuation: "Valuation and matrix",
  sources: "Sources",
} as const;

export type SnapshotTabId = keyof typeof TAB_LABELS;

interface SlotContext {
  mode: ViewMode;
  analyst: AnalystState;
  // The Model as the analyst's drivers and overrides leave it, for the slots that draw from it.
  evaluated: EvaluatedModel;
  setAnalyst: Dispatch<SetStateAction<AnalystState>>;
  onTrace: (traceId: string) => void;
}

export interface SnapshotAppProps {
  payload: SnapshotPayload;
  initialAnalyst: AnalystState | null;
  pristineDocHtml: string;
  renderVisuals?: (ctx: SlotContext) => ReactNode;
  renderModelTab?: (ctx: SlotContext) => ReactNode;
  renderValuationTab?: (ctx: Omit<SlotContext, "setAnalyst">) => ReactNode;
  renderSourcesTab?: (ctx: {
    highlightTraceId: string | null;
    onTrace: (traceId: string) => void;
  }) => ReactNode;
  liveKpis?: SnapshotPayload["kpis"];
  editedModelCount?: number;
}

function startingState(payload: SnapshotPayload, saved: AnalystState | null): AnalystState {
  const rawInputs = (saved as Partial<AnalystState> | null)?.inputs;
  return {
    schema: "credit-snapshot-analyst/1",
    initialMode: "edit",
    thesis: "",
    analystName: "",
    reviewDate: payload.meta.asOf,
    portfolios: {},
    evMultiple: null,
    equityValue: null,
    assumptions: {
      base: { deltas: {}, cashSweep: false },
      downside: { deltas: {}, cashSweep: false },
    },
    manualOverrides: {},
    ...saved,
    inputs: rawInputs !== undefined ? canonicalInputs(rawInputs, payload.relativeValue) : {},
  };
}

function onHashChange(changed: () => void): () => void {
  window.addEventListener("hashchange", changed);
  return () => {
    window.removeEventListener("hashchange", changed);
  };
}

const readHash = () => window.location.hash.slice(1);

function useTab(): SnapshotTabId {
  const hash = useSyncExternalStore(onHashChange, readHash);
  return Object.hasOwn(TAB_LABELS, hash) ? (hash as SnapshotTabId) : "snapshot";
}

const isPrintMedia = () =>
  typeof window !== "undefined" &&
  typeof window.matchMedia === "function" &&
  window.matchMedia("print").matches;

// The page goes inert under the drawer, so note who opened it and give focus back on close.
function useFocusReturn(open: boolean) {
  const opener = useRef<HTMLElement | null>(null);
  const note = useCallback(() => {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  }, []);
  useEffect(() => {
    if (open) return;
    if (opener.current?.isConnected === true) opener.current.focus();
    opener.current = null;
  }, [open]);
  return note;
}

export function SnapshotApp({
  payload,
  initialAnalyst,
  pristineDocHtml,
  renderVisuals,
  renderModelTab,
  renderValuationTab,
  renderSourcesTab,
  liveKpis,
  editedModelCount,
}: SnapshotAppProps) {
  const [workbench, dispatch] = useReducer(modelWorkbenchReducer, undefined, () =>
    createWorkbenchState(startingState(payload, initialAnalyst)),
  );
  const { analyst, history } = workbench;
  const setAnalyst: Dispatch<SetStateAction<AnalystState>> = useCallback((patch) => {
    dispatch({ type: "patchAnalyst", patch });
  }, []);
  const handleUndo = useCallback(() => {
    dispatch({ type: "undo" });
  }, []);
  const handleRedo = useCallback(() => {
    dispatch({ type: "redo" });
  }, []);
  const handleCommitModel = useCallback((next: ModelSnapshotUpdater) => {
    dispatch({ type: "commit", next });
  }, []);
  const handlePreviewModel = useCallback((next: ModelSnapshotUpdater) => {
    dispatch({ type: "preview", next });
  }, []);
  const handleCommitDrag = useCallback(() => {
    dispatch({ type: "commitDrag" });
  }, []);
  const handleSaveCheckpoint = useCallback((name: string) => {
    dispatch({ type: "saveCheckpoint", name });
  }, []);
  const handleRestoreCheckpoint = useCallback((id: string) => {
    dispatch({ type: "restoreCheckpoint", id });
  }, []);
  const handleDeleteCheckpoint = useCallback((id: string) => {
    dispatch({ type: "deleteCheckpoint", id });
  }, []);
  const [mode, setMode] = useState<ViewMode>(analyst.initialMode);
  const [printing, setPrinting] = useState<boolean>(isPrintMedia);
  const [openTrace, setOpenTrace] = useState<string | null>(null);
  const [highlightTraceId, setHighlight] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const analystJson = useMemo(() => JSON.stringify(analyst), [analyst]);
  const [savedJson, setSavedJson] = useState(analystJson);
  const lastDispatchedJson = useRef<string | null>(null);
  const tab = useTab();
  const printFrameRef = useRef<number | null>(null);
  const cancelPrintFrames = useCallback(() => {
    if (printFrameRef.current === null) return;
    window.cancelAnimationFrame(printFrameRef.current);
    printFrameRef.current = null;
  }, []);
  useEffect(() => cancelPrintFrames, [cancelPrintFrames]);
  useEffect(() => {
    if (typeof window === "undefined") return;
    const onBefore = () => {
      cancelPrintFrames();
      flushSync(() => {
        setOpenTrace(null);
        setPrinting(true);
      });
    };
    const onAfter = () => {
      cancelPrintFrames();
      if (!isPrintMedia()) setPrinting(false);
    };
    const onMedia = (event: MediaQueryListEvent) => {
      flushSync(() => {
        if (event.matches) setOpenTrace(null);
        setPrinting(event.matches);
      });
    };
    const media = typeof window.matchMedia === "function" ? window.matchMedia("print") : null;
    window.addEventListener("beforeprint", onBefore);
    window.addEventListener("afterprint", onAfter);
    media?.addEventListener("change", onMedia);
    return () => {
      window.removeEventListener("beforeprint", onBefore);
      window.removeEventListener("afterprint", onAfter);
      media?.removeEventListener("change", onMedia);
    };
  }, [cancelPrintFrames]);
  const handlePrint = useCallback(() => {
    cancelPrintFrames();
    setOpenTrace(null);
    setPrinting(true);
    printFrameRef.current = window.requestAnimationFrame(() => {
      printFrameRef.current = window.requestAnimationFrame(() => {
        printFrameRef.current = null;
        try {
          window.print();
        } finally {
          if (!isPrintMedia()) setPrinting(false);
        }
      });
    });
  }, [cancelPrintFrames]);

  const effectiveMode: ViewMode = printing ? "reader" : mode;
  const drawerOpen = effectiveMode === "edit" && openTrace !== null;
  const noteOpener = useFocusReturn(drawerOpen);
  const onTrace = useCallback(
    (traceId: string) => {
      if (effectiveMode !== "edit") return;
      noteOpener();
      setOpenTrace(traceId);
    },
    [effectiveMode, noteOpener],
  );
  const closeTrace = useCallback(() => {
    setOpenTrace(null);
  }, []);
  const evaluated = useMemo(
    () => evaluateModel(payload.model, payload.kpis, analyst.assumptions, analyst.manualOverrides),
    [payload.model, payload.kpis, analyst.assumptions, analyst.manualOverrides],
  );
  const slot = { mode: effectiveMode, analyst, evaluated, setAnalyst, onTrace };
  const modelChangeCount = countModelChanges(
    analyst.assumptions,
    payload.model.forecastEngine.base_years.length,
    payload.model.forecastEngine.downside_years.length,
  );
  const edited = editedModelCount ?? evaluated.overrideCount + modelChangeCount;
  const textEditCount = countTextOverrides(analyst.inputs);
  const hasAnyAnalystEdit =
    hasEffectiveInputEdit(analyst.inputs) ||
    edited > 0 ||
    analyst.thesis.trim() !== "" ||
    analyst.analystName.trim() !== "" ||
    (analyst.reviewDate.trim() !== "" && analyst.reviewDate !== payload.meta.asOf) ||
    analyst.evMultiple !== null ||
    analyst.equityValue !== null ||
    Object.values(analyst.portfolios).some((p) => p.view != null || p.confirmed);
  const handleResetTextEdits = useCallback(() => {
    setAnalyst((state) => ({ ...state, inputs: clearManagedTextOverrides(state.inputs) }));
  }, [setAnalyst]);
  const { traceById } = payload.sources;
  const traceContextValue = useMemo(
    () => ({ traceById, onTrace, mode: effectiveMode }),
    [traceById, onTrace, effectiveMode],
  );
  const unsaved = analystJson !== savedJson;
  useEffect(() => {
    if (document.getElementById(CONNECTED_SNAPSHOT_ID) === null) return;
    const handleRevisionSaved = () => {
      const dispatched = lastDispatchedJson.current;
      if (dispatched !== null) setSavedJson(dispatched);
    };
    window.addEventListener("credit-snapshot-revision-saved", handleRevisionSaved);
    return () => {
      window.removeEventListener("credit-snapshot-revision-saved", handleRevisionSaved);
    };
  }, []);
  useEffect(() => {
    const previous = lastDispatchedJson.current;
    lastDispatchedJson.current = analystJson;
    // A clean mount (including Strict Mode's effect replay) only establishes the baseline.
    if (previous === null || previous === analystJson) return;
    window.dispatchEvent(new CustomEvent("credit-snapshot-analyst-change", { detail: analyst }));
  }, [analyst, analystJson]);
  useEffect(() => {
    if (!unsaved) return;
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      const connected = document.getElementById(CONNECTED_SNAPSHOT_ID);
      if (connected?.dataset.autosaveActive === "1") return;
      event.preventDefault();
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => {
      window.removeEventListener("beforeunload", handleBeforeUnload);
    };
  }, [unsaved]);

  const modelSuffix = edited > 0 ? ` · ${String(edited)} edited` : "";
  const counts: Record<SnapshotTabId, string> = {
    snapshot: String(payload.recommendations.portfolios.length),
    model: `${String(payload.model.periods.length)}${modelSuffix}`,
    valuation: String(payload.relativeValue.peerRows.length),
    sources: String(payload.sources.sourceDigests.length),
  };

  const save = () => {
    try {
      downloadFinalizedHtml(pristineDocHtml, analyst, payload.meta.issuerSlug, payload.meta.asOf);
      setSavedJson(analystJson);
      setSaveError(null);
    } catch (error) {
      console.error("Credit Snapshot could not be saved", error);
      setSaveError(error instanceof Error ? error.message : String(error));
    }
  };

  const panels: Record<SnapshotTabId, () => ReactNode> = {
    snapshot: () => (
      <>
        {payload.trust_strip || payload.deal_hold ? (
          <Panel title="Assessment confidence">
            {payload.trust_strip ? (
              <TrustStrip data={payload.trust_strip} evidenceView="Sources" />
            ) : (
              <p className="text-xs text-pastel-amber-ink">{payload.deal_hold}</p>
            )}
          </Panel>
        ) : null}
        {payload.tranche_proposals?.length || (payload.trust_strip && payload.deal_hold) ? (
          <Panel title="Tranche proposals">
            {payload.tranche_proposals?.length ? (
              <TrancheProposalRows proposals={payload.tranche_proposals} />
            ) : (
              <p className="text-xs text-pastel-amber-ink">{payload.deal_hold}</p>
            )}
          </Panel>
        ) : null}
        <RecommendationsStrip
          recommendations={payload.recommendations}
          mode={effectiveMode}
          analyst={analyst}
          setAnalyst={setAnalyst}
        />
        <ProfileAssessments
          header={payload.header}
          mode={effectiveMode}
          inputs={analyst.inputs}
          setAnalyst={setAnalyst}
        />
        <KpiStrip
          kpis={liveKpis ?? evaluated.liveKpis}
          modifiedKpis={liveKpis ? undefined : evaluated.modifiedKpis}
        />
        <ThesisCatalysts
          catalysts={payload.narrative.catalysts}
          mode={effectiveMode}
          thesis={analyst.thesis}
          inputs={analyst.inputs}
          setAnalyst={setAnalyst}
        />
        {renderVisuals?.(slot) ?? (
          <>
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              <div className="lg:col-span-7">
                <LeverageChart
                  payload={payload}
                  liveSeries={
                    evaluated.hasAnyChanges && evaluated.leverageSeries.length > 0
                      ? evaluated.leverageSeries
                      : undefined
                  }
                />
              </div>
              <div className="lg:col-span-5">
                <EbitdaBridgeChart bridge={payload.ebitdaBridge} />
              </div>
            </div>
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              <div className="lg:col-span-5">
                <BusinessMixCard
                  narrative={payload.narrative}
                  mode={effectiveMode}
                  inputs={analyst.inputs}
                  setAnalyst={setAnalyst}
                />
              </div>
              <div className="lg:col-span-7">
                <MaturityWallChart capital={payload.capitalStructure} />
              </div>
            </div>
          </>
        )}
        <RiskRubricStrip
          factors={payload.scorecard.factors}
          mode={effectiveMode}
          inputs={analyst.inputs}
        />
        <CreditSummaryCard
          narrative={payload.narrative}
          mode={effectiveMode}
          inputs={analyst.inputs}
          setAnalyst={setAnalyst}
        />
        <TransactionSummaryCard
          transaction={payload.transaction}
          mode={effectiveMode}
          inputs={analyst.inputs}
          setAnalyst={setAnalyst}
        />
        <CapitalStructureTable
          capital={payload.capitalStructure}
          mode={effectiveMode}
          analyst={analyst}
          setAnalyst={setAnalyst}
        />
        <RelativeValueSection
          rv={payload.relativeValue}
          mode={effectiveMode}
          analyst={analyst}
          setAnalyst={setAnalyst}
        />
      </>
    ),
    model: () =>
      renderModelTab?.(slot) ?? (
        <ModelTab
          model={payload.model}
          kpis={payload.kpis}
          meta={payload.meta}
          evaluated={evaluated}
          mode={effectiveMode}
          unitLabel={payload.meta.unitLabel ?? undefined}
          analyst={analyst}
          historyOpenModalDisabled={drawerOpen}
          canUndo={history.past.length > 0}
          canRedo={history.future.length > 0}
          onUndo={handleUndo}
          onRedo={handleRedo}
          onCommitModel={handleCommitModel}
          onPreviewModel={handlePreviewModel}
          onCommitDrag={handleCommitDrag}
          onSaveCheckpoint={handleSaveCheckpoint}
          onRestoreCheckpoint={handleRestoreCheckpoint}
          onDeleteCheckpoint={handleDeleteCheckpoint}
        />
      ),
    valuation: () =>
      renderValuationTab?.(slot) ?? (
        <ValuationMatrixTab
          payload={payload}
          mode={effectiveMode}
          inputs={analyst.inputs}
          setAnalyst={setAnalyst}
        />
      ),
    sources: () =>
      renderSourcesTab?.({ highlightTraceId, onTrace }) ?? (
        <SourcesTab
          sources={payload.sources}
          bridgeGapReason={payload.ebitdaBridge.gapReason}
          d666={payload.recommendations.d666Review}
          asOf={payload.meta.asOf}
          runKind={payload.meta.runKind}
          mode={effectiveMode}
          highlightTraceId={highlightTraceId}
          onClearHighlight={() => {
            setHighlight(null);
          }}
        />
      ),
  };

  return (
    <TraceContext value={traceContextValue}>
      {/* inert keeps focus and the pointer in the drawer while it is open. */}
      <div inert={drawerOpen} className="min-h-screen bg-surface-canvas">
        <HeaderBar
          meta={payload.meta}
          mode={effectiveMode}
          onMode={(next) => {
            if (next === "reader") setOpenTrace(null);
            setMode(next);
          }}
          onPrint={handlePrint}
          onSaveHtml={save}
          unsaved={unsaved}
          textEditCount={textEditCount}
          onResetTextEdits={handleResetTextEdits}
          tabs={(Object.keys(TAB_LABELS) as SnapshotTabId[]).map((id) => ({
            id,
            label: TAB_LABELS[id],
            count: counts[id],
            active: id === tab,
          }))}
        />
        <main className="mx-auto max-w-[1400px] space-y-4 p-4">
          {saveError !== null && (
            <p role="alert" className="text-sm text-pastel-red-ink">
              The report was not saved: {saveError}
            </p>
          )}
          {effectiveMode === "reader" && hasAnyAnalystEdit && (
            <p data-testid="reader-edits-disclosure" className="text-xs text-pastel-amber-ink">
              Contains analyst edits layered over the immutable run baseline.
            </p>
          )}
          {panels[tab]()}
        </main>
      </div>
      {effectiveMode === "edit" && openTrace !== null && (
        <TraceDrawer
          entry={payload.sources.traceById[openTrace]}
          onClose={closeTrace}
          onViewSources={() => {
            setHighlight(openTrace);
            setOpenTrace(null);
            window.location.hash = "#sources";
          }}
        />
      )}
    </TraceContext>
  );
}
