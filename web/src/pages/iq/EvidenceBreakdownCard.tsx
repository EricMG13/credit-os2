import { useId } from "react";
import { StatusChip } from "@/components/kit/StatusChip";
import type { PastelRole } from "@/components/kit/StatusChip";
import type { iqEvidenceApi } from "../connected/api/iqEvidenceApi";

type Dimensions = Awaited<ReturnType<typeof iqEvidenceApi.check>>["dimensions"];
type Dimension = keyof Dimensions;

export type EvidenceBreakdown = {
  dimensions: Readonly<Dimensions>;
  gaps?: readonly { field: Dimension | "event"; reason: string }[];
  // The evidence API returns verdicts and gap reasons. Callers can supply the comparison values.
  mismatchDetails?: Readonly<Partial<Record<Dimension, { expected: string; observed: string }>>>;
};

const DIMENSIONS = [
  ["scope", "Scope"],
  ["event_id", "Event"],
  ["event_date", "Date"],
  ["period", "Period"],
  ["instrument", "Instrument"],
  ["terms_version", "Terms version"],
] as const satisfies readonly (readonly [Dimension, string])[];

const STATUS = {
  verified: { label: "Verified", role: "green" },
  mismatch: { label: "Mismatch", role: "red" },
  not_recorded: { label: "Not recorded", role: "amber" },
  not_supplied: { label: "Not supplied", role: "grey" },
  not_applicable: { label: "Not applicable", role: "grey" },
} satisfies Record<Dimensions[Dimension], { label: string; role: PastelRole }>;

const DATE_GAP = new Map([
  ["event_after_run", "Event date is after the run’s as-of date"],
  ["unreadable_date", "A comparison date could not be read"],
]);

function MismatchDetails({
  breakdown,
  dimension,
}: {
  breakdown: EvidenceBreakdown;
  dimension: Dimension;
}) {
  const detail = breakdown.mismatchDetails?.[dimension];
  if (detail === undefined) {
    const gap =
      dimension === "event_date"
        ? breakdown.gaps?.find(({ field }) => field === "event")
        : undefined;
    const reason = gap && DATE_GAP.get(gap.reason);
    return <p>{reason ?? "Expected and observed values unavailable"}</p>;
  }
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1">
      <dt>Expected</dt>
      <dd className="wrap-anywhere text-text-primary">{detail.expected}</dd>
      <dt>Observed</dt>
      <dd className="wrap-anywhere text-text-primary">{detail.observed}</dd>
    </dl>
  );
}

export function EvidenceBreakdownCard({ breakdown }: { breakdown: EvidenceBreakdown }) {
  const headingId = useId();

  return (
    <section
      aria-labelledby={headingId}
      className="w-full max-w-96 rounded-ds-xs border border-border-hairline bg-surface-card text-caption tabular-nums"
    >
      <h3 id={headingId} className="px-3 py-2 text-text-primary">
        Evidence breakdown
      </h3>
      <dl>
        {DIMENSIONS.map(([dimension, label]) => {
          const verdict = breakdown.dimensions[dimension];
          const status = STATUS[verdict];
          return (
            <div
              key={dimension}
              className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 border-t border-border-hairline px-3 py-1"
            >
              <dt className="text-text-small-strong">{label}</dt>
              <dd>
                <StatusChip role={status.role} className="text-caption">
                  {status.label}
                </StatusChip>
              </dd>
              {verdict === "mismatch" ? (
                <dd className="col-span-2 max-w-[74ch] pb-1 text-text-small-strong">
                  <MismatchDetails breakdown={breakdown} dimension={dimension} />
                </dd>
              ) : null}
            </div>
          );
        })}
      </dl>
    </section>
  );
}
