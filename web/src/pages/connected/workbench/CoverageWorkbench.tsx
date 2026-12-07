import { useCallback, useRef, useState } from "react";
import { BarChartSquare02 } from "@untitledui/icons";
import { Alert } from "@/components/alert/Alert";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { deskBands, ReportBands } from "@/utils/creditColour";
import { displayNumber } from "@/utils/displayNumber";
import { CleanEmptyState, CleanErrorState } from "../../../clean-sheet/Limitations";
import { PageHeader } from "../../../shell/PageHeader";
import { serviceText } from "../api";
import { scrollRegion } from "../report/overview/useFrameWidth";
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
import { DEFAULT_SELECTION, ScopeBar } from "./ScopeBar";
import { QualitativeLens } from "./QualitativeLens";
import { ScreenerLens } from "./ScreenerLens";
import {
  CoverageHttpError,
  fetchCoverageMeta,
  issuerWithRevisionRecovery,
  listViews,
  queryWithRevisionRecovery,
} from "./workbenchApi";
import type {
  CoverageEnvelope,
  HeatmapCell,
  LocalTrace,
  MetaPayload,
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
function MonitorSummary(p: SummaryProps & { checked: CheckedIssuers }) {
  const { data, issuer, periodKey, showRec, onIssuer, onTrace, onOpenScreener, bands } = p;
  const [selected, setSelected] = p.checked;
  const [collapsed, setCollapsed] = useState(false);
  const rows = data.rows.slice(0, 15);
  const { cohortStats: stats, cohortTraceId: traceId, excludedCounts: ex } = data;
  const cols = showRec ? [...SUMMARY_COLS, "Proposed"] : SUMMARY_COLS;
  const toggleRow = (k: string) => {
    setSelected((s) => toggleKey(s, k));
  };
  return (
    <section className="cs-cov-card min-w-0" aria-label="Scope summary">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h3 aria-live="polite" className="text-base font-semibold text-text-primary tabular-nums">
          {data.totalCount} {data.totalCount === 1 ? "issuer" : "issuers"} in scope
        </h3>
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
          {onOpenScreener && <LinkBtn onPress={onOpenScreener}>Open full Screener →</LinkBtn>}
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
      <div
        className="cs-cov-table-wrap"
        {...scrollRegion(true, "Scope summary table")}
        hidden={collapsed}
      >
        <table className="cs-cov-table tabular-nums" aria-label="Monitor Summary Table">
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
                className={row.key === issuer ? "bg-surface-selected" : undefined}
                aria-current={row.key === issuer || undefined}
              >
                <td>
                  <input
                    aria-label={`Select ${written(row.name)}`}
                    type="checkbox"
                    className="size-4 accent-current"
                    checked={selected.has(row.key)}
                    onChange={toggleRow.bind(null, row.key)}
                  />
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
                <td>{ratio(row, periodKey, "netLeverage", bands, stats)}</td>
                <td>{ratio(row, periodKey, "interestCover", bands)}</td>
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
                  Cohort median · computed · n = {stats.count}
                </th>
                <td>{serviceText(displayNumber(stats.median, "x", "grid"))}</td>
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

function Monitor({
  initialMeta,
  readOnly = false,
  initialIssuerKey,
  initialSearch,
  initialView,
}: WorkbenchEntry & { initialMeta: CoverageEnvelope<MetaPayload>; initialView?: SavedViewV2 }) {
  const revision = useRef(initialMeta.snapshotRevision);
  const [meta, setMeta] = useState(initialMeta);
  const linkedIssuer = initialView
    ? undefined
    : (initialIssuerKey ?? initialSearch?.get("issuer"))?.trim();
  const [inspector, setInspector] = useState(linkedIssuer || null);
  const autoRecovered = useRef<string | null>(null);
  const refreshedNotice = useRef(false);
  const [trace, setTrace] = useState<{
    id: string;
    revision: string;
    localTrace?: LocalTrace;
  } | null>(null);
  const checked = useState(() => new Set<string>());
  const preview = meta.data.runStates.includes("Test preview");
  const view = useSavedViewState(
    meta.data,
    linkedIssuer,
    readOnly || preview,
    initialSearch,
    initialView,
  );
  const { selection, setSelection, lens, setLens, screenerMode, unsupported } = view;
  const queryMode = lens === "screener" ? screenerMode : "issuers";
  const activeSort = lens === "screener" ? view.screener.sort : undefined;
  const { heatmap } = selection.filters;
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
    revision.current = next;
    setMeta((cur) => freshMeta ?? { ...cur, snapshotRevision: next });
    return true;
  }, []);
  const loadQuery = useCallback(
    async (signal: AbortSignal) => {
      if (unsupported) return undefined;
      const snapshotRevision = revision.current;
      const spec = {
        snapshotRevision,
        scope: selection.scope.selector,
        recommendationReference: selection.reference.selector,
        periodKey,
        ...(queryMode === "instruments" ? { mode: "instruments" as const } : {}),
        ...(activeSort ? { sort: activeSort } : {}),
        cohortMetric: periodKey ? "net_debt_to_ebitda" : undefined,
        filter: filterAst({ ...selection.filters, heatmap: undefined }),
      };
      const cellFilter = selection.filters.heatmap ? filterAst(selection.filters) : null;
      let reply = await queryWithRevisionRecovery(spec, cellFilter, refreshRevision, signal).catch(
        asHttpError,
      );
      // A scope or revision change can remove the field used by the previous Screener sort.
      if (
        activeSort &&
        reply instanceof CoverageHttpError &&
        reply.message === "field_not_available"
      ) {
        reply = await queryWithRevisionRecovery(
          { ...spec, snapshotRevision: revision.current, sort: undefined },
          cellFilter,
          refreshRevision,
          signal,
        ).catch(asHttpError);
      }
      if (reply instanceof CoverageHttpError) return reply;
      signal.throwIfAborted();
      if (revision.current !== reply.snapshotRevision) refreshRevision(reply.snapshotRevision);
      const refreshed = refreshedNotice.current || snapshotRevision !== reply.snapshotRevision;
      refreshedNotice.current = false;
      return { ...reply, baseKey, queryMode, selection, activeSort, refreshed };
    },
    [selection, baseKey, periodKey, queryMode, activeSort, refreshRevision, unsupported],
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
  const canStart = useCanStart(readOnly, preview);
  const okValue = !error && !(value instanceof CoverageHttpError) ? value : undefined;
  const result =
    okValue?.baseKey === baseKey && okValue.queryMode === queryMode ? okValue : undefined;
  const modePending = Boolean(
    okValue && okValue.baseKey === baseKey && okValue.queryMode !== queryMode,
  );
  const revisionPending = Boolean(result && result.snapshotRevision !== meta.snapshotRevision);
  const viewPending =
    modePending || revisionPending || Boolean(result && result.activeSort !== activeSort);
  const updating = viewPending || Boolean(result && result.selection !== selection);
  const showScreener = lens === "screener" && Boolean(result || modePending);
  const workspaceEmpty = meta.data.totalCount === 0;
  const clearAll = setSelection.bind(null, DEFAULT_SELECTION);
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
  const libraryAction = canStart
    ? { label: "Start a run", href: "/start" }
    : { label: "Open the Library", href: "/" };
  const { data, snapshotRevision, warnings = [] } = result ?? {};
  const rows = data?.rows ?? [];
  const bands = deskBands(data?.creditBands ?? meta.data.creditBands ?? undefined);
  const failure = value instanceof CoverageHttpError ? value : undefined;
  const scope = selection.scope.selector;
  const recRef = selection.reference.selector;
  const loadIssuer = useCallback(
    (signal: AbortSignal) => {
      if (!inspector || !snapshotRevision) return Promise.resolve(undefined);
      const onRefresh = (next: string, m?: CoverageEnvelope<MetaPayload>) => {
        refreshRevision(next, m);
        if (autoRecovered.current === inspector) return false;
        autoRecovered.current = inspector;
        refreshedNotice.current = true;
        retry();
        return true;
      };
      const opts = { snapshotRevision: revision.current || snapshotRevision, scope, recRef };
      return issuerWithRevisionRecovery(inspector, opts, onRefresh, signal);
    },
    [inspector, snapshotRevision, scope, recRef, refreshRevision, retry],
  );
  const showRec = recRef.kind !== "none";
  const linked = issuer?.op === "eq" && typeof issuer.value === "string" ? issuer.value : null;
  const onRetry = () => {
    autoRecovered.current = null;
    if (!failure && !error && revision.current === snapshotRevision) return false;
    if (!failure && !error) refreshedNotice.current = true;
    retry();
    return true;
  };
  const openTrace = (id: string) => {
    if (snapshotRevision) setTrace({ id, revision: snapshotRevision });
  };
  const drawer = trace && (
    <TraceDrawer
      key={`${trace.revision}:${trace.id}`}
      traceId={trace.id}
      snapshotRevision={trace.revision}
      localTrace={trace.localTrace}
      issuerInHeading={Boolean(trace.localTrace)}
      peers={rows}
      onClose={setTrace.bind(null, null)}
    />
  );
  const peerList = Array.from(
    new Map(
      (data?.rows ?? []).map((r) => [r.issuerKey ?? r.key, { ...r, key: r.issuerKey ?? r.key }]),
    ).values(),
  ).slice(0, 15);
  const dw = {
    load: loadIssuer,
    periodKey,
    showRec,
    peers: peerList,
    onClose: () => {
      autoRecovered.current = null;
      setInspector(null);
    },
    onPeer: setInspector,
    queryError: failure?.message || error,
    onRetry,
    onTrace: openTrace,
    overlay: drawer,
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
      {updating && (
        <Alert tone="info" title={viewPending ? "Updating view…" : "Updating issuer filter…"} />
      )}
      {preview && <Alert tone="info" title="Test preview" />}
      {result?.refreshed && <Alert tone="info" title="Coverage snapshot refreshed" />}
      {Array.from(new Set([...meta.warnings, ...warnings]), (warning) => (
        <Alert key={warning} tone="warning" title={serviceText(warning)} />
      ))}
      {unsupported ? (
        <Alert tone="info" title={unsupported} />
      ) : showScreener ? (
        <ReportBands value={bands}>
          <ScreenerLens
            rows={data?.rows ?? []}
            totalCount={data?.totalCount ?? 0}
            cohortStats={data?.cohortStats ?? null}
            unavailableFields={data?.unavailableFields}
            loading={updating}
            snapshotRevision={meta.snapshotRevision}
            scope={scope}
            recommendationReference={recRef}
            periodKey={periodKey}
            filter={filterAst(selection.filters)}
            mode={screenerMode}
            key={view.seq}
            {...view.screener}
            selectedIssuer={linked}
            onRevisionRefresh={reloadRevision}
            onIssuer={(key) => {
              setInspector(key);
            }}
          />
        </ReportBands>
      ) : !data ? (
        <Pending value={failure} error={error} retry={retry} />
      ) : data.rows.length === 0 && (!data.portfolioSummary || filterAst(selection.filters)) ? (
        <CleanEmptyState
          title={workspaceEmpty ? "No published runs yet" : "No issuers match current filters"}
          description={
            workspaceEmpty
              ? "Coverage fills in as runs are published."
              : "Change or clear the filters."
          }
          action={workspaceEmpty ? libraryAction : { label: "Clear all", onPress: clearAll }}
          icon={BarChartSquare02}
        />
      ) : lens === "charts_compare" && result ? (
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
          onIssuer={setInspector}
          onTrace={openTrace}
        />
      ) : lens === "credit_risk" && result ? (
        <CreditRiskLens
          rows={rows}
          snapshotRevision={result.snapshotRevision}
          onIssuer={(key) => {
            setInspector(key);
          }}
          onTrace={(id, revision, _trigger, localTrace) => {
            setTrace({ id, revision, localTrace });
          }}
        />
      ) : lens === "qualitative" && result ? (
        <QualitativeLens
          data={result.data}
          showRec={showRec}
          selectedIssuer={linked}
          onIssuer={(key) => {
            setInspector(key);
          }}
          onTrace={openTrace}
        />
      ) : (
        <MonitorLens
          data={data}
          periodKey={periodKey}
          showRec={showRec}
          canStart={canStart}
          heatmapRows={result?.heatmapRows ?? []}
          activeCell={heatmap ?? null}
          onSelectCell={toggleHeatmap}
          onTrace={openTrace}
          onIssuer={(key) => {
            setInspector(key);
          }}
        >
          {data.rows.length > 0 && (
            <MonitorSummary
              checked={checked}
              data={data}
              issuer={linked}
              periodKey={periodKey}
              showRec={showRec}
              bands={bands}
              onIssuer={(key) => {
                setInspector(key);
              }}
              onTrace={openTrace}
              onOpenScreener={setLens.bind(null, "screener")}
            />
          )}
        </MonitorLens>
      )}
      {inspector ? <IssuerInspector {...dw} /> : drawer}
    </>
  );
}

export function CoverageWorkbench(props: WorkbenchEntry) {
  const { value, error, retry } = useResource(loadMeta);
  const meta = value instanceof CoverageHttpError ? undefined : value;
  const viewId = props.initialSearch?.get("view");
  const canLoadView = Boolean(
    viewId && !props.readOnly && meta && !meta.data.runStates.includes("Test preview"),
  );
  const loadView = useCallback(
    async (signal: AbortSignal) =>
      canLoadView ? ((await listViews(signal))?.find(({ id }) => id === viewId) ?? null) : null,
    [canLoadView, viewId],
  );
  const saved = useResource(loadView);
  return (
    <>
      <PageHeader title="Coverage" />
      <section className="mt-6 grid gap-4" aria-label="Coverage workbench">
        {meta && (!canLoadView || saved.value !== undefined || saved.error) ? (
          <>
            {viewId && !saved.value && <Alert tone="warning" title="Saved view unavailable" />}
            <Monitor {...props} initialMeta={meta} initialView={saved.value ?? undefined} />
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
