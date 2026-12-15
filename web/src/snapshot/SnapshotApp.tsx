// The interactive Credit Snapshot: header, four hash-addressed tabs, the analyst's state and the
// trace drawer. Later slices fill the render slots.
import {
  useCallback,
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
import { Panel } from "./components/Panel";
import { ProfileAssessments } from "./components/ProfileAssessments";
import { RecommendationsStrip } from "./components/RecommendationsStrip";
import { RelativeValueSection } from "./components/RelativeValueSection";
import { RiskRubricStrip } from "./components/RiskRubricStrip";
import { ThesisCatalysts } from "./components/ThesisCatalysts";
import { TraceContext } from "./components/TraceButton";
import { TraceDrawer } from "./components/TraceDrawer";
import { TransactionSummaryCard } from "./components/TransactionSummaryCard";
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

function Lines({ lines }: { lines: readonly string[] }) {
  return (
    <ul>
      {lines.map((line, index) => (
        <li key={index} className="border-t border-border-hairline py-1 text-sm text-text-primary">
          {line}
        </li>
      ))}
    </ul>
  );
}

// What a tab shows until its own slice is slotted in: the run's data, summarised.
function modelSummary({ model }: SnapshotPayload): string[] {
  return [
    `${String(model.periods.length)} model periods · ${model.unit ?? "–"}`,
    ...model.sections.map((section) => `${section.title}: ${String(section.rows.length)} rows`),
  ];
}

function valuationSummary({ recommendations }: SnapshotPayload): string[] {
  const { matrixRules: rules, creditScore } = recommendations;
  return [
    `Credit score ${creditScore.scoreName ?? "–"}: ${String(creditScore.scoredCount)} of ${String(creditScore.totalFactors)} factors scored`,
    `A credit score needs ${String(rules.minScored)} scored factors`,
    `${rules.floorFactors.join(" or ")} at level 5 holds the score to at least ${String(rules.floorLevel)}`,
    `Valuation band edges (bps): ${rules.bandEdges.join(", ")}`,
    `A rating bucket needs ${String(rules.minNames)} names`,
  ];
}

function sourcesSummary({ sources }: SnapshotPayload, traceId: string | null): string[] {
  const entry = traceId === null ? undefined : sources.traceById[traceId];
  return [
    ...(entry === undefined
      ? []
      : [
          `Selected: ${entry.moduleName ?? "–"} · ${entry.section ?? "–"} · line ${String(entry.line ?? "–")}`,
        ]),
    `Run ${sources.runId} · ${sources.pathwayCode}`,
    `${String(sources.sourceDigests.length)} source files · ${String(sources.handoffDigests.length)} handoffs`,
    ...sources.limitations,
  ];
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
  const [analyst, setAnalyst] = useState(() => startingState(payload.meta.asOf, initialAnalyst));
  const [mode, setMode] = useState<ViewMode>(analyst.initialMode);
  const [openTrace, setOpenTrace] = useState<string | null>(null);
  const [highlightTraceId, setHighlight] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const tab = useTab();
  const closeTrace = useCallback(() => {
    setOpenTrace(null);
  }, []);
  const slot = { mode, analyst, setAnalyst, onTrace: setOpenTrace };
  const edited = editedModelCount ?? Object.keys(analyst.manualOverrides).length;
  const counts: Record<SnapshotTabId, string> = {
    snapshot: String(payload.recommendations.portfolios.length),
    model: `${String(payload.model.periods.length)}${edited > 0 ? ` · ${String(edited)} edited` : ""}`,
    valuation: String(payload.relativeValue.peerRows.length),
    sources: String(payload.sources.sourceDigests.length),
  };

  const save = () => {
    try {
      downloadFinalizedHtml(pristineDocHtml, analyst, payload.meta.issuerSlug, payload.meta.asOf);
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
        <ProfileAssessments header={payload.header} />
        <KpiStrip kpis={liveKpis ?? payload.kpis} />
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
                <LeverageChart payload={payload} />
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
        <Panel title={TAB_LABELS.model}>
          <Lines lines={modelSummary(payload)} />
        </Panel>
      ),
    valuation: () =>
      renderValuationTab?.(slot) ?? (
        <Panel title={TAB_LABELS.valuation}>
          <Lines lines={valuationSummary(payload)} />
        </Panel>
      ),
    sources: () =>
      renderSourcesTab?.({ highlightTraceId, onTrace: setOpenTrace }) ?? (
        <Panel title={TAB_LABELS.sources}>
          <Lines lines={sourcesSummary(payload, highlightTraceId)} />
        </Panel>
      ),
  };

  return (
    <TraceContext value={{ traceById: payload.sources.traceById, onTrace: setOpenTrace }}>
      {/* inert keeps focus and the pointer in the drawer while it is open. */}
      <div inert={openTrace !== null} className="min-h-screen bg-surface-canvas">
        <HeaderBar
          meta={payload.meta}
          mode={mode}
          onMode={setMode}
          onSaveHtml={save}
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
