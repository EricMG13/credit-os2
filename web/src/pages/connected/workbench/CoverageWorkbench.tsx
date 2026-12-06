import { useCallback, useRef, useState } from "react";
import { BarChartSquare02 } from "@untitledui/icons";
import { Alert } from "@/components/alert/Alert";
import { Skeleton } from "@/components/gap/Skeleton";
import { CleanEmptyState, CleanErrorState } from "../../../clean-sheet/Limitations";
import { PageHeader } from "../../../shell/PageHeader";
import { serviceText } from "../api";
import { useCanStart } from "../startAction";
import { useResource } from "../useResource";
import { filterAst } from "./FilterDrawer";
import { DEFAULT_SELECTION, ScopeBar } from "./ScopeBar";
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
  const cell = ratios?.net_debt_to_ebitda ?? ratios?.net_leverage;
  if (cell?.value == null || cell.value === "") return "–";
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
                {serviceText(row.name || "–")}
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
  const [selection, setSelection] = useState<typeof DEFAULT_SELECTION>(() => ({
    ...DEFAULT_SELECTION,
    filters: linkedIssuer
      ? { completeness: "and", leaves: [{ op: "eq", field: "issuer.key", value: linkedIssuer }] }
      : DEFAULT_SELECTION.filters,
  }));
  const { selector: period } = selection.period;
  const issuer = selection.filters.leaves.find((leaf) => leaf.field === "issuer.key");
  const periodKey = period.kind === "group" ? period.key : null;
  const loadQuery = useCallback(
    async (signal: AbortSignal) => {
      const snapshotRevision = revision.current;
      const spec = {
        snapshotRevision,
        scope: selection.scope.selector,
        recommendationReference: selection.reference.selector,
        periodKey,
        filter: filterAst(selection.filters),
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
  const workspaceEmpty = meta.data.totalCount === 0;
  const clearAll = () => {
    setSelection(DEFAULT_SELECTION);
  };
  const libraryAction = canStart
    ? { label: "Start a run", href: "/start" }
    : { label: "Open the Library", href: "/" };
  const { data, warnings = [] } = result ?? {};
  const failure = value instanceof CoverageHttpError ? value : undefined;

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
          showRec={selection.reference.selector.kind !== "none"}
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
          <Monitor {...props} initialMeta={value} />
        ) : (
          <Pending value={value} error={error} retry={retry} />
        )}
      </section>
    </>
  );
}
