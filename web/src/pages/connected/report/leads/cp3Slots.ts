import { drawsNothing } from "./read";
import type { ModuleSlot, ModuleSlotContent } from "./types";

export const SECURITY_COMPARABLES_TITLE = "Comparables";
export const SECURITY_MATRIX_TITLE = "Instrument matrix";

const PRESENT_SLOT: ModuleSlotContent = {
  presentation: "tile",
  sectionLines: [],
  content: null,
};

/**
 * Recharts-free slot presence for CP-3 (`moduleSlotRows` / Evidence › What's missing).
 * In `cp3.tsx`, `comparisons` and `instruments` always return a non-null tile or gap
 * whenever `!drawsNothing(entry)`.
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
];
