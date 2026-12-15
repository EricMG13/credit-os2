// Six headline figures, typography only.
import type { SnapshotPayload } from "../types";
import { orDash } from "./Panel";
import { TraceButton } from "./TraceButton";

const TILES = [
  ["creditScore", "Credit score"],
  ["valuation", "Valuation"],
  ["ltmAdjEbitda", "LTM Adj. EBITDA"],
  ["ltmNetLeverage", "LTM Net leverage"],
  ["ltmInterestCover", "LTM Interest cover"],
  ["liquidity", "Liquidity"],
] as const;

export function KpiStrip({
  kpis,
  modifiedKpis,
}: {
  kpis: SnapshotPayload["kpis"];
  modifiedKpis?: ReadonlySet<keyof SnapshotPayload["kpis"]>;
}) {
  return (
    <section
      aria-label="Key figures"
      className="grid grid-cols-3 divide-x divide-border-hairline rounded-ds-sm border border-border-container bg-surface-card lg:grid-cols-6"
    >
      {TILES.map(([key, label]) => {
        const card = kpis[key];
        // CS-10: the Valuation tile is the score alone, never a recommendation word.
        const shown = key === "valuation" ? card.value : card.value === null ? null : card.display;
        const modified = modifiedKpis?.has(key) === true;
        return (
          <div key={key} className="p-3">
            <div className="flex items-center justify-between gap-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <h2 className="text-xs font-medium text-text-secondary">{label}</h2>
                {modified && (
                  <span className="rounded-ds-xs bg-pastel-amber-fill px-1.5 py-0.5 text-xs font-medium text-pastel-amber-ink">
                    What-if
                  </span>
                )}
              </div>
              <TraceButton traceId={card.traceId} label={label} />
            </div>
            <p data-testid={`kpi-${key}`} className="text-2xl font-semibold text-text-primary">
              {orDash(shown)}
              {key !== "valuation" &&
                card.value !== null &&
                card.unit !== null &&
                card.unit !== "" &&
                !/[a-zA-Z$£€¥%]/.test(shown ?? "") && (
                  <span className="pl-1 text-sm font-normal text-text-secondary">{card.unit}</span>
                )}
            </p>
            {(key === "valuation" ? [] : card.subline).map((line) => (
              <p key={line} className="text-xs text-text-secondary">
                {line}
              </p>
            ))}
          </div>
        );
      })}
    </section>
  );
}
