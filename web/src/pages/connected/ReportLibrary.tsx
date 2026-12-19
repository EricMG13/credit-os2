import { LinkExternal01 } from "@untitledui/icons";
import { motion } from "motion/react";
import {
  lazy,
  memo,
  Suspense,
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
  type RefObject,
} from "react";
import { Callout } from "@/components/alert/Alert";
import { Button } from "@/components/base/buttons/button";
import { SPRING } from "@/motion/tokens";
import { cx } from "@/utils/cx";
import { periodLabel } from "@/utils/periodLabel";
import { useRegisterQuickItems } from "../../clean-sheet/CleanShell";
import type { PaletteDestination } from "../../clean-sheet/CommandPalette";
import { CleanErrorState, InlineLimitation } from "../../clean-sheet/Limitations";
import { card } from "./layout";
import { retryableLazy, TabLoadBoundary } from "./retryableLazy";
import {
  comparisonForRun,
  getSnapshot,
  publishedNewsPack,
  publishedRunForFolder,
  runLabels,
  runPathway,
  runTiming,
  unitLabel,
  type CatalogueRun,
  type OutputEntry,
  type PublishedRun,
  type Snapshot,
} from "./publishedReport";
import {
  getRun,
  moduleName,
  moduleSlug,
  PATHWAYS,
  RequestError,
  type Mode,
  type ConnectedRun,
} from "./api";
import { buildReportView, moduleOrder, runMoneyUnit, type ReportView } from "./reportView";
import { writtenView } from "./drawnNames";
import { reportDate } from "./issuerEntry";
import { CreditSnapshotReview, useRecommendationReview } from "./export/recommendationReview";
import { RunSwitcher } from "./report/RunSwitcher";
import { DifferingRating, RatingChip, reportIdentity } from "./report/IdentityBand";
import { PublishedTraceProvider } from "./report/PublishedTrace";
import { PortfolioBasisProvider } from "./report/PortfolioBasis";
import { AnalystViewRow } from "./report/overview/AnalystViewRow";
import { CallRow } from "./report/overview/CallRow";
import { DatesRow } from "./report/overview/DatesRow";
import { NewsStrip } from "./report/overview/NewsStrip";
import { OverviewCreditGauges } from "./report/overview/OverviewCreditGauges";
import { JudgementRow } from "./report/overview/JudgementRow";
import { ModuleViewsRow } from "./report/overview/ModuleViewsRow";
import { ResourcesRail, useIssuerSignal } from "./report/overview/OverviewCockpit";
import { StressRow } from "./report/overview/StressRow";
import { StructureRow } from "./report/overview/StructureRow";
import { Bento } from "./report/overview/Tile";
import { overviewView, retainedPreviewLead } from "./report/overview/decision";
import type { RowProps } from "./report/overview/read";
import { ScopedSignalStrip } from "./workbench/ScopedSignalStrip";
import { useResource } from "./useResource";
import { useCanStart } from "./startAction";
import {
  exportHref,
  exportRoute,
  previewQualification,
  reportExportsMeta,
  type ExportId,
  type ReportExportsMeta,
} from "./export/reportExportMeta";
import { preloadArtifactList } from "./report/artifactList";
import { opensAuditRecords } from "./report/evidenceAddress";

const loadRunHistory = () =>
  import("./report/History").then((file) => ({ default: file.RunHistory }));
const loadReportCalendar = () =>
  import("./report/Calendar").then((file) => ({ default: file.ReportCalendar }));
const loadReportChanges = () =>
  import("./report/Changes").then((file) => ({ default: file.ReportChanges }));
const loadReportNews = () => import("./report/News").then((file) => ({ default: file.ReportNews }));
const loadModules = () => import("./report/Modules").then((file) => ({ default: file.Modules }));
const loadForecast = () => import("./report/Forecast").then((file) => ({ default: file.Forecast }));
const loadReportEvidence = () =>
  import("./report/Evidence").then((file) => ({ default: file.ReportEvidence }));
const loadReportExportRoute = () =>
  import("./export/ReportExportPreview").then((file) => ({ default: file.ReportExportRoute }));

const RunHistoryChunk = retryableLazy(loadRunHistory);
const RunHistory = RunHistoryChunk.Loaded;
const ReportCalendarChunk = retryableLazy(loadReportCalendar);
const ReportCalendar = ReportCalendarChunk.Loaded;
const ReportChangesChunk = retryableLazy(loadReportChanges);
const ReportChanges = ReportChangesChunk.Loaded;
const ReportNewsChunk = retryableLazy(loadReportNews);
const ReportNews = ReportNewsChunk.Loaded;
const ModulesChunk = retryableLazy(loadModules);
const Modules = ModulesChunk.Loaded;
const ForecastChunk = retryableLazy(loadForecast);
const Forecast = ForecastChunk.Loaded;
const ReportEvidenceChunk = retryableLazy(loadReportEvidence);
const ReportEvidence = ReportEvidenceChunk.Loaded;
const ReportExportRoute = lazy(loadReportExportRoute);
// Only the failed tab's chunk is reset: resetting the others would make loaded tabs suspend again.
const tabChunks: Partial<Record<string, { reset: () => void }>> = {
  history: RunHistoryChunk,
  calendar: ReportCalendarChunk,
  changes: ReportChangesChunk,
  news: ReportNewsChunk,
  modules: ModulesChunk,
  forecast: ForecastChunk,
  evidence: ReportEvidenceChunk,
};

/**
 * The report's sections in the section control's order. History is reached from the run switcher. */
const tabs = [
  ["overview", "Overview"],
  ["changes", "Changes"],
  ["news", "News"],
  ["modules", "Modules"],
  ["forecast", "Forecast"],
  ["evidence", "Evidence"],
  ["deliverables", "Deliverables"],
  ["calendar", "Calendar"],
] as const;
type ReportTab = (typeof tabs)[number][0];
type Tab = ReportTab | "history";

const TAB_LOADERS: Partial<Record<Tab, () => Promise<unknown>>> = {
  history: loadRunHistory,
  calendar: loadReportCalendar,
  changes: loadReportChanges,
  news: loadReportNews,
  modules: loadModules,
  forecast: loadForecast,
  evidence: loadReportEvidence,
};

function preloadChunk(loader: (() => Promise<unknown>) | undefined) {
  if (!loader) return;
  // A failure is reported by React.lazy when the tab mounts, not as an unhandled rejection.
  loader().catch(() => undefined);
}

