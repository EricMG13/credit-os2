import { useState, type ReactElement } from "react";
import { comparatorFor, PeriodChips } from "@/components/kit/PeriodChips";
import { periodKinds } from "@/utils/periodKinds";

/**
 * G-28: the period chips of a page, offering only the kinds its figures hold, FY, LTM, Quarter in
 * that order. A page with no readable period draws none. With `comparator`, the comparison the
 * selected kind makes (YoY or QoQ) is named beside the group, never as a control of its own.
 * The selection does not yet filter a page's figures: the readers hold no quarterly or LTM column
 * (G-29), so a run that holds one kind has nothing to switch to.
 */
export function PeriodControl({
  periods,
  comparator = false,
}: {
  periods: readonly { label: string; kind?: string | null }[];
  comparator?: boolean;
}): ReactElement | null {
  const kinds = periodKinds(periods);
  const [chosen, choose] = useState<(typeof kinds)[number] | null>(null);
  const [first] = kinds;
  if (first === undefined) return null;
  const value = chosen !== null && kinds.includes(chosen) ? chosen : first;
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
      <PeriodChips kinds={kinds} value={value} onChange={choose} />
      {comparator && (
        <span className="text-caption text-text-tertiary">
          Changes compare <span>{comparatorFor(value)}</span>
        </span>
      )}
    </div>
  );
}
