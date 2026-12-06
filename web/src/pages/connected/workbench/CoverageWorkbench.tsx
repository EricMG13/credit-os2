import { useCallback, useRef, useState } from "react";
import { BarChartSquare02 } from "@untitledui/icons";
import { Alert } from "@/components/alert/Alert";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { CleanEmptyState, CleanErrorState } from "../../../clean-sheet/Limitations";
import { PageHeader } from "../../../shell/PageHeader";
import { serviceText } from "../api";
import { useCanStart } from "../startAction";
import { useResource } from "../useResource";
import { filterAst } from "./FilterDrawer";
import { IssuerInspector, TraceDrawer } from "./IssuerInspector";
import { DEFAULT_SELECTION, ScopeBar } from "./ScopeBar";
import {
  CoverageHttpError,
  fetchCoverageMeta,
  issuerWithRevisionRecovery,
  queryWithRevisionRecovery,
} from "./workbenchApi";
import type { CoverageEnvelope, MetaPayload, QueryPayload, QueryRow } from "./workbenchTypes";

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

function leverage(row: QueryRow, periodKey: string | null) {
  const ratios = periodKey
    ? (row.ratios?.[periodKey] ?? row.cp1?.ratios?.[periodKey])
    : row.cp1?.ratio;
  const cell = ratios?.net_debt_to_ebitda ?? ratios?.net_leverage;
  if (cell?.value == null || cell.value === "") return "–";
  return `${cell.value}${cell.unit ?? ""}${cell.origin === "computed" ? " · computed" : ""}`;
}

function PreviewTable({
  data,
  issuer,
  periodKey,
  showRec,
  onIssuer,
  onTrace,
}: {
  data: QueryPayload;
  issuer?: string | null;
  periodKey: string | null;
  showRec: boolean;
  onIssuer: (key: string) => void;
  onTrace: (id: string) => void;
}) {
  const headers = ["Issuer", "As of", "Net leverage"];
  if (showRec) headers.push("Proposed recommendation");
  const { unverified, preview, missing } = data.excludedCounts;
  return (
    <section className="cs-cov-card min-w-0" aria-label="Scope summary">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h3 aria-live="polite" className="text-base font-semibold text-text-primary tabular-nums">
          {data.totalCount} {data.totalCount === 1 ? "issuer" : "issuers"} in scope
        </h3>
        <p className="text-small text-text-secondary tabular-nums">
          Showing {data.rows.length} · Excluded {unverified} unverified, {preview} preview,{" "}
          {missing} missing
        </p>
        {data.cohortTraceId && (
          <Button size="sm" color="tertiary" onPress={onTrace.bind(null, data.cohortTraceId)}>
            Cohort trace
          </Button>
        )}
      </div>
      <table className="cs-cov-table table-fixed tabular-nums" aria-label="Issuer preview">
        <thead>
          <tr>
            {headers.map((header) => (
              <th key={header} scope="col">
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((row) => (
            <tr
              key={row.key}
              className={row.key === issuer ? "bg-surface-selected" : undefined}
              aria-current={row.key === issuer || undefined}
            >
              <th scope="row" className="wrap-anywhere whitespace-normal">
                <Button
                  color="link-gray"
                  className="min-h-8"
                  onPress={onIssuer.bind(null, row.key)}
                >
                  {serviceText(row.name || "–")}
                </Button>
              </th>
              <td>{row.runAsOf || "–"}</td>
              <td>{leverage(row, periodKey)}</td>
              {showRec && (
                <td>
                  {serviceText(row.status === "proposed" ? row.finalRecommendation || "–" : "–")}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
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
  const [selection, setSelection] = useState<typeof DEFAULT_SELECTION>(() => ({
    ...DEFAULT_SELECTION,
    filters: linkedIssuer
      ? { completeness: "and", leaves: [{ op: "eq", field: "issuer.key", value: linkedIssuer }] }
      : DEFAULT_SELECTION.filters,
  }));
  const { selector: period } = selection.period;
  const issuer = selection.filters.leaves.find((leaf) => leaf.field === "issuer.key");
  const periodKey = period.kind === "group" ? period.key : null;
  const refreshRevision = useCallback((next: string, freshMeta?: CoverageEnvelope<MetaPayload>) => {
    revision.current = next;
    if (freshMeta) setMeta(freshMeta);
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
        cohortMetric: periodKey ? "net_debt_to_ebitda" : undefined,
        filter: filterAst(selection.filters),
        page: { limit: 15 },
      };
      const reply = await queryWithRevisionRecovery(spec, refreshRevision, signal).catch(
        asHttpError,
      );
      if (reply instanceof CoverageHttpError) return reply;
      signal.throwIfAborted();
      revision.current = reply.snapshotRevision;
      const refreshed = refreshedNotice.current || snapshotRevision !== reply.snapshotRevision;
      refreshedNotice.current = false;
      return { ...reply, refreshed };
    },
    [selection, periodKey, refreshRevision],
  );
  const { value, error, retry } = useResource(loadQuery);
  const preview = meta.data.runStates.includes("Test preview");
  const canStart = useCanStart(readOnly, preview);
  const result = value instanceof CoverageHttpError ? undefined : value;
  const workspaceEmpty = meta.data.totalCount === 0;
  const clearAll = () => {
    setSelection(DEFAULT_SELECTION);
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
  const dw = {
    load: loadIssuer,
    periodKey,
    showRec: recRef.kind !== "none",
    peers: rows,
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
      <ScopeBar meta={meta.data} selection={selection} onChange={setSelection} />
      {preview && <Alert tone="info" title="Test preview" />}
      {result?.refreshed && <Alert tone="info" title="Coverage snapshot refreshed" />}
      {Array.from(new Set([...meta.warnings, ...warnings]), (warning) => (
        <Alert key={warning} tone="warning" title={serviceText(warning)} />
      ))}
      {!data ? (
        <Pending value={failure} error={error} retry={retry} />
      ) : data.rows.length === 0 ? (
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
      ) : (
        <PreviewTable
          data={data}
          issuer={issuer?.op === "eq" && typeof issuer.value === "string" ? issuer.value : null}
          periodKey={periodKey}
          showRec={recRef.kind !== "none"}
          onIssuer={setInspector}
          onTrace={setTrace}
        />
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
