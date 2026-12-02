import type { OutputEntry } from "../../../publishedReport";
import { slotSections } from "../foundation/financialSlots";
import { LeadGap, Trace } from "../parts";
import type { ModuleSlotContent } from "../types";

/** The tile a lead shows when its chart is a published gap: the module's reason and a trace to its table. */
export function chartGapTile(
  entry: OutputEntry,
  title: string,
  reason: string,
  href: (line?: number) => string,
): ModuleSlotContent {
  const line = entry.output.chartGaps?.find((gap) => gap.title === title)?.table;
  return {
    presentation: "tile",
    indicator: "gap",
    sectionLines: slotSections(entry, [line]),
    content: (
      <LeadGap
        span={12}
        label={title}
        title={title}
        reason={reason}
        trace={line === undefined ? undefined : <Trace href={href(line)} name={title} />}
      />
    ),
  };
}