function listenHash(fn: () => void) {
  window.addEventListener("hashchange", fn);
  return () => {
    window.removeEventListener("hashchange", fn);
  };
}

const readHash = () => window.location.hash;
const tabHref = (tab: ReportTab) => `#${tab}`;
const EMPTY_QUICK_ITEMS: readonly PaletteDestination[] = [];
const REPORT_QUICK_ITEMS: readonly PaletteDestination[] = [
  ...tabs.map(([key, title]) => ({
    id: `report-${key}`,
    label: title,
    href: tabHref(key),
    group: "Destinations" as const,
  })),
  {
    id: "report-history",
    label: "Run history",
    href: "#history",
    group: "Destinations" as const,
    keywords: "history earlier runs",
  },
];

/**
 * The deliverable a Resources rail link named. The link records it on the Overview entry, but
 * its `#deliverables` navigation opens a new entry whose state does not carry it, so it is read
 * here, after the link's own handler and before the navigation, and used once by the new tab.
 */
let railFocus: { id: string; folder: string } | null = null;

function entryFocusId(): string | null {
  const state: unknown = window.history.state;
  return typeof state === "object" &&
    state !== null &&
    "reportDeliverableFocusId" in state &&
    typeof state.reportDeliverableFocusId === "string"
    ? state.reportDeliverableFocusId
    : null;
}

/** Arms only from a click inside the rail's own `#deliverables` link; any other rail click disarms. */
function noteRailFocus(target: Element, folder: string) {
  const id = target.closest('a[href="#deliverables"]') ? entryFocusId() : null;
  railFocus = id === null ? null : { id, folder };
}

function openPurposePrint(id: ReportExportsMeta["options"][number]["id"]) {
  const currentState: unknown = window.history.state;
  const state =
    typeof currentState === "object" && currentState !== null && !Array.isArray(currentState)
      ? currentState
      : {};
  window.history.replaceState({ ...state, reportDeliverableFocusId: id }, "", window.location.href);
  const oldURL = window.location.href;
  window.history.pushState(
    { reportExportFrom: "#deliverables", reportPrintOnReady: true },
    "",
    exportHref(id),
  );
  window.dispatchEvent(new HashChangeEvent("hashchange", { oldURL, newURL: window.location.href }));
}

function resolveModuleTitle(
  target: string,
  pathway?: string | null,
  run?: PublishedRun | null,
): string {
  const knownIds = new Set<string>([
    ...Object.values(PATHWAYS).flatMap(({ modules }) => modules),
    ...(run ? Object.keys(run.modules) : []),
    ...(run?.record?.steps ?? []).map((step) => step.module),
  ]);
  for (const id of knownIds) {
    const name = moduleName(id, pathway);
    if (moduleSlug(name) === target) return name;
  }
  return moduleName(target, pathway);
}

function readerPageName(
  tab: Tab,
  parts: string[],
  pathway?: string | null,
  run?: PublishedRun | null,
) {
  if (tab === "calendar") return "Issuer calendar";
  if (tab === "history") return "Runs";
  if (tab === "modules" && parts[0] && parts[0] !== "CP-8") {
    return resolveModuleTitle(parts[0], pathway, run);
  }
  if (tab === "evidence" && parts[0]) {
    const names: Record<string, string> = {
      trust: "Trust",
      find: "Find a figure",
      missing: "What's missing",
      audit: "Audit",
      summary: "Summary",
      trace: "Trace",
      sources: "Sources",
      gaps: "Gaps",
      checks: "Script checks",
      record: "Record",
    };
    return `Evidence: ${names[parts[0]] ?? "Handoff"}`;
  }
  return tabs.find(([name]) => name === tab)?.[1] ?? "Overview";
}

let entryCount = 0;
/** The history entry on screen, named in its state so that Back can find where the reader left it. */
function historyEntry() {
  const state: unknown = window.history.state;
  const named = typeof state === "object" && state !== null && "reportEntry" in state;
  if (named && typeof state.reportEntry === "string") return state.reportEntry;
  entryCount += 1;
  const id = `${String(Date.now())}-${String(entryCount)}`;
  window.history.replaceState(
    { ...(typeof state === "object" && state !== null ? state : null), reportEntry: id },
    "",
  );
  return id;
}

function mainIsScrollContainer(main: HTMLElement | null | undefined): main is HTMLElement {
  return Boolean(
    main &&
    (main.classList.contains("overflow-y-auto") ||
      /^(auto|scroll)$/.test(getComputedStyle(main).overflowY)),
  );
}

/**
 * Legacy `Shell` scrolls `main` while `CleanShell` scrolls `window`, so the browser restores
 * nothing consistently on its own. A new address opens its page at the top; Back and Forward
 * return to the offset the reader left in that entry.
 */
function useReportPlace(root: RefObject<HTMLElement | null>, hash: string, ready: boolean) {
  const left = useRef(new Map<string, number>());
  const committedEntry = useRef<string | null>(null);
  const shown = useRef<string | null>(null);
  const offset = useRef(0);
  const pendingPlace = useRef<string | null>(null);
  const suspendedRef = useRef(false);
  const [settled, setSettled] = useState(0);
  const onTabSuspend = useCallback(() => {
    suspendedRef.current = true;
  }, []);
  const onTabCommit = useCallback(() => {
    if (!suspendedRef.current) return;
    suspendedRef.current = false;
    setSettled((count) => count + 1);
  }, []);
  const onTabClearSuspend = useCallback(() => {
    suspendedRef.current = false;
  }, []);
  useLayoutEffect(() => {
    const main = root.current?.closest("main");
    if (!main) return;
    const mainScrolls = mainIsScrollContainer(main);
    const target: EventTarget = mainScrolls ? main : window;
    const follow = () => {
      offset.current = mainScrolls ? main.scrollTop : window.scrollY;
    };
    target.addEventListener("scroll", follow);
    return () => {
      target.removeEventListener("scroll", follow);
    };
  }, [root]);
  useLayoutEffect(() => {
    // Name the entry before the address can change during this commit.
    committedEntry.current = ready ? historyEntry() : null;
  }, [hash, ready, root, settled]);
  useEffect(() => {
    // Restore after the tab has cleared suspension or focused a deliverable.
    const id = committedEntry.current;
    if (id === null) return;
    const previous = shown.current;
    shown.current = id;
    if (previous === id) {
      if (pendingPlace.current !== id || suspendedRef.current) return;
      pendingPlace.current = null;
    } else {
      if (previous !== null) left.current.set(previous, offset.current);
      pendingPlace.current = null;
    }
    const main = root.current?.closest("main");
    const back = left.current.get(id);
    const section =
      {
        "#overview/dates": "overview-dates",
        "#forecast": "forecast-report-nav",
      }[hash] ?? modulePlace(hash);
    const landmark = section && document.getElementById(section);
    const target = landmark && root.current?.contains(landmark) ? landmark : null;
    if (suspendedRef.current && ((section && !target) || back !== undefined)) {
      pendingPlace.current = id;
    }
    if (target && back === undefined) {
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "start" });
    } else if (main && previous !== null) {
      const destination = back ?? 0;
      if (mainIsScrollContainer(main)) {
        main.scrollTop = destination;
        offset.current = main.scrollTop;
      } else {
        if (typeof window.scrollTo === "function") window.scrollTo(0, destination);
        offset.current = destination;
      }
    }
  }, [hash, ready, root, settled]);
  return { onTabSuspend, onTabCommit, onTabClearSuspend };
}

