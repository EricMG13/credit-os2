import { useState, type ReactNode } from "react";
import { Dialog, Modal, ModalOverlay } from "@/components/application/modals/modal";
import { Button } from "@/components/base/buttons/button";
import { scrollRegion } from "../../connected/report/overview/useFrameWidth";
import type { TypedResultAttachmentWire } from "../../connected/api/notesApi";
import type {
  CohortComparisonPayload,
  CohortComparisonRow,
  JointComparisonPayload,
  TypedComparisonItem,
} from "../apiV2";
import { StructuredBody } from "../StructuredBody";
import NoteModeFrame from "./NoteModeFrame";

// The evidence tool serializes Decimal values as strings. The metric is supplied to the tool
// separately, and the reply preserves the input order.
type CompareCell = {
  issuer: string;
  value: string | null;
  display: string;
  flag: "Definition mismatch" | null;
};

type CompareMatrix = {
  rows: readonly CompareCell[];
  median: string | null;
};

type CompareMatrixModeProps = {
  workspace?: boolean;
  hasSession?: boolean;
  typedResult?: TypedComparisonItem;
  issuerNames?: Readonly<Record<string, string>>;
  unavailable?: boolean;
  noteWritesEnabled?: boolean;
  onKeepComparison?: (result: TypedComparisonItem) => void;
  onSelectRowTrace?: (row: CohortComparisonRow) => void;
  matrix?: CompareMatrix;
  metric?: string;
  onSelectCell?: (cell: CompareCell) => void;
  onPromoteMatrix?: () => void;
  loading?: boolean;
  error?: boolean;
  onRetry?: () => void;
};

const TITLE = "Issuer comparison";
const UNAVAILABLE =
  "Side-by-side comparisons of issuer figures and their evidence are unavailable in this view.";
const FOCUS = "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus";
const CONTROL = `min-h-8 min-w-8 cursor-pointer rounded-ds-sm ${FOCUS}`;
const PILL = "rounded-full px-2 py-1 text-caption leading-4 font-medium";
const STICKY_ISSUER = "sticky start-0 z-10 border-e border-border-hairline text-start";
const CELL = "border-b border-border-hairline px-3 py-1";
const FIGURE_LAYOUT = "flex min-h-8 flex-wrap items-center justify-end gap-x-2 gap-y-1 px-2";
// The first nine rows cover the scrollport. Contain the later cells' blocks so table layout
// and the sticky row header do not depend on a contained table row.
const DEFERRED_CELL = "[content-visibility:auto] [contain-intrinsic-size:none_auto_32px]";

function Figure({ cell }: { cell: CompareCell }) {
  if (cell.value === null) {
    return <span className={`${PILL} bg-pastel-grey-fill text-pastel-grey-ink`}>Not recorded</span>;
  }
  return (
    <>
      {cell.flag ? (
        <span className={`${PILL} bg-pastel-amber-fill text-pastel-amber-ink`}>{cell.flag}</span>
      ) : null}
      <span className="wrap-anywhere">{cell.display}</span>
    </>
  );
}

