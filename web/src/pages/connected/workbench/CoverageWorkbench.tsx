import { useCallback, useRef, useState } from "react";
import { BarChartSquare02 } from "@untitledui/icons";
import { Alert } from "@/components/alert/Alert";
import { Skeleton } from "@/components/gap/Skeleton";
import { CleanEmptyState, CleanErrorState } from "../../../clean-sheet/Limitations";
import { PageHeader } from "../../../shell/PageHeader";
import { useCanStart } from "../startAction";
import { useResource } from "../useResource";
import { DEFAULT_SELECTION, readerLabel, ScopeBar } from "./ScopeBar";
import { CoverageHttpError, fetchCoverageMeta, queryWithRevisionRecovery } from "./workbenchApi";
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
    ? (row.ratios?.[periodKey] ?? row.cp1?.ratios[periodKey])
    : row.cp1?.ratio;
  const cell = ratios?.net_leverage;
  if (cell?.value == null) return "–";
  return `${cell.value}${cell.unit}${cell.origin === "computed" ? " · computed" : ""}`;
}

function PreviewTable({
  data,
  issuer,
  periodKey,
  showRec,
}: {
  data: QueryPayload;
  issuer?: string | null;
  periodKey: string | null;
  showRec: boolean;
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
      </div>
      {data.rows.length > 0 && (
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
                  {readerLabel(row.name || "–")}
                </th>
                <td>{row.runAsOf || "–"}</td>
                <td>{leverage(row, periodKey)}</td>
                {showRec && (
                  <td>
                    {readerLabel(row.status === "proposed" ? row.finalRecommendation || "–" : "–")}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function Monitor({
  initialMeta,
  readOnly,
  initialIssuerKey,
}: {
  initialMeta: CoverageEnvelope<MetaPayload>;
  readOnly: boolean;
  initialIssuerKey?: string | null;
}) {
  const revision = useRef(initialMeta.snapshotRevision);
  const [meta, setMeta] = useState(initialMeta);
  const [selection, setSelection] = useState<typeof DEFAULT_SELECTION>(() => ({
    ...DEFAULT_SELECTION,
    filter: initialIssuerKey ? { op: "eq", field: "issuer.key", value: initialIssuerKey } : null,
  }));
  const { selector: period } = selection.period;
  const periodKey = period.kind === "group" ? period.key : null;
  const loadQuery = useCallback(
    async (signal: AbortSignal) => {
      const snapshotRevision = revision.current;
      const spec = {
        snapshotRevision,
        scope: selection.scope.selector,
        recommendationReference: selection.reference.selector,
        periodKey,
        filter: selection.filter,
        page: { limit: 15 },
      };
      const reply = await queryWithRevisionRecovery(
        spec,
        (next, freshMeta) => {
          revision.current = next;
          if (freshMeta) setMeta(freshMeta);
        },
        signal,
      ).catch(asHttpError);
      if (reply instanceof CoverageHttpError) return reply;
      signal.throwIfAborted();
      revision.current = reply.snapshotRevision;
      return { ...reply, refreshed: snapshotRevision !== reply.snapshotRevision };
    },
    [selection, periodKey],
  );
  const { value, error, retry } = useResource(loadQuery);
  const preview = meta.data.runStates.includes("Test preview");
  const canStart = useCanStart(readOnly, preview);
  const result = value instanceof CoverageHttpError ? undefined : value;
  const emptyAction = canStart
    ? { label: "Start a run", href: "/start" }
    : { label: "Open the Library", href: "/" };
  const emptyMessage = meta.data.totalCount
    ? "Change or clear the filters."
    : "Coverage fills in as runs are published.";
  const { data, warnings = [] } = result ?? {};
  const failure = value instanceof CoverageHttpError ? value : undefined;

  return (
    <>
      <ScopeBar meta={meta.data} selection={selection} onChange={setSelection} />
      {preview && <Alert tone="info" title="Test preview" />}
      {result?.refreshed && <Alert tone="info" title="Coverage snapshot refreshed" />}
      {Array.from(new Set([...meta.warnings, ...warnings]), (warning) => (
        <Alert key={warning} tone="warning" title={readerLabel(warning)} />
      ))}
      {data ? (
        <PreviewTable
          data={data}
          issuer={initialIssuerKey}
          periodKey={periodKey}
          showRec={selection.reference.selector.kind !== "none"}
        />
      ) : (
        <Pending value={failure} error={error} retry={retry} />
      )}
      {data?.totalCount === 0 && (
        <CleanEmptyState
          title="No issuers in this scope"
          description={emptyMessage}
          action={emptyAction}
          icon={BarChartSquare02}
        />
      )}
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
          <Monitor
            initialMeta={value}
            readOnly={props.readOnly ?? false}
            initialIssuerKey={props.initialIssuerKey}
          />
        ) : (
          <Pending value={value} error={error} retry={retry} />
        )}
      </section>
    </>
  );
}