const TAB =
  "relative inline-flex h-10 max-[480px]:min-h-11 items-center border-b-2 border-transparent px-3 text-small font-medium whitespace-nowrap outline-focus-ring transition-colors duration-100 ease-linear focus-visible:outline-2 focus-visible:outline-offset-2";

/** The report's sections as underlined page tabs; the current one carries the action underline. */
function ReportNav({ tab }: { tab: Tab }) {
  const markerId = useId();
  return (
    // Opening Forecast moves focus to the section control, so the wrapper takes the target id.
    <div
      id={tab === "forecast" ? "forecast-report-nav" : undefined}
      tabIndex={tab === "forecast" ? -1 : undefined}
      className="max-w-full outline-none"
    >
      <nav
        aria-label="Report sections"
        className="report-nav flex flex-wrap border-b border-border-hairline"
      >
        {tabs.map(([key, title]) => (
          <a
            key={key}
            href={tabHref(key)}
            aria-current={key === tab ? "page" : undefined}
            className={cx(
              TAB,
              key === tab ? "text-text-primary" : "text-text-secondary hover:text-text-primary",
            )}
          >
            {title}
            {key === tab && (
              <motion.div
                aria-hidden="true"
                data-motion
                layoutId={markerId}
                layoutDependency={tab}
                initial={false}
                transition={SPRING}
                className="report-nav-marker"
              />
            )}
          </a>
        ))}
      </nav>
    </div>
  );
}

/** These tiles use the report inputs. The entrance flag and sidebar updates need no new pass. */
const OverviewTiles = memo(function OverviewTiles({
  snapshot,
  run,
  view,
  animate,
}: RowProps & { animate: boolean }) {
  // The Overview's lead is the run's published credit view, never a decision module's passage.
  const reading = overviewView(view, run);
  const preview = Boolean(snapshot.preview);
  const previewLead = retainedPreviewLead(reading, run, preview);
  const judgementView = previewLead ? { ...reading, lead: previewLead } : reading;
  const props = { snapshot, run, view: reading };
  const structureInScope =
    moduleOrder(run).includes("CP-1") ||
    (Array.isArray(run.requested) && run.requested.includes("CP-1"));
  return (
    <Bento animate={animate}>
      <CallRow {...props} retainedPreview={preview} />
      {!preview && <AnalystViewRow folder={run.folder} />}
      <OverviewCreditGauges {...props} />
      <JudgementRow {...props} view={judgementView} />
      {structureInScope && <StructureRow {...props} />}
      <StressRow {...props} />
      <ModuleViewsRow {...props} view={judgementView} />
      <DatesRow {...props} />
      <NewsStrip run={run} view={reading} />
    </Bento>
  );
});

/** The credit view, its evidence, and key dates in the Redo reading order. */
function Overview({
  snapshot,
  run,
  view,
  exports,
  entered,
  onEntered,
}: {
  snapshot: Snapshot;
  run: PublishedRun;
  view: ReportView;
  exports: ReportExportsMeta;
  /** The run whose tile entrance has played; held by the report, which outlives this tab. */
  entered: string | null;
  onEntered: (folder: string) => void;
}) {
  // Latched at mount: flipping it later would swap every tile's element and remount it.
  const [animate] = useState(() => entered !== run.folder);
  useEffect(() => {
    onEntered(run.folder);
  }, [onEntered, run.folder]);
  const signal = useIssuerSignal(snapshot.preview ? null : run.issuerKey || run.folder);
  const workbook =
    !snapshot.preview && snapshot.reportFolder === run.folder && run.publicationVerified === true;
  const { review } = useRecommendationReview(run.folder, workbook);
  const rail = useRef<HTMLElement>(null);
  useEffect(() => {
    // On the document, so it runs after the rail link's own handler has recorded its target.
    const onClick = (event: MouseEvent) => {
      if (event.target instanceof Element && rail.current?.contains(event.target)) {
        noteRailFocus(event.target, run.folder);
      }
    };
    // One-shot: a navigation that does not land on Deliverables drops the armed id.
    const onHashChange = () => {
      if (window.location.hash !== "#deliverables") railFocus = null;
    };
    document.addEventListener("click", onClick);
    window.addEventListener("hashchange", onHashChange);
    return () => {
      document.removeEventListener("click", onClick);
      window.removeEventListener("hashchange", onHashChange);
    };
  }, [run.folder]);
  return (
    <section aria-labelledby="overview-title" className="min-w-0">
      <h2 id="overview-title" className="sr-only">
        Overview
      </h2>
      <div className="grid min-w-0 gap-4 xl:grid-cols-[minmax(0,1fr)_18rem] xl:items-start">
        <div className="min-w-0">
          <OverviewTiles snapshot={snapshot} run={run} view={view} animate={animate} />
        </div>
        <aside
          ref={rail}
          aria-label="Resources and Signal"
          className="grid min-w-0 gap-4 xl:sticky xl:top-[calc(var(--cs-topbar-h)+1rem)]"
        >
          <ResourcesRail
            workbookAvailable={workbook}
            options={exports.options}
            recommendationReview={review}
          />
          <ScopedSignalStrip {...signal} />
        </aside>
      </div>
    </section>
  );
}

function hasPortfolioCharts(entries: OutputEntry[]) {
  return entries.some(
    ({ output }) =>
      output.module === "CP-6" && output.charts?.some(({ kind }) => kind === "limits"),
  );
}

