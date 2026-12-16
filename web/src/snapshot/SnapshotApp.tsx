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
import { BusinessMixCard } from "./components/BusinessMixCard";
import { CapitalStructureTable } from "./components/CapitalStructureTable";
import { CreditSummaryCard } from "./components/CreditSummaryCard";
import { EbitdaBridgeChart } from "./components/EbitdaBridgeChart";
import { HeaderBar } from "./components/HeaderBar";
import { KpiStrip } from "./components/KpiStrip";
import { LeverageChart } from "./components/LeverageChart";
import { MaturityWallChart } from "./components/MaturityWallChart";
import { ModelTab } from "./components/ModelTab";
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
import { countModelChanges, evaluateModel, type EvaluatedModel } from "./engines/modelEngine";
import {
  createWorkbenchState,
  modelWorkbenchReducer,
  type ModelSnapshotUpdater,
} from "./engines/modelHistory";
import { downloadFinalizedHtml } from "./engines/saveFinalizedHtml";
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

function startingState(asOf: string, saved: AnalystState | null): AnalystState {
  return {
    schema: "credit-snapshot-analyst/1",
    initialMode: "edit",
    thesis: "",
    analystName: "",
    reviewDate: asOf,
    portfolios: {},
    inputs: {},
    evMultiple: null,
    equityValue: null,
    assumptions: {
      base: { deltas: {}, cashSweep: false },
      downside: { deltas: {}, cashSweep: false },
    },
    manualOverrides: {},
    ...saved,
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
    createWorkbenchState(startingState(payload.meta.asOf, initialAnalyst)),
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
  const [openTrace, setOpenTrace] = useState<string | null>(null);
  const [highlightTraceId, setHighlight] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [savedJson, setSavedJson] = useState(() => JSON.stringify(analyst));
  const tab = useTab();
  const noteOpener = useFocusReturn(openTrace !== null);
  const onTrace = useCallback(
    (traceId: string) => {
      noteOpener();
      setOpenTrace(traceId);
    },
    [noteOpener],
  );
  const closeTrace = useCallback(() => {
    setOpenTrace(null);
  }, []);
  const evaluated = useMemo(
    () => evaluateModel(payload.model, payload.kpis, analyst.assumptions, analyst.manualOverrides),
    [payload.model, payload.kpis, analyst.assumptions, analyst.manualOverrides],
  );
  const slot = { mode, analyst, evaluated, setAnalyst, onTrace };
  const modelChangeCount = countModelChanges(
    analyst.assumptions,
    payload.model.forecastEngine.base_years.length,
    payload.model.forecastEngine.downside_years.length,
  );
  const edited = editedModelCount ?? evaluated.overrideCount + modelChangeCount;
  const counts: Record<SnapshotTabId, string> = {
    snapshot: String(payload.recommendations.portfolios.length),
    model: `${String(payload.model.periods.length)}${edited > 0 ? ` · ${String(edited)} edited` : ""}`,
    valuation: String(payload.relativeValue.peerRows.length),
    sources: String(payload.sources.sourceDigests.length),
  };

  const save = () => {
    try {
      downloadFinalizedHtml(pristineDocHtml, analyst, payload.meta.issuerSlug, payload.meta.asOf);
      setSavedJson(JSON.stringify(analyst));
      setSaveError(null);
    } catch (error) {
      console.error("Credit Snapshot could not be saved", error);
      setSaveError(error instanceof Error ? error.message : String(error));
    }
  };

  const panels: Record<SnapshotTabId, () => ReactNode> = {
    snapshot: () => (
      <>
        <RecommendationsStrip
          recommendations={payload.recommendations}
          mode={mode}
          analyst={analyst}
          setAnalyst={setAnalyst}
        />
        <ProfileAssessments
          header={payload.header}
          mode={mode}
          inputs={analyst.inputs}
          setAnalyst={setAnalyst}
        />
        <KpiStrip
          kpis={liveKpis ?? evaluated.liveKpis}
          modifiedKpis={liveKpis ? undefined : evaluated.modifiedKpis}
        />
        <ThesisCatalysts
          catalysts={payload.narrative.catalysts}
          mode={mode}
          thesis={analyst.thesis}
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
                <BusinessMixCard narrative={payload.narrative} />
              </div>
              <div className="lg:col-span-7">
                <MaturityWallChart capital={payload.capitalStructure} />
              </div>
            </div>
          </>
        )}
        <RiskRubricStrip factors={payload.scorecard.factors} />
        <CreditSummaryCard narrative={payload.narrative} />
        <TransactionSummaryCard
          transaction={payload.transaction}
          mode={mode}
          inputs={analyst.inputs}
          setAnalyst={setAnalyst}
        />
        <CapitalStructureTable
          capital={payload.capitalStructure}
          mode={mode}
          analyst={analyst}
          setAnalyst={setAnalyst}
        />
        <RelativeValueSection
          rv={payload.relativeValue}
          mode={mode}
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
          mode={mode}
          unitLabel={payload.meta.unitLabel ?? undefined}
          analyst={analyst}
          historyOpenModalDisabled={openTrace !== null}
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
    valuation: () => renderValuationTab?.(slot) ?? <ValuationMatrixTab payload={payload} />,
    sources: () =>
      renderSourcesTab?.({ highlightTraceId, onTrace }) ?? (
        <SourcesTab
          sources={payload.sources}
          d666={payload.recommendations.d666Review}
          asOf={payload.meta.asOf}
          runKind={payload.meta.runKind}
          highlightTraceId={highlightTraceId}
          onClearHighlight={() => {
            setHighlight(null);
          }}
        />
      ),
  };

  return (
    <TraceContext value={{ traceById: payload.sources.traceById, onTrace }}>
      {/* inert keeps focus and the pointer in the drawer while it is open. */}
      <div inert={openTrace !== null} className="min-h-screen bg-surface-canvas">
        <HeaderBar
          meta={payload.meta}
          mode={mode}
          onMode={setMode}
          onSaveHtml={save}
          unsaved={JSON.stringify(analyst) !== savedJson}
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
          {panels[tab]()}
        </main>
      </div>
      {openTrace !== null && (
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
