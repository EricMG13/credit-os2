import type { ModuleSlot, ModuleSlotContent } from "../types";

/** One row per template slot that read nothing, in slot order (S3's reader replaces the row type). */
export function unfilledSlotRows(
  module: string,
  slots: readonly { slot: ModuleSlot; filled: ModuleSlotContent | null }[],
): {
  kind: "unfilled-slot";
  module: string;
  severity: null;
  reason: string;
  dedupKey: string;
}[] {
  return slots
    .filter(({ filled }) => filled === null)
    .map(({ slot }) => ({
      kind: "unfilled-slot" as const,
      module,
      severity: null,
      reason: `${slot.label}: not in this run`,
      dedupKey: `${module}|unfilled-slot|${slot.id}`,
    }));
}
