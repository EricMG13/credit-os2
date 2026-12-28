import type { ModuleSlot, ModuleSlotContent } from "../types";
import type { GapReaderRow } from "../../gapReader";

/** One row per template slot whose content was not collected, in slot order. */
export function unfilledSlotRows(
  module: string,
  slots: readonly { slot: ModuleSlot; filled: ModuleSlotContent | null }[],
): GapReaderRow[] {
  return slots
    .filter(({ filled }) => filled === null || filled.unfilled === true)
    .map(({ slot }) => ({
      kind: "unfilled-slot" as const,
      module,
      severity: null,
      reason: `${slot.label}: not in this run`,
      dedupKey: `${module}|unfilled-slot|${slot.id}`,
    }));
}
