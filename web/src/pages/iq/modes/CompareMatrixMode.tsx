import { Button } from "@/components/base/buttons/button";
import { scrollRegion } from "../../connected/report/overview/useFrameWidth";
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

export default function CompareMatrixMode(props?: CompareMatrixModeProps) {
  const {
    workspace,
    matrix,
    metric = "Figure",
    onSelectCell,
    onPromoteMatrix,
    loading,
    error,
    onRetry,
  } = props ?? {};
  if (!matrix && !loading && !error) {
    if (workspace) {
      return (
        <NoteModeFrame
          title={TITLE}
          description="Side-by-side cross-issuer Compare matrices are held for a later wave."
        >
          <p className="rounded-ds-md border border-border-hairline bg-surface-subtle p-4 text-small text-text-small-strong">
            No IQ cohort statistics are calculated or shown here.
          </p>
        </NoteModeFrame>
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
