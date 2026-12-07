import { createContext, useContext } from "react";
import type { NewsPackEvidence } from "@/pages/connected/publishedReport";
import type { SourcedTrace, TraceCitation } from "./TraceParts";

/**
 * Where a report page can look up the citations of the handoff line a trace points at, so every
 * drawer opened on that page says the same thing as the Evidence page. Absent outside a report:
 * a trace there does not know its citations.
 */
export const TraceCitations = createContext<
  ((evidenceItem: string) => TraceCitation[] | undefined) | null
>(null);

export const TraceNewsPack = createContext<NewsPackEvidence | null>(null);

export function useTraceNewsPack() {
  return useContext(TraceNewsPack);
}

type Enrich = (trace: SourcedTrace) => SourcedTrace;
export const TraceMetadata = createContext<Enrich | null>(null);

/** The trace with its citations: its own where it carries them, else the page's lookup by address. */
export function useSourcedTrace(trace: SourcedTrace): SourcedTrace;
export function useSourcedTrace(trace: SourcedTrace | undefined): SourcedTrace | undefined;
export function useSourcedTrace(trace: SourcedTrace | undefined) {
  const lookup = useContext(TraceCitations);
  const enrich = useContext(TraceMetadata);
  if (!trace) return undefined;
  const result =
    trace.notes === undefined && trace.citations === undefined ? (enrich?.(trace) ?? trace) : trace;
  if (result.citations !== undefined || lookup === null) return result;
  const citations = lookup(result.evidenceItem);
  return citations === undefined ? result : { ...result, citations };
}