function TabLoading({ onSuspend }: { onSuspend: () => void }) {
  useLayoutEffect(() => {
    onSuspend();
  }, [onSuspend]);
  return (
    <div
      role="status"
      aria-label="Loading this page"
      className="mt-2 grid gap-4 text-text-secondary"
    >
      <p>Loading section…</p>
      <div aria-hidden="true" className="grid gap-4">
        <div className="h-40 rounded-ds-lg bg-surface-subtle" />
        <div className="h-40 rounded-ds-lg bg-surface-subtle" />
      </div>
    </div>
  );
}

function TabMounted({
  routeKey,
  onCommit,
  children,
}: {
  routeKey: string;
  onCommit: () => void;
  children: ReactNode;
}) {
  useEffect(() => {
    onCommit();
  }, [routeKey, onCommit]);
  return children;
}

/** The open tab. It is drawn again only when the report, the run or the place in it changes. */
const ReportPage = memo(function ReportPage({
  snapshot,
  run,
  routeKey,
  parts,
  tab,
  mode,
  catalogue,
  issuer,
  exports,
  onTabSuspend,
  onTabCommit,
}: {
  snapshot: Snapshot;
  run: PublishedRun;
  routeKey: string;
  parts: string[];
  catalogue: CatalogueRun | undefined;
  tab: Tab;
  mode: Mode;
  issuer: string;
  exports: ReportExportsMeta;
  onTabSuspend: () => void;
  onTabCommit: () => void;
}) {
  const view = useMemo(() => buildReportView(snapshot, routeKey, run), [snapshot, routeKey, run]);
  const folderRef = useRef(run.folder);
  useEffect(() => {
    folderRef.current = run.folder;
  }, [run.folder]);
  useEffect(() => {
    if (tab !== "deliverables") return;
    const armed = railFocus?.folder === folderRef.current ? railFocus.id : null;
    railFocus = null;
    const id = entryFocusId() ?? armed;
    if (id === null) return;
    [...document.querySelectorAll<HTMLElement>("[data-deliverable-id]")]
      .find((element) => element.dataset.deliverableId === id)
      ?.focus();
  }, [tab]);
  const labels = useMemo(() => runLabels(view.entries, run), [view, run]);
  // Held here, not in the Calendar (which unmounts with its tab) or the module: it lives while
  // this report stays open (E-RP-03).
  const [hideSignatures, setHideSignatures] = useState(true);
  // The Overview unmounts with its tab; the run whose tile entrance has played is kept here.
  const [overviewEntered, setOverviewEntered] = useState<string | null>(null);
  const change = comparisonForRun(run, snapshot.workspace.runs);
  return (
    <div className="cs-page-sections grid min-w-0" data-report-tab={tab}>
      <PortfolioBasisProvider
        folder={run.folder}
        enabled={(tab === "forecast" || tab === "modules") && hasPortfolioCharts(view.entries)}
      >
        <PublishedTraceProvider
          route={JSON.stringify([routeKey, tab, parts])}
          snapshot={snapshot}
          folder={run.folder}
          pathway={run.pathway}
          entries={view.entries}
          newsPack={publishedNewsPack(run)}
        >
          <ReportHeader
            issuer={issuer}
            run={run}
            catalogue={catalogue}
            view={view}
            tab={tab}
            facts={{ mode, preview: Boolean(snapshot.preview), labels }}
            runSwitcher={
              <RunSwitcher snapshot={snapshot} run={run} catalogue={catalogue} change={change} />
            }
            utilities={!snapshot.preview && <RunProgressLink id={run.folder} />}
          />
          {tab === "overview" && (
            <Overview
              snapshot={snapshot}
              run={run}
              view={view}
              exports={exports}
              entered={overviewEntered}
              onEntered={setOverviewEntered}
            />
          )}
          {tab === "deliverables" && (
            <Deliverables
              folder={run.folder}
              exports={exports}
              workbookAvailable={
                !snapshot.preview &&
                snapshot.reportFolder === run.folder &&
                run.publicationVerified === true
              }
            />
          )}
          {(tab === "history" ||
            tab === "calendar" ||
            tab === "changes" ||
            tab === "news" ||
            tab === "modules" ||
            tab === "forecast" ||
            tab === "evidence") && (
            <TabLoadBoundary
              key={`${tab}:${parts.join("/")}`}
              onRetry={() => {
                tabChunks[tab]?.reset();
              }}
            >
              <Suspense fallback={<TabLoading onSuspend={onTabSuspend} />}>
                <TabMounted
                  routeKey={`${routeKey}:${tab}:${parts.join("/")}`}
                  onCommit={onTabCommit}
                >
                  {tab === "history" && (
                    <RunHistory snapshot={snapshot} run={run} issuer={issuer} />
                  )}
                  {tab === "calendar" && (
                    <ReportCalendar
                      entries={view.entries}
                      folder={run.folder}
                      pathway={run.pathway}
                      asOf={run.asOf}
                      initialHidden={hideSignatures}
                      onHiddenChange={setHideSignatures}
                    />
                  )}
                  {tab === "changes" && (
                    <ReportChanges
                      snapshot={snapshot}
                      run={run}
                      entries={view.entries}
                      change={change}
                    />
                  )}
                  {tab === "news" && <ReportNews run={run} view={view} />}
                  {tab === "modules" && (
                    <Modules
                      snapshot={snapshot}
                      run={run}
                      view={view}
                      module={parts[0]}
                      {...moduleAddress(parts.slice(1))}
                    />
                  )}
                  {tab === "forecast" && (
                    <Forecast
                      run={run}
                      view={view}
                      section={parts[0]}
                      preview={Boolean(snapshot.preview)}
                    />
                  )}
                  {tab === "evidence" && (
                    <ReportEvidence
                      snapshot={snapshot}
                      run={run}
                      entries={writtenView(view).entries}
                      view={writtenView(view)}
                      models={view.models}
                      target={parts.join("/")}
                      mode={mode}
                      change={change}
                    />
                  )}
                </TabMounted>
              </Suspense>
            </TabLoadBoundary>
          )}
        </PublishedTraceProvider>
      </PortfolioBasisProvider>
    </div>
  );
});

