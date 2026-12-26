import { Children, isValidElement, useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { BarChartSquare02 } from "@untitledui/icons";
import { Alert } from "@/components/alert/Alert";
import { useDrawerSnapshot } from "@/components/application/slideout-menus/slideout-menu";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { displayNumber } from "@/utils/displayNumber";
import { AskInResearchNotes, useHasIq } from "../../../clean-sheet/CleanShell";
import { CleanEmptyState, CleanErrorState } from "../../../clean-sheet/Limitations";
import { PageHeader } from "../../../shell/PageHeader";
import { serviceText } from "../api";
import { scrollRegion } from "../report/overview/useFrameWidth";
import { finishSurfaceReturn, useSurfaceReturn, useSurfaceSelection } from "../selectionReturn";
import { useCanStart } from "../startAction";
import { useResource } from "../useResource";
import { ChartsCompareLens } from "./ChartsCompareLens";
import { CreditRiskLens } from "./CreditRiskLens";
import { filterAst, withoutField } from "./FilterDrawer";
import { IssuerNameLink } from "../IssuerNameLink";
import { IssuerDetailsButton } from "./IssuerDetailsButton";
import { IssuerInspector, TraceDrawer } from "./IssuerInspector";
import {
  LinkBtn,
  MonitorLens,
  ratio,
  rvText,
  SUMMARY_COLS,
  SUMMARY_GROUPS,
  type SummaryProps,
  toggleKey,
  written,
} from "./MonitorLens";
import { useSavedViewState } from "./SavedViewsMenu";
import { sameSort } from "./screenerPacks";
import { DEFAULT_SELECTION, ScopeBar, selectorKey } from "./ScopeBar";
import { QualitativeLens } from "./QualitativeLens";
import type { HeatmapMode } from "./screenerHeatmap";
import { ScreenerLens } from "./ScreenerLens";
import { WatchlistManager } from "./WatchlistManager";
import {
  ALL_COVERAGE,
  CoverageHttpError,
  fetchCoverageMeta,
  issuerWithRevisionRecovery,
  listViews,
  monitorQuerySpec,
  queryWithRevisionRecovery,
} from "./workbenchApi";
import type {
  CoverageEnvelope,
  HeatmapCell,
  LocalTrace,
  MetaPayload,
  QueryRow,
  SavedViewV2,
} from "./workbenchTypes";

function asHttpError(error: unknown) {
  if (error instanceof CoverageHttpError) return error;
  throw error;
}

const loadMeta = (signal: AbortSignal) => fetchCoverageMeta(signal).catch(asHttpError);

function Pending({
  value,
  error,
  retry,
}: {
  value?: CoverageHttpError;
  error: string;
  retry: () => void;
}) {
  if (!error && !value)
    return (
      <div role="status" aria-label="Loading coverage" className="cs-cov-card">
        <Skeleton lines={6} />
      </div>
    );
  const title = value?.busy ? "Coverage is busy" : "Coverage could not be loaded";
  return (
    <>
      {value?.expired && <Alert tone="warning" title="Coverage snapshot expired" />}
      <CleanErrorState
        title={value?.expired ? "Refresh coverage to continue" : title}
        onRetry={retry}
        retryLabel="Retry"
      />
    </>
  );
}

type CheckedIssuers = [Set<string>, React.Dispatch<React.SetStateAction<Set<string>>>];
type CoverageReturn = NonNullable<ReturnType<typeof useSurfaceReturn>["view"]>;
type ScreenSource = { id: string; revision: string };

function activeScreen(toolbar: ReactNode): ScreenSource | undefined {
  // The toolbar already carries the displayed snapshot used by the collection controls.
  if (!isValidElement<{ children?: ReactNode }>(toolbar)) return;
  const manager = Children.toArray(toolbar.props.children).find(
    (item) => isValidElement(item) && item.type === WatchlistManager,
  );
  if (
    !isValidElement<{ displayedView: { copiedFromId?: string; copiedFromRevisionToken?: string } }>(
      manager,
    )
  )
    return;
  const { copiedFromId: id, copiedFromRevisionToken: revision } = manager.props.displayedView;
  if (id && revision) return { id, revision };
}

function tablePosition(table: HTMLTableElement) {
  const wrapper = table.parentElement;
  const scrolls = wrapper && wrapper.scrollHeight > wrapper.clientHeight;
  const host = scrolls ? wrapper : window;
  const top = scrolls ? wrapper.getBoundingClientRect().top + (table.tHead?.offsetHeight ?? 0) : 0;
  return { host, top, rows: Array.from(table.querySelectorAll<HTMLElement>("[data-return-row]")) };
}

function MonitorSummary(
  p: SummaryProps & {
    checked: CheckedIssuers;
    screen?: ScreenSource;
    returning?: CoverageReturn;
  },
) {
  const { data, issuer, periodKey, showRec, onIssuer, onTrace, onOpenScreener } = p;
  const hasIq = useHasIq();
  const [selected, setSelected] = p.checked;
  const [collapsed, setCollapsed] = useState(false);
  const order = p.returning?.rowOrder;
  const byKey = order && new Map(data.rows.map((row) => [row.key, row]));
  const rows = (order && byKey ? order.flatMap((key) => byKey.get(key) ?? []) : data.rows).slice(
    0,
    15,
  );
  const handoff = useSurfaceSelection(hasIq);
  const table = useRef<HTMLTableElement>(null);
  const lastFocus = useRef<string>(undefined);
  useEffect(() => {
    const node = table.current;
    const view = p.returning;
    if (!node || !view || !finishSurfaceReturn(node, view)) return;
    const { rows, host, top } = tablePosition(node);
    const scroll = view.scrollPosition;
    const anchor = rows.find((row) => row.dataset.returnRow === scroll?.anchorRowKey);
    if (anchor && scroll) {
      const delta = anchor.getBoundingClientRect().top - top - scroll.anchorOffsetPx;
      if (delta) host.scrollBy(0, delta);
    }
  }, [p.returning, data.rows]);
  const selectedKey = issuer ?? (selected.size === 1 ? selected.values().next().value : undefined);
  const selectedName = data.rows.find(({ key }) => key === selectedKey)?.name?.trim();
  const { cohortStats: stats, cohortTraceId: traceId, excludedCounts: ex } = data;
  const cols = showRec ? [...SUMMARY_COLS, "Proposed"] : SUMMARY_COLS;
  const toggleRow = (k: string) => {
    setSelected((s) => toggleKey(s, k));
  };
  const ask = () => {
    const node = table.current;
    const source = p.screen;
    const members = data.rows.filter(
      (row) => selected.has(row.key) || (!selected.size && row.key === issuer),
    );
    const first = members[0];
    if (!node || !source || !first) return;
    const { rows: visibleRows, top } = tablePosition(node);
    const anchor = visibleRows.find((row) => row.getBoundingClientRect().bottom > top);
    const scrollPosition = {
      anchorRowKey: anchor?.dataset.returnRow ?? null,
      anchorOffsetPx: anchor ? anchor.getBoundingClientRect().top - top : 0,
    };
    const rowId = lastFocus.current ?? first.key;
    const subject = members.find((row) => row.key === rowId) ?? first;
    void handoff.ask(async () => {
      const screen = (await listViews())?.find(
        ({ id, revisionToken }) => id === source.id && revisionToken === source.revision,
      );
      if (!screen?.selectionCreateOperationId) return;
      return {
        kind: "coverage",
        request: {
          sourceRef: screen.id,
          operationId: screen.selectionCreateOperationId,
          expectedSourceRevision: screen.revisionToken,
          memberChoices: members.map((row) => ({
            issuerId: row.issuerKey ?? row.key,
            instrumentIds: [],
          })),
          subjectIssuerId: subject.issuerKey ?? subject.key,
          returnContext: {
            originatingRoute: "/coverage",
            focusTarget: { role: "row", rowId },
            scrollPosition,
          },
        },
      };
    });
  };
  return (
    <section className="cs-cov-card min-w-0" aria-label="Scope summary">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 aria-live="polite" className="text-base font-semibold text-text-primary tabular-nums">
          {data.totalCount} {data.totalCount === 1 ? "issuer" : "issuers"} in scope
        </h2>
        <p className="text-small text-text-small-strong tabular-nums">
          Showing {rows.length} · Excluded {ex.unverified} unverified, {ex.preview} preview,{" "}
          {ex.missing} missing
        </p>
        {selected.size > 0 && (
          <span className="inline-flex items-center gap-2 text-small text-text-small-strong tabular-nums">
            {selected.size} selected
            <Button size="sm" color="tertiary" onPress={setSelected.bind(null, new Set())}>
              Clear selection
            </Button>
          </span>
        )}
        <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
          {handoff.enabled ? (
            <Button
              size="sm"
              color="secondary"
              onPress={ask}
              isDisabled={handoff.busy || !p.screen || (!selected.size && !issuer)}
            >
              Ask in IQ
            </Button>
          ) : hasIq && !handoff.loading ? (
            <AskInResearchNotes
              issuer={selectedName}
              prompt={
                selectedName
                  ? `What risks should I review in Coverage for ${selectedName}?`
                  : "What credit risks should I look for when reviewing Coverage?"
              }
            />
          ) : null}
          {onOpenScreener && <LinkBtn onPress={onOpenScreener}>Open full screener →</LinkBtn>}
          <Button
            size="sm"
            color="tertiary"
            aria-expanded={!collapsed}
            onPress={setCollapsed.bind(null, !collapsed)}
          >
            {collapsed ? "Show table" : "Hide table"}
          </Button>
          {traceId && (
            <Button size="sm" color="tertiary" onPress={onTrace.bind(null, traceId)}>
              Cohort trace
            </Button>
          )}
        </div>
      </div>
      {handoff.error && <Alert tone="warning" title={handoff.error} />}
      {!collapsed && stats && stats.count >= 3 && (
        <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-text-small-strong">
          <span>Net leverage vs cohort median</span>
          <ul aria-label="Position vs cohort median" className="flex flex-wrap gap-x-3">
            <li>△ Above</li>
            <li>○ At</li>
            <li>▽ Below</li>
          </ul>
        </div>
      )}
      <div
        className="cs-cov-table-wrap"
        {...scrollRegion(true, "Scope summary table")}
        hidden={collapsed}
      >
        <table
          ref={table}
          onFocusCapture={({ target }) => {
            const row = target.closest<HTMLElement>("[data-return-row]");
            if (row) lastFocus.current = row.dataset.returnRow;
          }}
          className="cs-cov-table cs-cov-summary tabular-nums"
          aria-label="Monitor Summary Table"
        >
          <thead>
            <tr>
              {SUMMARY_GROUPS.map(([t, s]) => (
                <th key={t} scope="colgroup" colSpan={s}>
                  {t}
                </th>
              ))}
              {showRec && <th scope="colgroup">Recommendation</th>}
            </tr>
            <tr>
              {cols.map((h) => (
                <th key={h} scope="col">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr
                key={row.key}
                data-return-row={row.key}
                tabIndex={-1}
                className={row.key === issuer ? "bg-surface-selected" : undefined}
                aria-current={row.key === issuer || undefined}
              >
                <td>
                  <label className="inline-flex size-8 cursor-pointer items-center justify-center">
                    <span className="sr-only">Select {written(row.name)}</span>
                    <input
                      type="checkbox"
                      className="size-4 cursor-pointer accent-current"
                      checked={selected.has(row.key)}
                      onChange={toggleRow.bind(null, row.key)}
                    />
                  </label>
                </td>
                <th scope="row" className="wrap-anywhere whitespace-normal">
                  <span className="inline-flex flex-wrap items-center gap-1">
                    <IssuerNameLink name={written(row.name)} folder={row.runFolder} />
                    <IssuerDetailsButton
                      name={written(row.name)}
                      onOpen={(e) => {
                        onIssuer(row.key, { target: e.currentTarget });
                      }}
                    />
                  </span>
                </th>
                <td>{serviceText(row.runAsOf || "–")}</td>
                <td>{written(row.composite === "NR" ? null : row.composite)}</td>
                <td>{ratio(row, periodKey, "netLeverage", stats)}</td>
                <td>{ratio(row, periodKey, "interestCover")}</td>
                <td>{rvText(row.rv?.mid_3y_dm, "bps")}</td>
                <td>{rvText(row.rv?.["Δ1M"], "pts")}</td>
                {showRec && (
                  <td>
                    {serviceText(row.status === "proposed" ? row.finalRecommendation || "–" : "–")}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
          {stats && stats.count >= 3 && (
            <tfoot className="border-t border-border-hairline">
              <tr>
                <th scope="row" colSpan={4}>
                  Cohort median · n = {stats.count}
                </th>
                <td className="px-3 text-right">
                  {serviceText(displayNumber(stats.median, "x", "grid"))}
                </td>
                <td colSpan={showRec ? 4 : 3} />
              </tr>
            </tfoot>
          )}
        </table>
      </div>
    </section>
  );
}

type WorkbenchEntry = {
  readOnly?: boolean;
  initialIssuerKey?: string | null;
  initialSearch?: URLSearchParams;
};

type ViewState = ReturnType<typeof useSavedViewState>;
type MonitorQueryResult = NonNullable<Awaited<ReturnType<typeof queryWithRevisionRecovery>>> & {
  baseKey: string;
  queryMode: "issuers" | "instruments";
  selection: ViewState["selection"];
  activeSort: ViewState["screener"]["sort"] | undefined;
  refreshed: boolean;
};

function buildQuerySpec(
  snapshotRevision: string,
  selection: ViewState["selection"],
  periodKey: string | null,
  queryMode: "issuers" | "instruments",
  activeSort: ViewState["screener"]["sort"] | undefined,
) {
  return monitorQuerySpec(snapshotRevision, {
    scope: selection.scope.selector,
    recommendationReference: selection.reference.selector,
    periodKey,
    mode: queryMode === "instruments" ? queryMode : undefined,
    sort: activeSort,
    filter: filterAst({ ...selection.filters, heatmap: undefined }),
  });
}

function derivePendingFlags(
  okValue: MonitorQueryResult | undefined,
  baseKey: string,
  queryMode: "issuers" | "instruments",
  snapshotRevision: string,
  activeSort: ViewState["screener"]["sort"] | undefined,
  selection: ViewState["selection"],
) {
  const result =
    okValue?.baseKey === baseKey && okValue.queryMode === queryMode ? okValue : undefined;
  const modePending = Boolean(
    okValue && okValue.baseKey === baseKey && okValue.queryMode !== queryMode,
  );
  const revisionPending = Boolean(result && result.snapshotRevision !== snapshotRevision);
  const viewPending =
    modePending || revisionPending || Boolean(result && !sameSort(result.activeSort, activeSort));
  const updating = viewPending || Boolean(result && result.selection !== selection);
  return { result, modePending, viewPending, updating };
}

function deriveMonitorState({
  value,
  error,
  meta,
  baseKey,
  queryMode,
  activeSort,
  selection,
  lens,
  issuer,
}: {
  value: MonitorQueryResult | CoverageHttpError | undefined;
  error: string;
  meta: CoverageEnvelope<MetaPayload>;
  baseKey: string;
  queryMode: "issuers" | "instruments";
  activeSort: ViewState["screener"]["sort"] | undefined;
  selection: ViewState["selection"];
  lens: ViewState["lens"];
  issuer: ViewState["selection"]["filters"]["leaves"][number] | undefined;
}) {
  const okValue = !error && !(value instanceof CoverageHttpError) ? value : undefined;
  const pending = derivePendingFlags(
    okValue,
    baseKey,
    queryMode,
    meta.snapshotRevision,
    activeSort,
    selection,
  );
  const { result, modePending } = pending;
  const { data, snapshotRevision, warnings = [] } = result ?? {};
  return {
    ...pending,
    showScreener: lens === "screener" && Boolean(result || modePending),
    data,
    snapshotRevision,
    warnings,
    rows: data?.rows ?? [],
    failure: value instanceof CoverageHttpError ? value : undefined,
    linked: issuer?.op === "eq" && typeof issuer.value === "string" ? issuer.value : null,
  };
}

function topPeers(rows: NonNullable<MonitorQueryResult["data"]>["rows"]) {
  return Array.from(
    new Map(rows.map((r) => [r.issuerKey ?? r.key, { ...r, key: r.issuerKey ?? r.key }])).values(),
  ).slice(0, 15);
}

function useMonitorQuery({
  initialMeta,
  readOnly,
  linkedIssuer,
  initialSearch,
  initialView,
}: {
  initialMeta: CoverageEnvelope<MetaPayload>;
  readOnly: boolean;
  linkedIssuer: string | undefined;
  initialSearch?: URLSearchParams;
  initialView?: SavedViewV2;
}) {
  const revision = useRef(initialMeta.snapshotRevision);
  const revisionEpoch = useRef(0);
  const [meta, setMeta] = useState(initialMeta);
  const refreshedNotice = useRef(false);
  const preview = meta.data.runStates.includes("Test preview");
  const view = useSavedViewState(
    meta.data,
    linkedIssuer,
    readOnly || preview,
    initialSearch,
    initialView,
  );
  const { selection, lens, screenerMode, unsupported } = view;
  const screen = activeScreen(view.scopeBar.toolbarExtra);
  const queryMode = lens === "screener" ? screenerMode : "issuers";
  const rawSort = lens === "screener" || screen ? view.screener.sort : undefined;
  const [activeSort, setActiveSort] = useState(rawSort);
  const effectiveSort = sameSort(activeSort, rawSort) ? activeSort : rawSort;
  if (effectiveSort !== activeSort) setActiveSort(effectiveSort);
  const baseKey = JSON.stringify([
    selection.scope,
    selection.reference,
    view.revisions,
    selection.period,
    withoutField(selection.filters, "heatmap"),
  ]);
  const { selector: period } = selection.period;
  const issuer = selection.filters.leaves.find((leaf) => leaf.field === "issuer.key");
  const periodKey = period.kind === "group" ? period.key : null;
  const refreshRevision = useCallback((next: string, freshMeta?: CoverageEnvelope<MetaPayload>) => {
    if (next !== revision.current) {
      revision.current = next;
      revisionEpoch.current += 1;
      setMeta((cur) => freshMeta ?? { ...cur, snapshotRevision: next });
    } else if (freshMeta) setMeta(freshMeta);
    return true;
  }, []);
  const loadQuery = useCallback(
    async (signal: AbortSignal) => {
      if (unsupported) return undefined;
      const snapshotRevision = revision.current;
      let expectedEpoch = revisionEpoch.current;
      const onRefresh = (next: string, freshMeta?: CoverageEnvelope<MetaPayload>) => {
        if (revisionEpoch.current !== expectedEpoch) return false;
        refreshRevision(next, freshMeta);
        expectedEpoch = revisionEpoch.current;
        return true;
      };
      const spec = buildQuerySpec(snapshotRevision, selection, periodKey, queryMode, effectiveSort);
      const cellFilter = selection.filters.heatmap ? filterAst(selection.filters) : null;
      let reply = await queryWithRevisionRecovery(spec, cellFilter, onRefresh, signal).catch(
        asHttpError,
      );
      // A scope or revision change can remove the field used by the previous Screener sort.
      if (
        effectiveSort &&
        reply instanceof CoverageHttpError &&
        reply.message === "field_not_available"
      ) {
        expectedEpoch = revisionEpoch.current;
        reply = await queryWithRevisionRecovery(
          { ...spec, snapshotRevision: revision.current, sort: undefined },
          cellFilter,
          onRefresh,
          signal,
        ).catch(asHttpError);
      }
      if (reply instanceof CoverageHttpError) return reply;
      signal.throwIfAborted();
      let refreshed = false;
      if (revisionEpoch.current === expectedEpoch) {
        if (revision.current !== reply.snapshotRevision) refreshRevision(reply.snapshotRevision);
        refreshed = refreshedNotice.current || snapshotRevision !== reply.snapshotRevision;
        refreshedNotice.current = false;
      }
      return { ...reply, baseKey, queryMode, selection, activeSort: effectiveSort, refreshed };
    },
    [selection, baseKey, periodKey, queryMode, effectiveSort, refreshRevision, unsupported],
  );
  const { value, error, retry } = useResource(loadQuery, { keepPreviousValue: true });
  const reloadRevision = useCallback<typeof refreshRevision>(
    (next, freshMeta) => {
      refreshedNotice.current = true;
      const refreshed = refreshRevision(next, freshMeta);
      retry();
      return refreshed;
    },
    [refreshRevision, retry],
  );
  const getRevision = useCallback(() => revision.current, []);
  const getRevisionEpoch = useCallback(() => revisionEpoch.current, []);
  const markRefreshed = useCallback(() => {
    refreshedNotice.current = true;
  }, []);
  return {
    meta,
    preview,
    view,
    screen,
    queryMode,
    activeSort: effectiveSort,
    baseKey,
    issuer,
    periodKey,
    refreshRevision,
    value,
    error,
    retry,
    reloadRevision,
    getRevision,
    getRevisionEpoch,
    markRefreshed,
  };
}

type MonitorQuery = ReturnType<typeof useMonitorQuery>;
type MonitorState = ReturnType<typeof deriveMonitorState>;

function useMonitorInspector({
  linkedIssuer,
  getRevision,
  markRefreshed,
  snapshotRevision,
  scope,
  recRef,
  periodKey,
  showRec,
  rows,
  failure,
  error,
  refreshRevision,
  retry,
}: {
  linkedIssuer: string | undefined;
  getRevision: () => string;
  markRefreshed: () => void;
  snapshotRevision: string | undefined;
  scope: ViewState["selection"]["scope"]["selector"];
  recRef: ViewState["selection"]["reference"]["selector"];
  periodKey: string | null;
  showRec: boolean;
  rows: NonNullable<MonitorQueryResult["data"]>["rows"];
  failure: CoverageHttpError | undefined;
  error: string;
  refreshRevision: (next: string, freshMeta?: CoverageEnvelope<MetaPayload>) => boolean;
  retry: () => void;
}) {
  const [inspector, setInspector] = useState(linkedIssuer || null);
  const autoRecovered = useRef<string | null>(null);
  const [trace, setTrace] = useState<{
    id: string;
    revision: string;
    localTrace?: LocalTrace;
    insideInspector?: boolean;
  } | null>(null);
  const { snapshot: shownTrace, clear: clearTrace } = useDrawerSnapshot(trace);
  const loadIssuer = useCallback(
    (signal: AbortSignal) => {
      if (!inspector || !snapshotRevision) return Promise.resolve(undefined);
      const onRefresh = (next: string, m?: CoverageEnvelope<MetaPayload>) => {
        refreshRevision(next, m);
        if (autoRecovered.current === inspector) return false;
        autoRecovered.current = inspector;
        markRefreshed();
        retry();
        return true;
      };
      const opts = { snapshotRevision: getRevision() || snapshotRevision, scope, recRef };
      return issuerWithRevisionRecovery(inspector, opts, onRefresh, signal);
    },
    [
      inspector,
      snapshotRevision,
      scope,
      recRef,
      refreshRevision,
      retry,
      getRevision,
      markRefreshed,
    ],
  );
  const onRetry = () => {
    autoRecovered.current = null;
    if (!failure && !error && getRevision() === snapshotRevision) return false;
    if (!failure && !error) markRefreshed();
    retry();
    return true;
  };
  const openTrace = (id: string, insideInspector: boolean) => {
    if (snapshotRevision) setTrace({ id, revision: snapshotRevision, insideInspector });
  };
  const drawer = shownTrace && (
    <TraceDrawer
      isOpen={trace !== null}
      traceId={shownTrace.id}
      snapshotRevision={shownTrace.revision}
      localTrace={shownTrace.localTrace}
      issuerInHeading={Boolean(shownTrace.localTrace)}
      peers={rows}
      onClose={setTrace.bind(null, null)}
      onDismissed={clearTrace}
    />
  );
  const dw = {
    isOpen: inspector !== null,
    load: loadIssuer,
    periodKey,
    showRec,
    peers: topPeers(rows),
    onClose: () => {
      autoRecovered.current = null;
      setInspector(null);
    },
    onPeer: setInspector,
    queryError: failure?.message || error,
    onRetry,
    onTrace: (id: string) => {
      openTrace(id, true);
    },
    overlay: shownTrace?.insideInspector ? drawer : null,
  };
  return {
    inspector,
    setInspector,
    setTrace,
    openTrace: (id: string) => {
      openTrace(id, false);
    },
    drawer: shownTrace?.insideInspector ? null : drawer,
    dw,
  };
}

function MonitorBanners({
  updating,
  viewPending,
  preview,
  refreshed,
  warnings,
}: {
  updating: boolean;
  viewPending: boolean;
  preview: boolean;
  refreshed: boolean;
  warnings: readonly string[];
}) {
  return (
    <>
      {updating && (
        <Alert tone="info" title={viewPending ? "Updating view…" : "Updating issuer filter…"} />
      )}
      {preview && (
        <p role="note" className="text-small text-text-small-strong">
          Test preview uses retained test data. Run actions are unavailable.
        </p>
      )}
      {refreshed && <Alert tone="info" title="Coverage snapshot refreshed" />}
      {warnings.map((warning) => (
        <Alert key={warning} tone="warning" title={serviceText(warning)} />
      ))}
    </>
  );
}

function MonitorEmptyState({
  workspaceEmpty,
  canStart,
  onClear,
}: {
  workspaceEmpty: boolean;
  canStart: boolean;
  onClear: () => void;
}) {
  const libraryAction = canStart
    ? { label: "Start a run", href: "/start" }
    : { label: "Open the Library", href: "/" };
  return (
    <CleanEmptyState
      title={workspaceEmpty ? "No published runs yet" : "No issuers match current filters"}
      description={
        workspaceEmpty ? "Coverage fills in as runs are published." : "Change or clear the filters."
      }
      action={workspaceEmpty ? libraryAction : { label: "Clear all", onPress: onClear }}
      icon={BarChartSquare02}
    />
  );
}

function collectiveCacheKey(
  rev: string,
  queryMode: "issuers" | "instruments",
  periodKey: string | null,
  recKey: string,
  refWatchlistRev: number | undefined,
) {
  return `${rev}|${queryMode}|${periodKey ?? ""}|${recKey}|${String(refWatchlistRev ?? "")}`;
}

function useCollectiveCohort({
  mode,
  onMode,
  q,
  rows,
  updating,
}: {
  mode: HeatmapMode;
  onMode: (next: HeatmapMode) => void;
  q: MonitorQuery;
  rows: readonly QueryRow[];
  updating: boolean;
}) {
  const { view, meta, queryMode, periodKey, getRevision, getRevisionEpoch, reloadRevision } = q;
  const { selection, lens, unsupported } = view;
  const recRef = selection.reference.selector;
  const recKey = selectorKey(recRef);
  const refWatchlistRev = view.revisions[1];
  const narrowed = selection.scope.selector.kind !== "all" || Boolean(filterAst(selection.filters));
  const needCollective = lens === "screener" && mode === "collective" && !unsupported && narrowed;
  const collectiveKey = collectiveCacheKey(
    meta.snapshotRevision,
    queryMode,
    periodKey,
    recKey,
    refWatchlistRev,
  );
  const [cache, setCache] = useState<ReadonlyMap<string, readonly QueryRow[]>>(() => new Map());
  const [err, setErr] = useState<{ key: string; message: string } | null>(null);
  if (err && (!needCollective || err.key !== collectiveKey)) setErr(null);
  const cached = needCollective ? cache.get(collectiveKey) : undefined;
  const error = needCollective && err?.key === collectiveKey ? err.message : null;
  const loading = needCollective && !cached && error === null;
  const resolvedRows = cached ?? [];
  let collectiveRows: readonly QueryRow[] | undefined;
  if (mode === "collective") {
    if (narrowed) collectiveRows = resolvedRows;
    else collectiveRows = updating ? (cache.get(collectiveKey) ?? []) : rows;
  }

  useEffect(() => {
    if (!needCollective || cached || error !== null) return;
    const startRev = getRevision();
    if (startRev !== meta.snapshotRevision) return;
    const startEpoch = getRevisionEpoch();
    const controller = new AbortController();
    let handoff = false;
    const onRefresh = (next: string, freshMeta?: CoverageEnvelope<MetaPayload>) => {
      if (getRevisionEpoch() !== startEpoch) {
        handoff = getRevision() !== startRev;
        return false;
      }
      reloadRevision(next, freshMeta);
      if (next !== startRev) {
        handoff = true;
        return false;
      }
      return true;
    };
    const spec = monitorQuerySpec(startRev, {
      scope: ALL_COVERAGE,
      recommendationReference: recRef,
      periodKey,
      mode: queryMode === "instruments" ? queryMode : undefined,
      filter: null,
    });
    void queryWithRevisionRecovery(spec, null, onRefresh, controller.signal)
      .then((reply) => {
        if (controller.signal.aborted || getRevisionEpoch() !== startEpoch) return;
        if (reply.snapshotRevision !== startRev) reloadRevision(reply.snapshotRevision);
        const resolvedKey = collectiveCacheKey(
          reply.snapshotRevision,
          queryMode,
          periodKey,
          recKey,
          refWatchlistRev,
        );
        setCache((prev) => {
          const prefix = `${reply.snapshotRevision}|`;
          const next = new Map<string, readonly QueryRow[]>();
          for (const [k, v] of prev) {
            if (k.startsWith(prefix)) next.set(k, v);
          }
          next.set(resolvedKey, reply.data.rows);
          return next;
        });
        setErr(null);
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted || handoff || getRevision() !== startRev) return;
        const raw = cause instanceof Error ? cause.message.trim() : "";
        const message = raw.length > 0 ? raw : "Coverage cohort could not be loaded.";
        setErr({ key: collectiveKey, message });
      });
    return () => {
      controller.abort();
    };
  }, [
    needCollective,
    cached,
    error,
    collectiveKey,
    meta.snapshotRevision,
    getRevision,
    getRevisionEpoch,
    reloadRevision,
    recRef,
    recKey,
    periodKey,
    queryMode,
    refWatchlistRev,
  ]);

  const retry = () => {
    setErr(null);
  };

  return { mode, onMode, rows: collectiveRows, loading, error, retry };
}

type CollectiveHeatmap = ReturnType<typeof useCollectiveCohort>;

function MonitorScreenerPanel({
  q,
  state,
  heatmap,
  onIssuer,
}: {
  q: MonitorQuery;
  state: MonitorState;
  heatmap: CollectiveHeatmap;
  onIssuer: (key: string) => void;
}) {
  const { view, meta, periodKey, reloadRevision } = q;
  const { selection, screenerMode } = view;
  const { data, rows, updating, linked } = state;
  return (
    <ScreenerLens
      rows={rows}
      totalCount={data?.totalCount ?? 0}
      cohortStats={data?.cohortStats ?? null}
      unavailableFields={data?.unavailableFields}
      loading={updating}
      snapshotRevision={meta.snapshotRevision}
      scope={selection.scope.selector}
      recommendationReference={selection.reference.selector}
      periodKey={periodKey}
      filter={filterAst(selection.filters)}
      mode={screenerMode}
      key={view.seq}
      {...view.screener}
      heatmapMode={heatmap.mode}
      onHeatmapMode={heatmap.onMode}
      collectiveRows={heatmap.rows}
      collectiveLoading={heatmap.loading}
      collectiveError={heatmap.error}
      onRetryCollective={heatmap.retry}
      selectedIssuer={linked}
      onRevisionRefresh={reloadRevision}
      onIssuer={onIssuer}
    />
  );
}

function MonitorLensContent({
  q,
  state,
  heatmap,
  canStart,
  showRec,
  checked,
  returning,
  toggleHeatmap,
  onIssuer,
  onTrace,
  onOpenLocalTrace,
}: {
  q: MonitorQuery;
  state: MonitorState;
  heatmap: CollectiveHeatmap;
  canStart: boolean;
  showRec: boolean;
  checked: CheckedIssuers;
  returning?: CoverageReturn;
  toggleHeatmap: (cell: HeatmapCell) => void;
  onIssuer: (key: string) => void;
  onTrace: (id: string) => void;
  onOpenLocalTrace: (id: string, revision: string, localTrace?: LocalTrace) => void;
}) {
  const { view, meta, periodKey, error, retry, reloadRevision, getRevision } = q;
  const { selection, setSelection, lens, setLens, unsupported } = view;
  const { result, data, rows, failure, showScreener, linked } = state;
  const scope = selection.scope.selector;
  const recRef = selection.reference.selector;
  if (unsupported) return <Alert tone="info" title={unsupported} />;
  if (showScreener)
    return <MonitorScreenerPanel q={q} state={state} heatmap={heatmap} onIssuer={onIssuer} />;
  if (!data) return <Pending value={failure} error={error} retry={retry} />;
  if (data.rows.length === 0 && (!data.portfolioSummary || filterAst(selection.filters))) {
    return (
      <MonitorEmptyState
        workspaceEmpty={meta.data.totalCount === 0}
        canStart={canStart}
        onClear={setSelection.bind(null, DEFAULT_SELECTION)}
      />
    );
  }
  if (lens === "charts_compare" && result) {
    return (
      <ChartsCompareLens
        context={{ scope, recommendationReference: recRef }}
        getRevision={getRevision}
        snapshotRevision={meta.snapshotRevision}
        cohortRevision={result.snapshotRevision}
        rows={rows}
        selectedKeys={checked[0]}
        reloadRevision={reloadRevision}
        periodKey={periodKey}
        marketOnly={result.data.excludedCounts.marketOnly}
        onIssuer={onIssuer}
        onTrace={onTrace}
      />
    );
  }
  if (lens === "credit_risk" && result) {
    return (
      <CreditRiskLens
        rows={rows}
        snapshotRevision={result.snapshotRevision}
        onIssuer={onIssuer}
        onTrace={(id, rev, _trigger, localTrace) => {
          onOpenLocalTrace(id, rev, localTrace);
        }}
      />
    );
  }
  if (lens === "qualitative" && result) {
    return (
      <QualitativeLens
        data={result.data}
        showRec={showRec}
        selectedIssuer={linked}
        onIssuer={onIssuer}
        onTrace={onTrace}
      />
    );
  }
  return (
    <MonitorLens
      data={data}
      periodKey={periodKey}
      showRec={showRec}
      canStart={canStart}
      heatmapRows={result?.heatmapRows ?? []}
      activeCell={selection.filters.heatmap ?? null}
      onSelectCell={toggleHeatmap}
      onTrace={onTrace}
      onIssuer={onIssuer}
    >
      {data.rows.length > 0 && (
        <MonitorSummary
          checked={checked}
          screen={state.updating ? undefined : q.screen}
          returning={returning}
          data={data}
          issuer={linked}
          periodKey={periodKey}
          showRec={showRec}
          onIssuer={onIssuer}
          onTrace={onTrace}
          onOpenScreener={setLens.bind(null, "screener")}
        />
      )}
    </MonitorLens>
  );
}

function Monitor({
  initialMeta,
  readOnly = false,
  initialIssuerKey,
  initialSearch,
  initialView,
  returning,
}: WorkbenchEntry & {
  initialMeta: CoverageEnvelope<MetaPayload>;
  initialView?: SavedViewV2;
  returning?: CoverageReturn;
}) {
  const linkedIssuer = initialView
    ? undefined
    : (initialIssuerKey ?? initialSearch?.get("issuer"))?.trim();
  const checked = useState(() => new Set(returning?.selectedRows));
  const [heatmapMode, setHeatmapMode] = useState<HeatmapMode>("off");
  const q = useMonitorQuery({
    initialMeta,
    readOnly,
    linkedIssuer,
    initialSearch,
    initialView,
  });
  const { view, meta, queryMode, activeSort, baseKey, issuer, periodKey } = q;
  const { selection, setSelection, lens } = view;
  const [initialSelection] = useState(selection);
  const canStart = useCanStart(readOnly, q.preview);
  const state = deriveMonitorState({
    value: q.value,
    error: q.error,
    meta,
    baseKey,
    queryMode,
    activeSort,
    selection,
    lens,
    issuer,
  });
  const scope = selection.scope.selector;
  const recRef = selection.reference.selector;
  const showRec = recRef.kind !== "none";
  const heatmap = useCollectiveCohort({
    mode: heatmapMode,
    onMode: setHeatmapMode,
    q,
    rows: state.rows,
    updating: state.updating,
  });
  const ins = useMonitorInspector({
    linkedIssuer,
    getRevision: q.getRevision,
    markRefreshed: q.markRefreshed,
    snapshotRevision: state.snapshotRevision,
    scope,
    recRef,
    periodKey,
    showRec,
    rows: state.rows,
    failure: state.failure,
    error: q.error,
    refreshRevision: q.refreshRevision,
    retry: q.retry,
  });
  const toggleHeatmap = ({ credit, valuation }: HeatmapCell) => {
    setSelection((current) => {
      const active = current.filters.heatmap;
      return {
        ...current,
        filters: {
          ...current.filters,
          heatmap:
            active?.credit === credit && active.valuation === valuation
              ? undefined
              : { credit, valuation },
        },
      };
    });
  };
  return (
    <>
      <ScopeBar
        {...view.scopeBar}
        meta={
          queryMode === "instruments"
            ? { ...view.scopeBar.meta, currencies: meta.data.instrumentCurrencies }
            : view.scopeBar.meta
        }
      />
      <MonitorBanners
        updating={state.updating}
        viewPending={state.viewPending}
        preview={q.preview}
        refreshed={Boolean(state.result?.refreshed)}
        warnings={Array.from(new Set([...meta.warnings, ...state.warnings]))}
      />
      <MonitorLensContent
        q={q}
        state={state}
        heatmap={heatmap}
        canStart={canStart}
        showRec={showRec}
        checked={checked}
        returning={initialSelection === selection && view.seq === undefined ? returning : undefined}
        toggleHeatmap={toggleHeatmap}
        onIssuer={(key) => {
          ins.setInspector(key);
        }}
        onTrace={ins.openTrace}
        onOpenLocalTrace={(id, rev, localTrace) => {
          ins.setTrace({ id, revision: rev, localTrace });
        }}
      />
      <IssuerInspector {...ins.dw} />
      {ins.drawer}
    </>
  );
}

export function CoverageWorkbench(props: WorkbenchEntry) {
  const hasIq = useHasIq();
  const arrival = useSurfaceReturn("coverage", hasIq && !props.readOnly);
  const { value, error, retry } = useResource(loadMeta);
  const meta = value instanceof CoverageHttpError ? undefined : value;
  const viewId = arrival.view?.screenId ?? props.initialSearch?.get("view");
  const canLoadView = Boolean(
    viewId && !props.readOnly && meta && !meta.data.runStates.includes("Test preview"),
  );
  const loadView = useCallback(
    async (signal: AbortSignal) =>
      canLoadView ? ((await listViews(signal))?.find(({ id }) => id === viewId) ?? null) : null,
    [canLoadView, viewId],
  );
  const saved = useResource(loadView);
  const returning =
    saved.value && saved.value.id === arrival.view?.screenId ? arrival.view : undefined;
  return (
    <>
      <PageHeader title="Coverage" />
      <section className="mt-6 grid min-w-0 gap-4" aria-label="Coverage workbench">
        {meta && !arrival.pending && (!canLoadView || saved.value !== undefined || saved.error) ? (
          <>
            {viewId && !saved.value && <Alert tone="warning" title="Saved view unavailable" />}
            <Monitor
              {...props}
              initialMeta={meta}
              initialView={saved.value ?? undefined}
              returning={returning}
            />
          </>
        ) : (
          <Pending
            value={value instanceof CoverageHttpError ? value : undefined}
            error={error}
            retry={retry}
          />
        )}
      </section>
    </>
  );
}
