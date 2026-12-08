import { slotPassages } from "./kit/slotContent";
import { drawsNothing } from "./read";
import type { LeadProps, ModuleSlot, ModuleSlotContent } from "./types";

export const SECURITY_COMPARABLES_TITLE = "Comparables";
export const SECURITY_MATRIX_TITLE = "Instrument matrix";

const SECURITY_FINDINGS_HEADINGS = [
  "key findings",
  "contrary evidence",
  "contrary evidence and what would change the view",
  "relative value",
  "portfolio fit",
];

export function securityFindingsSlot(lead: LeadProps): ModuleSlotContent | null {
  return slotPassages(lead, SECURITY_FINDINGS_HEADINGS);
}

const PRESENT_SLOT: ModuleSlotContent = {
  presentation: "tile",
  sectionLines: [],
  content: null,
};

/**
 * Recharts-free slot presence for CP-3 (`moduleSlotRows` / Evidence › What's missing).
 * In `cp3.tsx`, `comparisons` and `instruments` always return a non-null tile or gap
 * whenever `!drawsNothing(entry)`, while `findings` depends on `securityFindingsSlot`.
 */
export const SECURITY_SLOTS_FOR_GAPS: readonly ModuleSlot[] = [
  {
    id: "comparables",
    size: "table",
    label: SECURITY_COMPARABLES_TITLE,
    title: SECURITY_COMPARABLES_TITLE,
    read: (lead) => (drawsNothing(lead.entry) ? null : PRESENT_SLOT),
  },
  {
    id: "instrument-matrix",
    size: "table",
    label: "Instruments",
    title: SECURITY_MATRIX_TITLE,
    read: (lead) => (drawsNothing(lead.entry) ? null : PRESENT_SLOT),
  },
  {
    id: "findings",
    size: "prose",
    label: "Findings",
    title: "Findings",
    read: (lead) => (drawsNothing(lead.entry) ? null : securityFindingsSlot(lead)),
  },
];
