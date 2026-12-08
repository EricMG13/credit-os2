import { createElement } from "react";
import { findingBlocks } from "../../ReportContent";
import { slotSections } from "./foundation/financialSlots";
import { WrittenSections } from "./parts";
import { drawsNothing } from "./read";
import type { LeadProps, ModuleSlot, ModuleSlotContent } from "./types";

export function forwardFindings({ entry, run }: LeadProps): ModuleSlotContent | null {
  const sections = findingBlocks(entry.sections, entry).filter(({ heading }) =>
    /^(?:Key findings|Against the view|What would change it|Contrary evidence and what would change the view)$/iu.test(
      heading,
    ),
  );
  const written = sections.flatMap(({ blocks, heading, line }) => {
    const prose = blocks.filter((block) => block.type === "text");
    return prose.length ? [{ heading, line, prose }] : [];
  });
  if (!written.length) return null;
  return {
    sectionLines: slotSections(
      entry,
      written.flatMap(({ prose }) => prose.map((block) => block.line)),
    ),
    content: createElement(WrittenSections, {
      entry,
      run,
      written,
      className: "grid gap-4",
    }),
  };
}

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
  {
    id: "findings",
    size: "prose",
    label: "Findings",
    title: "Findings",
    read: (lead) => (drawsNothing(lead.entry) ? null : forwardFindings(lead)),
  },
];
