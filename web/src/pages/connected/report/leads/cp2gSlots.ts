import { drawsNothing } from "./read";
import type { ModuleSlot, ModuleSlotContent } from "./types";

const PRESENT_MODEL: ModuleSlotContent = {
  presentation: "tile",
  sectionLines: [],
  content: null,
};

/**
 * Forecast-free slot presence for CP-2G (`moduleSlotRows` / Evidence › What's missing).
 * In `cp2g.tsx`, `forward-model` always returns a non-null tile whenever `!drawsNothing(entry)`.
 */
export const FORWARD_SLOTS_FOR_GAPS: readonly ModuleSlot[] = [
  {
    id: "forward-model",
    size: "table",
    label: "Model",
    title: "Forward model",
    read: (lead) => (drawsNothing(lead.entry) ? null : PRESENT_MODEL),
  },
];
