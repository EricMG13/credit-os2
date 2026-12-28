import type { GapFact, PathNote } from "../visuals/ForecastPath";
import type { PublishedTraceContext } from "./PublishedTrace";

/** Whether a recorded gap label ("Base case · FY2026E (2026-01-01 to 2026-12-31)") names the fact's period. */
function labelNames(label: string, { case: name, period }: GapFact) {
  const needle = name === undefined ? ` · ${period}` : `${name} · ${period}`;
  const at = name === undefined ? label.indexOf(needle) : label.startsWith(needle) ? 0 : -1;
  if (at < 0) return false;
  const rest = label.slice(at + needle.length);
  return rest === "" || rest.startsWith(" (");
}

/**
 * Whether the context's recorded gaps already hold this fact: a gap row of the same figure whose
 * segment states the same raw reason against the same period (and case, where one is named).
 */
function recorded(context: PublishedTraceContext, fact: GapFact) {
  const lead = `${fact.reason}: `;
  return (context.notes?.gaps ?? []).some((gap) => {
    if (typeof gap === "string" || gap.label !== fact.row) return false;
    // Segments are "reason: labels" joined by "; ", and a reason may hold "; " itself, so each
    // place the reason starts a segment is read, not a split on the joiner.
    for (let at = gap.value.indexOf(lead); at >= 0; at = gap.value.indexOf(lead, at + 1)) {
      if (at !== 0 && gap.value.slice(at - 2, at) !== "; ") continue;
      const labels = gap.value.slice(at + lead.length).split("; ")[0] ?? "";
      if (labels.split(", ").some((label) => labelNames(label, fact))) return true;
    }
    return false;
  });
}

/**
 * The chart's notes added to its trace context (G-8): caveats as limitations, gap sentences as
 * gaps. A gap sentence is skipped only when the context's recorded gaps hold the same fact (row,
 * case, period and the reason as recorded); every other sentence is kept, so none is lost or doubled.
 */
export function withChartNotes(
  context: PublishedTraceContext,
  notes: readonly PathNote[],
): PublishedTraceContext {
  const gaps = notes
    .filter(({ gap, fact }) => gap && !(fact && recorded(context, fact)))
    .map(({ text }) => text);
  const limitations = notes.filter(({ gap }) => !gap).map(({ text }) => text);
  return {
    ...context,
    notes: {
      ...context.notes,
      gaps: [...(context.notes?.gaps ?? []), ...gaps],
      limitations: [...(context.notes?.limitations ?? []), ...limitations],
    },
  };
}
