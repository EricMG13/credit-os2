import { useState, type ReactElement } from "react";
import { comparatorFor, PeriodChips, type PeriodKind } from "@/components/kit/PeriodChips";
import { periodKinds } from "@/utils/periodKinds";

/**
 * G-28: the period chips of a page, offering only the kinds its figures hold, FY, LTM, Quarter in
 * that order; one kind is one chip, selected. A page with no readable period draws none. With
 * `comparator`, the comparison the selected kind makes (YoY or QoQ) is named beside the group,
 * never as a control of its own.
 *
 * Controlled when `value` and `onChange` are given (a page whose cards follow the chip); else the
 * selection is kept here and only the comparator follows it.
 */
export function PeriodControl({
  periods,
  comparator = false,
  value,
  onChange,
}: {
  periods: readonly { label: string; kind?: string | null }[];
  comparator?: boolean;
  value?: PeriodKind | null;
  onChange?: (kind: PeriodKind) => void;
}): ReactElement | null {
  const kinds = periodKinds(periods);
  const [chosen, choose] = useState<PeriodKind | null>(null);
  const [first] = kinds;
  if (first === undefined) return null;
  const held = value ?? chosen;
  const selected = held !== null && kinds.includes(held) ? held : first;
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
      <PeriodChips kinds={kinds} value={selected} onChange={onChange ?? choose} />
      {comparator && (
        <span className="text-caption text-text-tertiary">
          Changes compare <span>{comparatorFor(selected)}</span>
        </span>
      )}
    </div>
  );
}
