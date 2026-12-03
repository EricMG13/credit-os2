import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import { changeSign, changeText, tone } from "../signal";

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
  const sign = changeSign(change);
  // A change whose sign cannot be read is drawn as its text alone: no arrow, no tone, never "unchanged".
  if (sign === null) return <p className="cs-num min-w-0 text-caption tabular-nums">{text}</p>;
  return (
    <p className="cs-num flex min-w-0 flex-wrap items-center gap-x-1">
      <DeltaBadge
        {...deltaBadgeProps({ text, sign, tone: tone(metricKey, change, current, priorValue) })}
      />
    </p>
  );
}