function Deliverables({
  folder,
  exports,
  workbookAvailable,
}: {
  folder: string;
  exports: ReportExportsMeta;
  workbookAvailable: boolean;
}) {
  const printOptions = exports.options;
  const { review, status } = useRecommendationReview(folder, workbookAvailable);
  const empty = !workbookAvailable && printOptions.length === 0;
  return (
    <section aria-labelledby="deliverables-title" className="grid min-w-0 gap-4">
      <h2 id="deliverables-title" className="font-display text-h2 font-semibold text-text-primary">
        Deliverables
      </h2>
      {empty && (
        <div
          data-tone="plain"
          className="cs-report-tile rounded-ds-lg border border-border-subtle bg-surface-card p-5"
        >
          <p className="font-medium text-text-primary">
            No deliverables are available for this run.
          </p>
          <p className="mt-1 text-small text-text-small-strong">
            {exports.reason || "A verified report is required before report exports are available."}
          </p>
        </div>
      )}
      <ul className="grid min-w-0 grid-cols-1 gap-3 lg:grid-cols-2">
        {workbookAvailable && (
          <li className="min-w-0">
            <a
              data-deliverable-id="credit-snapshot"
              className="cs-deliverable-tile group grid min-h-32 w-full content-between gap-3 rounded-ds-lg border border-border-subtle bg-surface-card p-5 shadow-1 outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-4"
              href={`/connected/deliverables/${encodeURIComponent(folder)}/credit-snapshot.html`}
              target="_blank"
              rel="noopener noreferrer"
            >
              <DeliverableTileBody
                title="Credit Snapshot"
                caption="Interactive credit report and cash-flow model filled from this run"
                action={
                  <>
                    <LinkExternal01 aria-hidden="true" className="size-4 shrink-0" />
                    Open interactive report
                    <span className="font-mono text-caption font-normal text-text-small-strong">
                      HTML
                    </span>
                  </>
                }
              />
            </a>
            <div aria-live="polite" className="pl-[calc(var(--cs-pad-card)+1px)]">
              <CreditSnapshotReview review={review} />
              {status && <p className="mt-2 text-caption text-text-secondary">{status}</p>}
            </div>
          </li>
        )}
        {printOptions.map(({ id, name }) => (
          <li key={id} className="min-w-0">
            <button
              type="button"
              data-deliverable-id={id}
              onClick={() => {
                openPurposePrint(id);
              }}
              className="cs-deliverable-tile group grid min-h-32 w-full content-between gap-3 rounded-ds-lg border border-border-subtle bg-surface-card p-5 text-left shadow-1 outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-4"
            >
              <DeliverableTileBody
                title={name}
                caption="Print-ready purpose report for credit committee"
                action="Open print dialog"
              />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function DeliverableTileBody({
  title,
  caption,
  action,
}: {
  title: string;
  caption: string;
  action: ReactNode;
}) {
  return (
    <>
      <span className="grid gap-1">
        <span className="font-display text-h4 font-semibold text-text-primary group-hover:text-text-link">
          {title}
        </span>
        <span className="text-small text-text-small-strong">{caption}</span>
      </span>
      <span className="flex flex-wrap items-center gap-2 text-small font-semibold text-text-link">
        {action}
      </span>
    </>
  );
}

/** Qualification chips and inline metadata share the same baseline and type ramp. */
const CHIP = "cs-num max-w-full rounded-ds-xs border px-2 py-0.5 text-caption wrap-anywhere";
const QUIET = "cs-report-chip text-caption wrap-anywhere text-text-small-strong tabular-nums";
const TEST = "border-action-subtle-hover bg-surface-selected font-medium text-text-link";
const HOST = "border-warning-edge bg-warning-fill font-medium text-warning-text";
const HOST_LABEL = "Host session · no independent QA";
const HOST_TITLE =
  "Produced in a host session: deterministic prose and arithmetic checks ran, without independent model-provider QA.";
const CRUMB =
  "inline-flex min-h-8 items-center rounded-ds-xs outline-focus-ring hover:text-text-primary focus-visible:outline-2 focus-visible:outline-offset-2 max-[480px]:min-h-11";

/** Library / issuer (its runs) / the page; the last crumb is the page itself. */
function Crumbs({ issuer, current }: { issuer: string | null; current: string }) {
  const after = "before:mr-2 before:text-text-disabled before:content-['/']";
  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="flex min-w-0 flex-wrap items-center gap-x-2 text-small text-text-small-strong">
        <li>
          <a href="/" className={CRUMB}>
            Library
          </a>
        </li>
        {issuer && (
          <li className={cx("flex min-w-0 items-center", after)}>
            <a href="#history" className={cx(CRUMB, "min-w-0 wrap-anywhere")}>
              {issuer}
            </a>
          </li>
        )}
        <li
          aria-current="page"
          className={cx("flex min-w-0 items-center text-text-primary", after)}
        >
          {current}
        </li>
      </ol>
    </nav>
  );
}

function RunProgressLink({ id }: { id: string }) {
  return (
    <a
      className="inline-flex min-h-8 items-center rounded-ds-sm border border-border-control bg-surface-card px-3 text-caption font-medium whitespace-nowrap text-text-small-strong outline-focus-ring transition-colors duration-100 ease-linear hover:bg-surface-subtle hover:text-text-primary focus-visible:outline-2 focus-visible:outline-offset-2 max-[480px]:min-h-11"
      href={`/run/${encodeURIComponent(id)}`}
    >
      Run progress
    </a>
  );
}

/** Inline run facts with chips for the qualifications that apply. */
function FactChips({
  run,
  catalogue,
  ratings,
  facts,
  deliverables = false,
}: {
  run: PublishedRun;
  catalogue: CatalogueRun | undefined;
  ratings: ReturnType<typeof reportIdentity>["ratings"];
  facts: { mode: Mode; preview: boolean; labels: string[] };
  deliverables?: boolean;
}) {
  const hostSession = run.executionMode === "host-session";
  if (deliverables) {
    const route =
      run.pathway && Object.hasOwn(PATHWAYS, run.pathway) ? PATHWAYS[run.pathway]?.label : "";
    const asOf = run.asOf ?? "";
    const date = reportDate(asOf) ? `As of ${periodLabel(asOf, { kind: "as-of" })}` : "";
    const test = facts.preview
      ? "Test preview"
      : facts.mode === "synthetic"
        ? "Synthetic test"
        : "";
    const partial = run.publicationVerified === true && run.assessmentScope === "partial";
    return (
      <ul aria-label="Run facts" className="flex flex-wrap items-center gap-2">
        {test && <li className={cx(CHIP, TEST)}>{test}</li>}
        {hostSession && (
          <li className={cx(CHIP, HOST)} title={HOST_TITLE}>
            {HOST_LABEL}
          </li>
        )}
        {partial && <li className={cx(CHIP, HOST)}>Partial assessment</li>}
        {[route, date].filter(Boolean).map((fact) => (
          <li key={fact} className={QUIET}>
            {fact}
          </li>
        ))}
      </ul>
    );
  }
  const unit = runMoneyUnit(catalogue);
  // A verified publication also names the ticker, and the financial period where it is not the
  // run's own period or as-of date.
  const verified = run.publicationVerified === true;
  const period = catalogue?.period;
  const [pathwayFact, ...restFacts] = [
    runPathway(run, catalogue),
    runTiming(run),
    verified && catalogue?.ticker ? catalogue.ticker : "",
    verified && period && period !== run.period && period !== run.asOf
      ? `Financial period ${periodLabel(period)}`
      : "",
    unit ? unitLabel(unit) : "",
  ];
  const test = facts.preview ? "Test preview" : facts.mode === "synthetic" ? "Synthetic test" : "";
  // A run of a chosen list of modules is not the pathway's whole assessment: the header says so,
  // in the words the run history uses.
  const partial = verified && run.assessmentScope === "partial" ? "Partial assessment" : "";
  return (
    <ul aria-label="Run facts" className="flex flex-wrap items-center gap-2">
      {/* A test run says so first, on the same line as the facts it qualifies. */}
      {test && <li className={cx(CHIP, TEST)}>{test}</li>}
      {hostSession && (
        <li className={cx(CHIP, HOST)} title={HOST_TITLE}>
          {HOST_LABEL}
        </li>
      )}
      {pathwayFact && <li className={QUIET}>{pathwayFact}</li>}
      {partial && <li className={cx(CHIP, HOST)}>{partial}</li>}
      {restFacts.filter(Boolean).map((fact, index) => (
        <li key={`fact-${String(index)}`} className={QUIET}>
          {fact}
        </li>
      ))}
      {ratings.map((rating, index) => (
        <RatingChip key={`rating-${String(index)}`} rating={rating} className={QUIET} />
      ))}
      {facts.labels.map((label, index) => (
        <li key={`label-${String(index)}`} className={cx(CHIP, HOST)}>
          {label}
        </li>
      ))}
      <li className={QUIET}>
        {ratings.length > 0 ? "Ratings entered at run start" : "Ratings not entered"}
      </li>
    </ul>
  );
}

/**
 * The report header on every report page: breadcrumb, the issuer's name large with its sector
 * line, the run's facts as quiet chips, and the section control to the right.
 */
function ReportHeader({
  issuer,
  run,
  catalogue,
  view,
  tab,
  facts,
  runSwitcher,
  utilities,
}: {
  issuer: string;
  run: PublishedRun;
  catalogue: CatalogueRun | undefined;
  view: ReportView;
  tab: Tab;
  facts: { mode: Mode; preview: boolean; labels: string[] };
  runSwitcher: ReactNode;
  utilities: ReactNode;
}) {
  const { sector, ratings, differing } = reportIdentity(catalogue, view.entries);
  return (
    <section aria-labelledby="report-title" className="cs-report-header">
      <div className="cs-report-crumbs">
        <Crumbs issuer={issuer} current={tabs.find(([name]) => name === tab)?.[1] ?? "Runs"} />
      </div>
      <div className="cs-report-identity">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <h1
            id="report-title"
            className="cs-heading font-display text-h1 font-semibold tracking-tight text-balance wrap-anywhere text-text-primary"
          >
            {issuer}
          </h1>
          {runSwitcher}
        </div>
        {tab !== "deliverables" && sector && (
          <p className="text-small text-text-small-strong">{sector}</p>
        )}
      </div>
      <div className="cs-report-facts">
        <FactChips
          run={run}
          catalogue={catalogue}
          ratings={ratings}
          facts={facts}
          deliverables={tab === "deliverables"}
        />
        {tab !== "deliverables" && <DifferingRating differing={differing} />}
      </div>
      <div className="cs-report-sections">
        <ReportNav tab={tab} />
      </div>
      {utilities && <div className="cs-report-utilities">{utilities}</div>}
    </section>
  );
}

/** The header of an address with no published run: the way back and what was asked for. */
function PlainHeader({ issuer }: { issuer: string | null }) {
  return (
    <div className="flex flex-col gap-2.5">
      <Crumbs issuer={null} current={issuer || "Report"} />
      <h1 className="font-display text-h1 font-semibold tracking-tight text-balance wrap-anywhere text-text-primary">
        {issuer ? `${issuer} report` : "Credit report"}
      </h1>
    </div>
  );
}

/** The report's snapshot, or why there is none: the service could not be reached, it answered
 * with an error, or it publishes no report for this address (with the run's record, if any). */
type Loaded =
  | { snapshot: Snapshot | null }
  | { failure: "unreachable" | "failed" }
  | { failure: "unpublished"; run: ConnectedRun | null };

const isNotFound = (failure: unknown) => failure instanceof RequestError && failure.status === 404;

/** A read that failed for a reason other than the service's 404. */
const readFailure = (failure: unknown): Loaded => ({
  failure: failure instanceof TypeError ? "unreachable" : "failed",
});

/** The run record of an address with no report. Only the service's 404 says there is none. */
async function loadUnpublished(signal: AbortSignal, id: string): Promise<Loaded> {
  try {
    return { failure: "unpublished", run: await getRun(id, signal) };
  } catch (failure) {
    if (signal.aborted) throw failure;
    return isNotFound(failure) ? { failure: "unpublished", run: null } : readFailure(failure);
  }
}

/**
 * Maximum wait after the report arrives for the artifact preload to settle, keeping first-paint
 * stillness for normal list responses without letting a hung endpoint stall the report.
 */
const PRELOAD_GRACE_MS = 250;

function waitForPreloadGrace(preload: Promise<unknown>, signal: AbortSignal): Promise<void> {
  if (signal.aborted) return Promise.resolve();
  return new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      signal.removeEventListener("abort", finish);
      resolve();
    };
    const timer = setTimeout(finish, PRELOAD_GRACE_MS);
    signal.addEventListener("abort", finish, { once: true });
    void preload.then(finish, finish);
  });
}

/**
 * Starts loading the report and, when the address opens Audit records, preloads the run's file
 * list in parallel. Waits briefly after the report arrives so a normal list response still renders
 * on first paint, while a hung listing never blocks the report. A failed preload is logged and left
 * to the block, which asks again and shows that the files could not be listed.
 */
async function loadReportPage(signal: AbortSignal, id: string): Promise<Loaded> {
  const route = reportRoute(window.location.hash);
  const preloading = route.tab === "evidence" && opensAuditRecords(route.parts.join("/"));
  const preload = preloading
    ? preloadArtifactList(id, signal).catch((error: unknown) => {
        if (!signal.aborted) {
          console.error("Could not preload the run's model and calculation files", error);
        }
      })
    : undefined;
  const loaded = await loadReport(signal, id);
  if (preload && "snapshot" in loaded) {
    await waitForPreloadGrace(preload, signal);
  }
  return loaded;
}

async function loadReport(signal: AbortSignal, id: string): Promise<Loaded> {
  try {
    return { snapshot: await getSnapshot(signal, id) };
  } catch (failure) {
    if (signal.aborted) throw failure;
    return isNotFound(failure) ? loadUnpublished(signal, id) : readFailure(failure);
  }
}

type Notice = {
  tone: "info" | "warning" | "error";
  title: string;
  text: string;
  actions: ("retry" | "run" | "library")[];
};

function unpublishedNotice(run: ConnectedRun | null): Notice {
  if (!run)
    return {
      tone: "warning",
      title: "No report at this address",
      text: "No published report or run record was found for this address.",
      actions: ["library"],
    };
  if (run.status === "queued" || run.status === "running")
    return {
      tone: "info",
      title: "This run is in progress",
      text: "The report will appear here once it’s published.",
      actions: ["run"],
    };
  if (run.status === "finished")
    return {
      tone: "warning",
      title: "No report is listed for this run",
      text: "The run finished. Check Run progress for the delivery record.",
      actions: ["run", "library"],
    };
  return {
    tone: "warning",
    title: "This run ended without a report",
    text: "Check Run progress to see where the run stopped.",
    actions: ["run", "library"],
  };
}

function failureNotice(loaded: Exclude<Loaded, { snapshot: Snapshot | null }>): Notice {
  if (loaded.failure === "unpublished") return unpublishedNotice(loaded.run);
  if (loaded.failure === "unreachable")
    return {
      tone: "error",
      title: "The report service could not be reached",
      text: "Check that Credit OS is still running on this computer, then try again.",
      actions: ["retry"],
    };
  return {
    tone: "error",
    title: "The report could not be loaded",
    text: "Try again or open Run progress to see the run’s record.",
    actions: ["retry", "run"],
  };
}

function ReportUnavailable({
  loaded,
  id,
  retry,
}: {
  loaded: Exclude<Loaded, { snapshot: Snapshot | null }>;
  id: string;
  retry: () => void;
}) {
  const { tone, title, text, actions } = failureNotice(loaded);
  const links = {
    run: (
      <Button key="run" color="secondary" size="sm" href={`/run/${encodeURIComponent(id)}`}>
        Run progress
      </Button>
    ),
    library: (
      <Button key="library" color="link-gray" size="sm" href="/">
        Back to the library
      </Button>
    ),
  };
  const extraActions = actions
    .filter((name): name is "run" | "library" => name !== "retry")
    .map((name) => links[name]);
  if (tone === "error") {
    return (
      <div className="mt-6">
        <CleanErrorState
          title={title}
          description={text}
          onRetry={actions.includes("retry") ? retry : undefined}
          actions={extraActions.length ? extraActions : undefined}
        />
      </div>
    );
  }
  return (
    <div className="mt-6">
      <InlineLimitation
        tone={tone === "warning" ? "warning" : "scope"}
        role="status"
        ariaLabel={title}
      >
        <div className="flex flex-col gap-1.5">
          <strong className="font-semibold">{title}</strong>
          <p className="m-0">{text}</p>
          {extraActions.length > 0 && (
            <div className="mt-1 flex flex-wrap gap-3">{extraActions}</div>
          )}
        </div>
      </InlineLimitation>
    </div>
  );
}

function ReaderStatus({
  loaded,
  found,
  id,
  retry,
  hidePreviewReason = false,
}: {
  loaded: Loaded | undefined;
  found: boolean;
  id: string;
  retry: () => void;
  hidePreviewReason?: boolean;
}) {
  if (loaded === undefined)
    return (
      <div role="status" className="mt-6 grid gap-5 text-text-secondary">
        <p>Loading report…</p>
        {/* The page's own shape: the name and facts, then the first row's 8 + 4 tiles. */}
        <div aria-hidden="true" className="grid gap-4">
          <div className="h-10 w-1/2 rounded-ds-md bg-surface-subtle" />
          <div className="h-6 w-1/3 rounded-ds-sm bg-surface-subtle" />
          <div className="mt-2 grid grid-cols-12 gap-4">
            <div className="col-span-8 h-72 rounded-ds-lg bg-surface-subtle" />
            <div className="col-span-4 grid gap-4">
              <div className="rounded-ds-lg bg-surface-subtle" />
              <div className="rounded-ds-lg bg-surface-subtle" />
            </div>
          </div>
        </div>
      </div>
    );
  if (!("snapshot" in loaded)) return <ReportUnavailable loaded={loaded} id={id} retry={retry} />;
  return (
    <>
      {!hidePreviewReason && loaded.snapshot?.preview?.reason && (
        <div className="mt-4">
          <Callout title="Test preview">{loaded.snapshot.preview.reason}</Callout>
        </div>
      )}
      {!found && <p className={`mt-6 ${card}`}>No report was published for this run.</p>}
    </>
  );
}

/** A report; Try again on a failed load reads it afresh. */
export function ReportReader({ id, mode }: { id: string; mode: Mode }) {
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => {
    setAttempt((count) => count + 1);
  }, []);
  return <ReportReaderPage key={attempt} id={id} mode={mode} retry={retry} />;
}