function MatrixTable({
  matrix,
  metric,
  onSelectCell,
}: {
  matrix: CompareMatrix;
  metric: string;
  onSelectCell?: CompareMatrixModeProps["onSelectCell"];
}) {
  return (
    <div
      {...scrollRegion(true, "Issuer comparison matrix")}
      className={`max-h-96 min-w-0 overflow-auto rounded-ds-md border border-border-hairline bg-surface-card scroll-ps-36 scroll-pt-10 ${FOCUS}`}
    >
      <table className="w-full min-w-80 table-fixed border-separate border-spacing-0 text-small tabular-nums">
        <thead className="sticky top-0 z-20 bg-surface-subtle text-text-small-strong">
          <tr className="h-10">
            <th
              scope="col"
              className={`${CELL} ${STICKY_ISSUER} w-36 bg-surface-subtle font-medium`}
            >
              Issuer
            </th>
            <th scope="col" className={`${CELL} text-right font-medium wrap-anywhere`}>
              {metric}
            </th>
          </tr>
        </thead>
        <tbody>
          {matrix.rows.map((cell, index) => (
            <tr key={`${cell.issuer}:${String(index)}`}>
              <th
                scope="row"
                className={`${CELL} ${STICKY_ISSUER} bg-surface-card font-medium wrap-anywhere`}
              >
                {cell.issuer}
              </th>
              <td className={`${CELL} text-right`}>
                <div className={index >= 9 ? DEFERRED_CELL : undefined}>
                  {onSelectCell ? (
                    <button
                      type="button"
                      className={`${FIGURE_LAYOUT} ${CONTROL} w-full text-right underline decoration-border-control underline-offset-4 hover:bg-surface-subtle`}
                      onClick={() => {
                        onSelectCell(cell);
                      }}
                    >
                      <span className="sr-only">
                        View evidence for {cell.issuer}, {metric}.
                      </span>{" "}
                      <Figure cell={cell} />
                    </button>
                  ) : (
                    <div className={FIGURE_LAYOUT}>
                      <Figure cell={cell} />
                    </div>
                  )}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot className="bg-surface-subtle">
          <tr>
            <th scope="row" className={`${STICKY_ISSUER} bg-surface-subtle px-3 py-2 font-medium`}>
              Cohort median
            </th>
            <td className="px-5 py-2 text-right font-medium wrap-anywhere">
              {matrix.median ?? "Not available"}
            </td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

const VIEWS = [
  ["subjectIncluded", "Subject included"],
  ["peersOnly", "Peers only"],
] as const;
const AMBER = `${PILL} bg-pastel-amber-fill text-pastel-amber-ink`;
const TRACE_BUTTON = `${CONTROL} px-2 text-text-link underline underline-offset-4`;
const COHORT_CELL = `${CELL} group-last/cohort-row:border-b-0`;
const SOURCE_PIN_COLUMNS = [
  ["Issuer", "issuerKey"],
  ["Run", "folder"],
  ["Digest", "digest"],
] as const;

type ComparisonContent = {
  resultId: string;
  resultVersion: number;
  matrix: CohortComparisonPayload | null;
  joint?: JointComparisonPayload;
  sourcePins: TypedComparisonItem["sourcePins"];
};

function formatMetricLabel(metric: string) {
  if (!/^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$/.test(metric)) return metric;
  return metric.charAt(0).toUpperCase() + metric.slice(1).replaceAll("_", " ");
}

function formatMedian(median: string | null, unit: string) {
  if (median === null) return "Not available";
  if (!unit || median.endsWith(unit)) return median;
  return unit === "x" ? `${median}x` : `${median} ${unit}`;
}

function CohortTable({
  matrix,
  onTrace,
}: {
  matrix: CohortComparisonPayload;
  onTrace: (row: CohortComparisonRow) => void;
}) {
  const [focused, setFocused] = useState<(typeof VIEWS)[number][0]>("subjectIncluded");
  const { basis } = matrix;
  const metric = formatMetricLabel(basis.metric);
  const unitDetails =
    basis.unit === "x"
      ? "x (multiple)"
      : basis.quantityFamily === "ratio"
        ? basis.unit
        : [basis.unit, basis.currency, basis.scale].filter(Boolean).join(" · ");
  return (
    <div className="grid min-w-0 gap-3 tabular-nums">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="text-body font-semibold">{metric}</h3>
        <span className="text-small text-text-small-strong">{basis.period}</span>
        {unitDetails && <span className="text-small text-text-small-strong">{unitDetails}</span>}
      </div>
      <div role="group" aria-label="Cohort view" className="grid min-w-0 grid-cols-2 gap-2">
        {VIEWS.map(([key, label]) => {
          const view = matrix[key];
          return (
            <button
              key={key}
              type="button"
              aria-pressed={focused === key}
              className={`${CONTROL} grid min-w-0 gap-1 rounded-ds-md border border-border-hairline bg-surface-subtle p-3 text-start aria-pressed:bg-pastel-blue-fill aria-pressed:text-pastel-blue-ink`}
              onClick={() => {
                setFocused(key);
              }}
            >
              <span className="text-small font-medium">Median · {label}</span>
              {view.withheld ? (
                <span className={`${AMBER} w-fit`}>
                  {view.withheldReason ===
                  "Omitted from eligible-rows-only publication (median is outside v2 policy)"
                    ? "Omitted · outside v2 policy"
                    : view.withheldReason}
                </span>
              ) : (
                <span className="flex flex-wrap items-baseline gap-x-2">
                  <strong className="text-body wrap-anywhere">
                    {formatMedian(view.median, basis.unit)}
                  </strong>
                  <span className="text-caption">computed · {view.includedCount} eligible</span>
                </span>
              )}
            </button>
          );
        })}
      </div>
      <div
        {...scrollRegion(true, "Issuer comparison matrix")}
        className={`min-w-0 overflow-auto rounded-ds-md border border-border-hairline bg-surface-card ${FOCUS}`}
      >
        <table className="w-full min-w-80 border-separate border-spacing-0 text-small min-[1440px]:table-fixed">
          <colgroup>
            <col className="min-[1440px]:w-[34%]" />
            <col className="min-[1440px]:w-[21%]" />
            <col className="min-[1440px]:w-[33%]" />
            <col className="min-[1440px]:w-[12%]" />
          </colgroup>
          <thead className="bg-surface-subtle text-text-small-strong">
            <tr>
              <th scope="col" className={`${CELL} ${STICKY_ISSUER} bg-surface-subtle`}>
                Issuer
              </th>
              <th scope="col" className={`${CELL} pr-6 text-right`}>
                {metric}
              </th>
              <th scope="col" className={`${CELL} pl-6 text-start`}>
                Cohort eligibility
              </th>
              <th scope="col" className={CELL}>
                <span className="sr-only">Evidence</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {matrix.rows.map((row) => {
              const subject = row.issuerId === basis.subjectIssuerId;
              return (
                <tr key={row.issuerId} className="group/cohort-row">
                  <th
                    scope="row"
                    className={`${COHORT_CELL} ${STICKY_ISSUER} bg-surface-card font-medium`}
                  >
                    <span className="flex flex-wrap items-center gap-1">
                      {row.issuerName}
                      {subject && (
                        <span className={`${PILL} bg-pastel-blue-fill text-pastel-blue-ink`}>
                          Subject
                        </span>
                      )}
                    </span>
                  </th>
                  <td className={`${COHORT_CELL} pr-6 text-right`}>
                    {row.value === null ? (
                      <span className={`${PILL} bg-pastel-grey-fill text-pastel-grey-ink`}>
                        Not recorded
                      </span>
                    ) : (
                      row.display
                    )}
                  </td>
                  <td className={`${COHORT_CELL} pl-6`}>
                    <div className="flex flex-wrap items-center gap-1">
                      {row.flag &&
                        (row.eligible ? (
                          <span className={AMBER}>{row.flag}</span>
                        ) : (
                          <span className={AMBER}>
                            Excluded · <span>{row.flag}</span>
                          </span>
                        ))}
                      {row.exclusionReason &&
                        row.exclusionReason !== row.flag &&
                        !(row.value === null && row.exclusionReason === "Not recorded") && (
                          <span className={AMBER}>{row.exclusionReason}</span>
                        )}
                      {row.eligible &&
                        (subject && focused === "peersOnly" ? "Outside peer view" : "Included")}
                      {!row.eligible && !row.flag && row.value === null && (
                        <span className="text-text-small-strong">Excluded</span>
                      )}
                    </div>
                  </td>
                  <td className={`${COHORT_CELL} text-right`}>
                    <button
                      type="button"
                      className={TRACE_BUTTON}
                      aria-label={`View evidence for ${row.issuerName}, ${metric}`}
                      onClick={() => {
                        onTrace(row);
                      }}
                    >
                      Trace
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function JointSynthesis({
  joint,
  issuerNames,
}: {
  joint: JointComparisonPayload;
  issuerNames?: CompareMatrixModeProps["issuerNames"];
}) {
  const names = new Map(
    joint.cohortMembers.map((id, index) => [
      id,
      issuerNames?.[id] ?? `Issuer ${String.fromCharCode(65 + index)}`,
    ]),
  );
  const order = joint.orderOfNames;
  return (
    <div className="grid min-w-0 gap-3">
      <div>
        <h3 className="text-small font-semibold">Pinned order of names</h3>
        <p className="text-small text-text-small-strong">{[...names.values()].join(" · ")}</p>
        {typeof order !== "string" && <StructuredBody viewMode="owner" body={order.text} />}
      </div>
      <StructuredBody viewMode="owner" body={joint.answer} />
      <details className="rounded-ds-md border border-border-hairline bg-surface-subtle px-3 py-2">
        <summary className="cursor-pointer text-small font-medium">Parent analyses</summary>
        <ul className="grid gap-3 pt-3">
          {joint.parentResults.map((parent) => (
            <li key={parent.resultId} className="grid gap-1">
              <h3 className="text-small font-semibold">
                {names.get(parent.topicKey) ?? "Parent analysis"}
              </h3>
              <StructuredBody viewMode="owner" body={parent.answer} />
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

function ComparisonTrace({
  content,
  trace,
  onClose,
}: {
  content: ComparisonContent;
  trace: CohortComparisonRow | "result";
  onClose: () => void;
}) {
  const row = trace === "result" ? null : trace;
  const pins = row
    ? content.sourcePins.filter((pin) => pin.issuerKey === row.issuerId)
    : content.sourcePins;
  const order = content.joint?.orderOfNames;
  const basis = content.matrix?.basis;
  const basisDetails = basis && [
    ["Unit", basis.unit],
    ["Currency", basis.currency],
    ["Scale", basis.scale],
    ["Definition", basis.definition],
    ["Instrument scope", basis.instrumentScope],
  ];
  return (
    <ModalOverlay
      isOpen
      isDismissable
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <Modal className="max-w-lg">
        <Dialog aria-label="Comparison evidence" className="grid gap-3 bg-surface-card p-5">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-body font-semibold">{row ? row.issuerName : "Claim binding"}</h3>
            <Button size="sm" color="secondary" onPress={onClose}>
              Close
            </Button>
          </div>
          <p className="text-small tabular-nums wrap-anywhere">
            {content.resultId} · v{content.resultVersion}
          </p>
          {row?.sourceRef && <p className="text-small wrap-anywhere">{row.sourceRef}</p>}
          {basisDetails && (
            <dl aria-label="Comparison basis" className="grid gap-1 text-small">
              {basisDetails.map(([label, value]) => (
                <div key={label} className="grid grid-cols-2 gap-2">
                  <dt className="text-text-small-strong">{label}</dt>
                  <dd className="wrap-anywhere">{value || "—"}</dd>
                </div>
              ))}
            </dl>
          )}
          {!row && content.joint && (
            <>
              <p className="text-small tabular-nums">
                Order of names ·{" "}
                {typeof order === "object" ? `entry ${String(order.entryId)}` : order}
              </p>
              <ul aria-label="Parent result references" className="grid gap-1 text-small">
                {content.joint.parentResults.map((parent) => (
                  <li key={parent.resultId} className="wrap-anywhere">
                    {parent.topicKey} · {parent.stepId} · {parent.resultId} · v
                    {parent.resultVersion}
                  </li>
                ))}
              </ul>
            </>
          )}
          {pins.length > 0 && (
            <div
              {...scrollRegion(true, "Source pin details")}
              className={`max-h-[60dvh] min-w-0 overflow-auto rounded-ds-sm border border-border-hairline ${FOCUS}`}
            >
              <table aria-label="Source pins" className="w-full table-fixed text-small">
                <thead className="sticky top-0 bg-surface-subtle text-text-small-strong">
                  <tr>
                    {SOURCE_PIN_COLUMNS.map(([label, field]) => (
                      <th key={field} scope="col" className="px-3 py-2 text-start font-medium">
                        {label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {pins.map((pin, index) => (
                    <tr key={index} className="border-t border-border-hairline">
                      {SOURCE_PIN_COLUMNS.map(([, field]) => {
                        const value = pin[field];
                        return (
                          <td
                            key={field}
                            className="px-3 py-2 align-top tabular-nums wrap-anywhere"
                          >
                            {typeof value === "string" && value ? value : "—"}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}

function TypedComparisonCard({
  title,
  content,
  issuerNames,
  onSelectRowTrace,
  children,
}: {
  title: string;
  content: ComparisonContent;
  issuerNames?: CompareMatrixModeProps["issuerNames"];
  onSelectRowTrace?: CompareMatrixModeProps["onSelectRowTrace"];
  children?: ReactNode;
}) {
  const [trace, setTrace] = useState<CohortComparisonRow | "result" | null>(null);
  return (
    <section
      aria-label={title}
      className="grid w-full min-w-0 gap-3 rounded-ds-md border border-border-hairline bg-surface-card p-4 text-text-primary"
    >
      <header className="flex flex-wrap items-center gap-2">
        <h2 className="me-auto text-body font-semibold">{title}</h2>
        <span className={`${PILL} bg-pastel-grey-fill text-pastel-grey-ink`}>Neutral order</span>
        <button
          type="button"
          aria-label="Claim trace"
          className={`${TRACE_BUTTON} text-small font-medium`}
          onClick={() => {
            setTrace("result");
          }}
        >
          Claim trace
        </button>
      </header>
      {content.matrix ? (
        <CohortTable
          matrix={content.matrix}
          onTrace={(row) => {
            setTrace(row);
            onSelectRowTrace?.(row);
          }}
        />
      ) : (
        content.joint && <JointSynthesis joint={content.joint} issuerNames={issuerNames} />
      )}
      {children}
      {trace !== null && (
        <ComparisonTrace
          content={content}
          trace={trace}
          onClose={() => {
            setTrace(null);
          }}
        />
      )}
    </section>
  );
}

export function KeptComparison({
  attachment,
  issuerNames,
}: {
  attachment: TypedResultAttachmentWire;
  issuerNames?: CompareMatrixModeProps["issuerNames"];
}) {
  const structured = attachment.structured;
  const joint = "parentResults" in structured ? structured : undefined;
  return (
    <TypedComparisonCard
      key={`${attachment.resultId}:${String(attachment.resultVersion)}`}
      title="Kept comparison"
      issuerNames={issuerNames}
      content={{
        ...attachment,
        joint,
        matrix: "rows" in structured ? structured : structured.comparison,
      }}
    />
  );
}

export default function CompareMatrixMode(props?: CompareMatrixModeProps) {
  const {
    workspace,
    hasSession,
    matrix,
    metric = "Figure",
    onSelectCell,
    onPromoteMatrix,
    loading,
    error,
    onRetry,
    unavailable,
    typedResult,
    issuerNames,
    noteWritesEnabled,
    onKeepComparison,
    onSelectRowTrace,
  } = props ?? {};
  if (unavailable)
    return (
      <p role="status" className="p-5">
        This comparison is unavailable.
      </p>
    );
  if (typedResult && !loading && !error) {
    const keep = noteWritesEnabled === true && onKeepComparison;
    return (
      <div className="min-w-0 px-5 py-6">
        <TypedComparisonCard
          key={`${typedResult.resultId}:${String(typedResult.resultVersion)}`}
          title={typedResult.matrix ? TITLE : "Joint Cohort Synthesis"}
          issuerNames={issuerNames}
          content={{
            ...typedResult,
            joint: typedResult.variant === "joint" ? typedResult.payload : undefined,
          }}
          onSelectRowTrace={onSelectRowTrace}
        >
          {keep ? (
            <div>
              <Button
                size="sm"
                onPress={() => {
                  keep(typedResult);
                }}
              >
                Keep to note
              </Button>
            </div>
          ) : (
            <p className="text-small text-text-small-strong">
              {noteWritesEnabled === true
                ? "Keeping to this note is unavailable right now."
                : "Keeping to Research Notes is disabled in this workspace."}
            </p>
          )}
        </TypedComparisonCard>
      </div>
    );
  }
  if (!matrix && !loading && !error) {
    if (hasSession)
      return <NoteModeFrame title={TITLE} description="No comparisons in this session yet." />;
    if (workspace || hasSession === false) {
      return (
        <NoteModeFrame title={TITLE} description="Select a session to view cohort comparisons." />
      );
    }
    return <NoteModeFrame title={TITLE} description={UNAVAILABLE} />;
  }

  const readyMatrix = !loading && !error && matrix?.rows.length ? matrix : undefined;
  return (
    <div className="grid w-full min-w-0 gap-4 px-5 py-6 text-text-primary">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="cs-heading font-display text-h4">{TITLE}</h1>
        {readyMatrix && onPromoteMatrix ? (
          <Button size="sm" className="min-h-8" onPress={onPromoteMatrix}>
            Promote to note
          </Button>
        ) : null}
      </header>
      {error ? (
        <div className="flex flex-wrap items-center gap-3 text-small">
          <p role="alert" className="text-error-text">
            The issuer comparison could not be loaded.
          </p>
          {onRetry ? (
            <button
              type="button"
              className={`${CONTROL} px-2 text-text-link underline`}
              onClick={onRetry}
            >
              Retry
            </button>
          ) : null}
        </div>
      ) : loading ? (
        <p role="status" className="text-body text-text-small-strong">
          Loading issuer comparison…
        </p>
      ) : readyMatrix ? (
        <MatrixTable matrix={readyMatrix} metric={metric} onSelectCell={onSelectCell} />
      ) : (
        <p className="text-body text-text-small-strong">No issuer figures were returned.</p>
      )}
    </div>
  );
}
