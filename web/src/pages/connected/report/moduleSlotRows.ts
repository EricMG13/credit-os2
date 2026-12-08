import { slotLeadFor } from "./leads/slotLeads";
import { gaugeGapRows } from "./overview/creditGaugeData";
import { unfilledSlotRows } from "./leads/kit/unfilledSlots";
import { moduleNeedsNarrativeGap } from "./narrativeModel";
import type { Lead, LeadProps } from "./leads/types";
import type { OutputEntry } from "../publishedReport";
import type { ReportView } from "../reportView";
import type { GapReaderRow } from "./gapReader";

/** Each declared slot of the module's lead with what its reader drew; none for a module without slots. */
export function readModuleSlots(props: LeadProps, lead: Lead | undefined) {
  return lead?.slots?.map((slot) => ({
    slot,
    filled: props.entry.output.parseError ? null : slot.read(props),
  }));
}

/**
 * A module's unfilled-slot rows, each fact once beside its credit gauge figures' gap rows (G-5):
 * a gauges slot that read nothing is those figure rows, so its own "not in this run" row is dropped
 * whenever the figure rows exist (a blocked handoff has none and keeps the slot row).
 */
export function slotRowsBesideGauges(
  entry: OutputEntry,
  fixed: NonNullable<ReturnType<typeof readModuleSlots>>,
  pathway?: string | null,
): GapReaderRow[] {
  const hasGaugeRows = gaugeGapRows(entry).length > 0;
  const rows = unfilledSlotRows(entry.output.module, fixed).filter(
    ({ dedupKey }) => !(hasGaugeRows && dedupKey.endsWith("|unfilled-slot|gauges")),
  );
  const findingsKey = `${entry.output.module}|unfilled-slot|findings`;
  const hasFindingsSlot = rows.some(
    ({ dedupKey, reason }) => dedupKey === findingsKey || reason === "Findings: not in this run",
  );
  if (!hasFindingsSlot && moduleNeedsNarrativeGap(entry, pathway)) {
    rows.push({
      kind: "unfilled-slot",
      module: entry.output.module,
      severity: null,
      reason: "Findings: not in this run",
      dedupKey: findingsKey,
    });
  }
  return rows;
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
      slotLeadFor(module, run.pathway),
    );
    return fixed ? slotRowsBesideGauges(entry, fixed, run.pathway) : [];
  });
}
