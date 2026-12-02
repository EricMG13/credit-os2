import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import { changeText, movedColour } from "../signal";

/** A dated comparison as one badge: the arrow is the direction, the tint the better or worse tone, the name says both in words. */
export function YearChange({
  metricKey,
  change,
  unit,
  prior,
  current,
  currentPeriod,
  priorValue,
}: {
  metricKey: string;
  change: string;
  unit?: string | null;
  prior: string;
  current?: string | number | null;
  currentPeriod?: string | null;
  priorValue?: string | number | null;
}) {
  const text = changeText(change, unit, { priorPeriod: prior, currentPeriod, priorValue });
  if (!text) return null;
  const { tone, direction } = movedColour(metricKey, change, current, priorValue);
  // A readable change with no direction is a zero change.
  const sign = direction === "up" ? 1 : direction === "down" ? -1 : 0;
  return (
    <p className="cs-num flex min-w-0 flex-wrap items-center gap-x-1">
      <DeltaBadge {...deltaBadgeProps({ text, sign, tone })} />
    </p>
  );
}