function sectionSlot(rest: string[]) {
  const [kind, id] = rest;
  return kind === "section" && rest.length === 2 && id && /^[a-z0-9-]+$/.test(id) ? id : undefined;
}

/** A module's default section, or its output index, records and table, each optional. */
function moduleAddress(rest: string[]) {
  if (sectionSlot(rest)) return { records: false };
  const at = rest.indexOf("records");
  const output = at === 0 ? undefined : rest[0];
  if (at === -1) return { output, records: false };
  return { output, records: true, table: tableTitle(rest[at + 1]) };
}

/** The mounted landmark named by a module address. */
function modulePlace(hash: string) {
  const { tab, parts } = reportRoute(hash);
  if (tab !== "modules") return undefined;
  const rest = parts.slice(1);
  const slot = sectionSlot(rest);
  if (slot) return `module-slot-${slot}`;
  return moduleAddress(rest).records ? "module-records" : undefined;
}

/** A table title from the address; an escape that is not UTF-8 names no table. */
function tableTitle(named: string | undefined) {
  if (!named) return undefined;
  try {
    return decodeURIComponent(named);
  } catch (error) {
    if (!(error instanceof URIError)) throw error;
    return undefined;
  }
}

function reportRoute(hash: string): { tab: Tab; parts: string[] } {
  const [route, ...parts] = hash.slice(1).split("/");
  if (route === "history") return { tab: route, parts };
  if (route === "modules" && parts[0] === "CP-8") return { tab: "changes", parts };
  return { tab: tabs.find(([name]) => name === route)?.[0] ?? "overview", parts };
}

