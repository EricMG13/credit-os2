import { Badge } from "@/components/base/badges/badges";
import { isEligibleRun } from "./workbenchApi";
import { WorkbenchBentoCard } from "./WorkbenchBentoCard";
import type { HeatmapCell, QueryRow } from "./workbenchTypes";

const levels = [1, 2, 3, 4, 5];
const edges: Record<number, string> = { 1: "Strongest", 5: "Weakest" };
const title = "Credit Score × Valuation";

type Props = {
  rows: readonly QueryRow[];
  showRec: boolean;
  activeCell: HeatmapCell | null;
  onSelectCell: (cell: HeatmapCell) => void;
  expanded: boolean;
  onToggleExpand: () => void;
};

export const hasScorePair = ({ creditScore, valuationScore }: QueryRow) =>
  levels.includes(creditScore ?? 0) && levels.includes(valuationScore ?? 0);

function countCells(rows: Props["rows"]) {
  const cells = new Map<string, { count: number; capped: boolean }>();
  for (const row of rows) {
    if (!isEligibleRun(row) || !hasScorePair(row)) continue;
    const key = `${String(row.creditScore)}:${String(row.valuationScore)}`;
    const cell = cells.get(key) ?? { count: 0, capped: false };
    const proposed = row.proposedRecommendation ?? row.rawCellRecommendation;
    cell.count += 1;
    cell.capped ||= Boolean(
      row.capped ||
      (row.status === "proposed" &&
        proposed &&
        row.finalRecommendation &&
        proposed !== row.finalRecommendation),
    );
    cells.set(key, cell);
  }
  return cells;
}

export function MonitorHeatmapCard({
  rows,
  showRec,
  activeCell,
  onSelectCell,
  expanded,
  onToggleExpand,
}: Props) {
  const cells = countCells(rows);
  const max = Math.max(1, ...Array.from(cells.values(), ({ count }) => count));
  return (
    <WorkbenchBentoCard
      title={title}
      subtitle={showRec ? "Proposed · Issuer count · Select a cell to filter" : undefined}
      kind={showRec ? "chart" : "table"}
      expanded={expanded}
      onToggleExpand={onToggleExpand}
    >
      {showRec ? (
        <>
          <p className="pb-2 text-center text-small text-text-small-strong">
            Valuation 1 Attractive · 5 Rich
          </p>
          <div role="table" aria-label={title} className="grid gap-1 text-center text-small">
            <div role="row" className="grid grid-cols-6 items-center gap-1">
              {["Credit score", ...levels].map((head, index) => (
                <div
                  role="columnheader"
                  key={head}
                  className={
                    index ? "font-semibold" : "text-left font-medium text-text-small-strong"
                  }
                >
                  {head}
                </div>
              ))}
            </div>
            {levels.map((credit) => (
              <div role="row" key={credit} className="grid grid-cols-6 items-stretch gap-1">
                <div
                  role="rowheader"
                  className="flex flex-col justify-center text-left leading-tight font-medium"
                >
                  <span>{credit}</span>
                  {edges[credit] && (
                    <span className="text-caption text-text-small-strong">{edges[credit]}</span>
                  )}
                </div>
                {levels.map((valuation) => {
                  const cell = cells.get(`${String(credit)}:${String(valuation)}`);
                  const active =
                    activeCell?.credit === credit && activeCell.valuation === valuation;
                  return (
                    <div
                      role="cell"
                      key={valuation}
                      className="min-w-0 rounded-ds-sm bg-surface-subtle"
                    >
                      {cell ? (
                        <button
                          type="button"
                          aria-label={`Credit score ${String(credit)}, valuation ${String(valuation)}, ${String(cell.count)} ${cell.count === 1 ? "issuer" : "issuers"}${cell.capped ? ", capped recommendation" : ""}`}
                          aria-pressed={active}
                          className="flex min-h-12 w-full min-w-0 cursor-pointer flex-col items-center justify-center gap-0.5 rounded-ds-sm px-1 py-1 font-semibold text-text-primary outline-focus hover:ring-1 hover:ring-inset hover:ring-focus focus-visible:outline-2 aria-pressed:ring-2 aria-pressed:ring-inset aria-pressed:ring-focus"
                          style={{
                            backgroundColor: `color-mix(in srgb, var(--color-text-link) ${String(8 + (18 * cell.count) / max)}%, transparent)`,
                          }}
                          onClick={onSelectCell.bind(null, { credit, valuation })}
                        >
                          <span>{cell.count}</span>
                          {cell.capped && (
                            <Badge
                              size="sm"
                              color="gray"
                              className="block max-w-full truncate px-1.5 py-0 text-caption"
                            >
                              Capped
                            </Badge>
                          )}
                        </button>
                      ) : (
                        <span className="flex min-h-12 items-center justify-center text-text-small-strong">
                          0
                        </span>
                      )}
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        </>
      ) : (
        <p className="text-small text-text-small-strong">
          Select a recommendation reference to plot Credit Score × Valuation
        </p>
      )}
    </WorkbenchBentoCard>
  );
}
