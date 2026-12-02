import { ConfidenceGauge } from "@/components/kit/ConfidenceGauge";
import { TraceControl } from "@/pages/library/parts/TraceControl";
import type { OutputEntry } from "../publishedReport";

/**
 * The module's published confidence score as a meter from 0 to 100 with its band and one trace
 * control; the reason in words, with the same trace, when the score is missing; nothing for a run
 * that predates it.
 */
export function ModuleConfidence({
  confidence,
  trace,
}: {
  confidence: OutputEntry["output"]["confidence"];
  trace?: string | null;
}) {
  if (!confidence) return null;
  const control = <TraceControl trace={trace} label="Show sources for the confidence score" />;
  if ("missing" in confidence)
    return (
      <div
        role="group"
        aria-label="Confidence score"
        className="flex w-full min-w-0 flex-col gap-1 lg:w-60"
      >
        <div className="flex items-start justify-between gap-2">
          <span className="text-caption text-text-tertiary">Confidence</span>
          {control}
        </div>
        <span className="text-small text-gap-text">Not scored: {confidence.missing}</span>
      </div>
    );
  return (
    <div
      role="group"
      aria-label="Confidence score"
      className="flex w-full min-w-0 flex-col gap-1.5 lg:w-60"
    >
      <div className="flex items-start justify-between gap-2">
        <span className="text-caption text-text-tertiary">Confidence</span>
        {control}
      </div>
      <ConfidenceGauge value={confidence.value} band={confidence.band} />
    </div>
  );
}