function reportPublication(loaded: Loaded | undefined, id: string) {
  const value = loaded && "snapshot" in loaded ? loaded.snapshot : undefined;
  const found = value && publishedRunForFolder(value.workspace.runs, id);
  const matches = value?.catalogue.real.filter((entry) => entry.id === id);
  const catalogue = matches?.length === 1 ? matches[0] : undefined;
  const run = found?.[1] ?? null;
  return { value, found, run, catalogue, issuer: reportIssuer(run, catalogue, loaded) };
}

function reportIssuer(
  run: PublishedRun | null,
  catalogue: CatalogueRun | undefined,
  loaded: Loaded | undefined,
) {
  if (run) return catalogue?.name || run.issuerHeading || run.issuer;
  return unpublishedIssuer(loaded);
}

function unpublishedIssuer(loaded: Loaded | undefined) {
  if (loaded && "failure" in loaded && loaded.failure === "unpublished")
    return loaded.run?.issuer_name ?? null;
  return null;
}

export function useReportTitle(issuer: string | null, page: string) {
  useEffect(() => {
    document.title = [page, issuer, "Credit OS"].filter(Boolean).join(" — ");
  }, [issuer, page]);
  // The reset runs in a layout cleanup, before the next page's title write (the shell's layout
  // effect or another report page's passive write), so it never overwrites it.
  useLayoutEffect(
    () => () => {
      document.title = "Credit OS";
    },
    [issuer, page],
  );
}

