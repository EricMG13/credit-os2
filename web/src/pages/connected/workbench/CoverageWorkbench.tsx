import { useCallback, useRef, useState } from "react";
import { BarChartSquare02 } from "@untitledui/icons";
import { Alert } from "@/components/alert/Alert";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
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
import { DEFAULT_SELECTION, ScopeBar, type WorkbenchLens } from "./ScopeBar";
import { QualitativeLens } from "./QualitativeLens";
import { ScreenerLens } from "./ScreenerLens";
import type { ScreenerMode } from "./screenerPacks";
import {
  CoverageHttpError,
  fetchCoverageMeta,
  issuerWithRevisionRecovery,
  queryWithRevisionRecovery,
} from "./workbenchApi";
import type { CoverageEnvelope, HeatmapCell, MetaPayload, SortSpec } from "./workbenchTypes";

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
  const { data, issuer, periodKey, showRec, onIssuer, onTrace, onOpenScreener } = p;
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
        <p className="text-small text-text-secondary tabular-nums">
          Showing {rows.length} · Excluded {ex.unverified} unverified, {ex.preview} preview,{" "}
          {ex.missing} missing
        </p>
        {selected.size > 0 && (
          <span className="inline-flex items-center gap-2 text-small text-text-secondary tabular-nums">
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
                  <LinkBtn onPress={onIssuer.bind(null, row.key)}>{written(row.name)}</LinkBtn>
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

function Monitor({
  initialMeta,
  readOnly = false,
  initialIssuerKey,
}: {
  initialMeta: CoverageEnvelope<MetaPayload>;
  readOnly?: boolean;
  initialIssuerKey?: string | null;
}) {
  const revision = useRef(initialMeta.snapshotRevision);
  const [meta, setMeta] = useState(initialMeta);
  const linkedIssuer = initialIssuerKey?.trim();
  const [inspector, setInspector] = useState(linkedIssuer || null);
  const autoRecovered = useRef<string | null>(null);
  const refreshedNotice = useRef(false);
  const [trace, setTrace] = useState<string | null>(null);
  const checked = useState(() => new Set<string>());
  const [lens, setLens] = useState<WorkbenchLens>("monitor");
  const [screenerMode, setScreenerMode] = useState<ScreenerMode>("issuers");
  const [screenerSort, setScreenerSort] = useState<SortSpec>({ field: "issuer.name", dir: "asc" });
  const [selection, setSelection] = useState<typeof DEFAULT_SELECTION>(() => ({
    ...DEFAULT_SELECTION,
    filters: linkedIssuer
      ? { completeness: "and", leaves: [{ op: "eq", field: "issuer.key", value: linkedIssuer }] }
      : DEFAULT_SELECTION.filters,
  }));
  const queryMode: ScreenerMode = lens === "screener" ? screenerMode : "issuers";
  const activeSort = lens === "screener" ? screenerSort : undefined;
  const { heatmap } = selection.filters;
  const baseKey = JSON.stringify([
    selection.scope,
    selection.reference,
    selection.period,
    withoutField(selection.filters, "heatmap"),
  ]);
  const cohortKey = `${baseKey}:${queryMode}`;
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
      const snapshotRevision = revision.current;
      const spec = {
        snapshotRevision,
        scope: selection.scope.selector,
        recommendationReference: selection.reference.selector,
        periodKey,
        ...(queryMode === "instruments" ? { mode: "instruments" as const } : {}),
        ...(activeSort ? { sort: [activeSort] } : {}),
        cohortMetric: periodKey ? "net_debt_to_ebitda" : undefined,
        filter: filterAst({ ...selection.filters, heatmap: undefined }),
      };
      const cellFilter = heatmap ? filterAst(selection.filters) : null;
      const reply = await queryWithRevisionRecovery(
        spec,
        cellFilter,
        refreshRevision,
        signal,
      ).catch(asHttpError);
      if (reply instanceof CoverageHttpError) return reply;
      signal.throwIfAborted();
      if (revision.current !== reply.snapshotRevision) refreshRevision(reply.snapshotRevision);
      const refreshed = refreshedNotice.current || snapshotRevision !== reply.snapshotRevision;
      refreshedNotice.current = false;
      return { ...reply, baseKey, cohortKey, queryMode, selection, activeSort, refreshed };
    },
    [selection, heatmap, baseKey, cohortKey, periodKey, queryMode, activeSort, refreshRevision],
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
  const preview = meta.data.runStates.includes("Test preview");
  const canStart = useCanStart(readOnly, preview);
  const okValue = !error && !(value instanceof CoverageHttpError) ? value : undefined;
  const result =
    okValue?.cohortKey === cohortKey && okValue.queryMode === queryMode ? okValue : undefined;
  const modePending = Boolean(
    okValue && okValue.baseKey === baseKey && okValue.queryMode !== queryMode,
  );
  const revisionPending = Boolean(result && result.snapshotRevision !== meta.snapshotRevision);
  const viewPending =
    modePending || revisionPending || Boolean(result && result.activeSort !== activeSort);
  const updating = viewPending || Boolean(result && result.selection !== selection);
  const changeLens = (next: WorkbenchLens) => {
    if (next === "monitor") setScreenerSort({ field: "issuer.name", dir: "asc" });
    setLens(next);
  };
  const showScreener = lens === "screener" && Boolean(result || modePending);
  const workspaceEmpty = meta.data.totalCount === 0;
  const clearAll = () => {
    setSelection(DEFAULT_SELECTION);
  };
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
  const drawer = trace && snapshotRevision && (
    <TraceDrawer
      traceId={trace}
      snapshotRevision={snapshotRevision}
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
    onTrace: setTrace,
    overlay: drawer,
  };
  return (
    <>
      <ScopeBar
        meta={meta.data}
        selection={selection}
        lens={lens}
        onLensChange={changeLens}
        onChange={(next) => {
          setSelection(
            JSON.stringify(next.reference.selector) === JSON.stringify(selection.reference.selector)
              ? next
              : { ...next, filters: withoutField(next.filters, "heatmap") },
          );
        }}
      />
      {updating && (
        <Alert tone="info" title={viewPending ? "Updating view…" : "Updating issuer filter…"} />
      )}
      {preview && <Alert tone="info" title="Test preview" />}
      {result?.refreshed && <Alert tone="info" title="Coverage snapshot refreshed" />}
      {Array.from(new Set([...meta.warnings, ...warnings]), (warning) => (
        <Alert key={warning} tone="warning" title={serviceText(warning)} />
      ))}
      {showScreener ? (
        <ScreenerLens
          rows={data?.rows ?? []}
          totalCount={data?.totalCount ?? 0}
          cohortStats={data?.cohortStats ?? null}
          loading={updating}
          snapshotRevision={meta.snapshotRevision}
          scope={scope}
          recommendationReference={recRef}
          periodKey={periodKey}
          filter={filterAst(selection.filters)}
          mode={screenerMode}
          onModeChange={setScreenerMode}
          sort={screenerSort}
          onSortChange={setScreenerSort}
          selectedIssuer={linked}
          onRevisionRefresh={reloadRevision}
          onIssuer={(key) => {
            setInspector(key);
          }}
        />
      ) : !data ? (
        <Pending value={failure} error={error} retry={retry} />
      ) : data.rows.length === 0 &&
        (!data.portfolioSummary || selection.filters.leaves.length > 0 || heatmap) ? (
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
          onTrace={setTrace}
        />
      ) : lens === "credit_risk" && result ? (
        <CreditRiskLens
          rows={rows}
          snapshotRevision={result.snapshotRevision}
          onIssuer={(key) => {
            setInspector(key);
          }}
          onTrace={(id) => {
            setTrace(id);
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
          onTrace={(id) => {
            setTrace(id);
          }}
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
              onIssuer={(key) => {
                setInspector(key);
              }}
              onTrace={(id) => {
                setTrace(id);
              }}
              onOpenScreener={setLens.bind(null, "screener")}
            />
          )}
        </MonitorLens>
      )}
      {inspector ? <IssuerInspector {...dw} /> : drawer}
    </>
  );
}

export function CoverageWorkbench(props: { readOnly?: boolean; initialIssuerKey?: string | null }) {
  const { value, error, retry } = useResource(loadMeta);
  return (
    <>
      <PageHeader title="Coverage" />
      <section className="mt-6 grid gap-4" aria-label="Coverage workbench">
        {value && !(value instanceof CoverageHttpError) ? (
          <Monitor {...props} initialMeta={value} />
        ) : (
          <Pending value={value} error={error} retry={retry} />
        )}
      </section>
    </>
  );
}
