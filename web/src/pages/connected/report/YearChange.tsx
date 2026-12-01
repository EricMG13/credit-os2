import { ArrowDown, ArrowUp } from "@untitledui/icons";
import { ToneMark } from "./ToneMark";
import { changeText, movedColour } from "../signal";

/** A dated comparison; the arrow and its word carry the direction as well as its colour. */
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
  const display = changeText(change, unit, { priorPeriod: prior, currentPeriod, priorValue });
  if (!display) return null;
  const { tone, mark, direction } = movedColour(metricKey, change, current, priorValue);
  const Arrow = direction === "up" ? ArrowUp : ArrowDown;
  return (
    <p className="cs-num flex min-w-0 flex-wrap items-center gap-x-1 text-sm tabular-nums">
      {direction && <Arrow aria-hidden className={`size-4 shrink-0 ${mark}`} />}
      {display}
      {tone === "none" ? direction && <span>{direction}</span> : <ToneMark tone={tone} />}
    </p>
  );
}