function useReportExportsMeta(value: Snapshot | null | undefined, id: string, mode: Mode) {
  return useMemo(() => reportExportsMeta(value, id, mode), [value, id, mode]);
}

function ReportReaderPage({ id, mode, retry }: { id: string; mode: Mode; retry: () => void }) {
  const load = useCallback((signal: AbortSignal) => loadReportPage(signal, id), [id]);
  const resource = useResource(load);
  const loaded: Loaded | undefined =
    resource.value ?? (resource.error ? { failure: "failed" } : undefined);
  const hash = useSyncExternalStore(listenHash, readHash);
  const { tab, parts } = useMemo(() => reportRoute(hash), [hash]);
  const { value, found, run, catalogue, issuer } = reportPublication(loaded, id);
  useCanStart(false, Boolean(value?.preview));
  const root = useRef<HTMLDivElement>(null);
  const { onTabSuspend, onTabCommit, onTabClearSuspend } = useReportPlace(root, hash, Boolean(run));
  const lazyTab = tab !== "overview" && tab !== "deliverables";
  useLayoutEffect(() => {
    if (!lazyTab || !value || !found) onTabClearSuspend();
  }, [lazyTab, value, found, onTabClearSuspend]);
  const exportId = exportRoute(hash);
  useLayoutEffect(() => {
    preloadChunk(exportId !== undefined ? loadReportExportRoute : TAB_LOADERS[tab]);
  }, [tab, exportId]);
  const exports = useReportExportsMeta(value, id, mode);
  const [exportTitle, setExportTitle] = useState<{
    exportId: ExportId | null;
    issuer: string | null;
    page: string;
  } | null>(null);
  const activeExportTitle =
    exportId !== undefined && exportTitle?.exportId === exportId ? exportTitle : null;
  const historyState: unknown = window.history.state;
  const autoPrint =
    exportId !== undefined &&
    typeof historyState === "object" &&
    historyState !== null &&
    "reportPrintOnReady" in historyState &&
    historyState.reportPrintOnReady === true;
  const reportPage = run ? readerPageName(tab, parts, run.pathway, run) : "Credit report";
  const page = exportId === undefined ? reportPage : (activeExportTitle?.page ?? "PDF preview");
  useReportTitle(exportId === undefined ? issuer : (activeExportTitle?.issuer ?? null), page);
  useRegisterQuickItems(run && exportId === undefined ? REPORT_QUICK_ITEMS : EMPTY_QUICK_ITEMS);
  if (exportId !== undefined)
    return (
      <div ref={root}>
        <Suspense
          fallback={
            <div role="status" className="mt-6 text-small text-text-small-strong">
              Loading PDF preview…
            </div>
          }
        >
          <ReportExportRoute
            snapshot={value}
            folder={id}
            mode={mode}
            exportId={exportId}
            autoPrint={autoPrint}
            onTitle={setExportTitle}
          >
            <ReaderStatus
              loaded={loaded}
              found={Boolean(found)}
              id={id}
              retry={retry}
              hidePreviewReason
            />
          </ReportExportRoute>
        </Suspense>
      </div>
    );
  return (
    <div ref={root} className="cs-card-grid mx-auto grid w-full max-w-[96rem] min-w-0">
      {!run && <PlainHeader issuer={issuer} />}
      <ReaderStatus
        loaded={loaded}
        found={Boolean(found)}
        id={id}
        retry={retry}
        hidePreviewReason={
          tab === "deliverables" &&
          !previewQualification(
            value?.preview?.reason ?? "",
            [id, found?.[0] ?? ""],
            run?.pathway ?? null,
          )
        }
      />
      {value && found && (
        <ReportPage
          key={found[0]}
          snapshot={value}
          run={found[1]}
          routeKey={found[0]}
          parts={parts}
          tab={tab}
          mode={mode}
          catalogue={catalogue}
          issuer={issuer ?? found[1].issuer}
          exports={exports}
          onTabSuspend={onTabSuspend}
          onTabCommit={onTabCommit}
        />
      )}
    </div>
  );
}
