import { leadFor } from "./leads";
import { unfilledSlotRows } from "./leads/kit/unfilledSlots";
import type { LeadProps } from "./leads/types";
import type { OutputEntry } from "../publishedReport";
import type { ReportView } from "../reportView";
import type { GapReaderRow } from "./gapReader";

/** Each declared slot of the module's lead with what its reader drew; none for a module without slots. */
export function readModuleSlots(props: LeadProps, lead: ReturnType<typeof leadFor>) {
  return lead?.slots?.map((slot) => ({
    slot,
    filled: props.entry.output.parseError ? null : slot.read(props),
  }));
}

/**
 * The unfilled-slot rows of every module output in `entries` that has a lead with slots: the
 * module's selected (or only) output, the one its page draws. Evidence › What's missing lists them.
 */
export function unfilledRowsOf(
  entries: readonly OutputEntry[],
  run: LeadProps["run"],
  view: ReportView,
  snapshot: LeadProps["snapshot"],
): GapReaderRow[] {
  return entries.flatMap((entry) => {
    const module = entry.output.module;
    const sole = entries.filter((other) => other.output.module === module).length === 1;
    if (!entry.selected && !sole) return [];
    const fixed = readModuleSlots(
      { snapshot, run, view, entry, entryIndex: entries.indexOf(entry) },
      leadFor(module, run.pathway),
    );
    return fixed ? unfilledSlotRows(module, fixed) : [];
  });
}
