import type { ReactElement } from "react";
import { PeriodChips, type PeriodKind } from "@/components/kit/PeriodChips";
import { periodKinds } from "@/utils/periodKinds";

/**
 * G-28: the period chips of a page, offering only the kinds its figures hold, FY, LTM, Quarter in
 * that order; one kind is one chip, selected. A page with no readable period draws none. The
 * comparison a kind makes (`comparatorFor`) reaches the change badges only, never a caption here.
 *
 * The page holds the selection: every card that follows the chip reads `value`.
 */
export function PeriodControl({
  periods,
  value,
  onChange,
}: {
  periods: readonly { label: string; kind?: string | null }[];
  value: PeriodKind | null;
  onChange: (kind: PeriodKind) => void;
}): ReactElement | null {
  const kinds = periodKinds(periods);
  const [first] = kinds;
  if (first === undefined) return null;
  const selected = value !== null && kinds.includes(value) ? value : first;
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
      <PeriodChips kinds={kinds} value={selected} onChange={onChange} />
    </div>
  );
}
