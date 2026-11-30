import { ArrowDown, ArrowUp } from "@untitledui/icons";
import { ToneMark } from "./ToneMark";
import { changeSign, changeText, tone } from "../signal";

const colour = {
  better: "text-better-mark",
  worse: "text-worse-mark",
  flat: "text-text-secondary",
  none: "text-text-secondary",
} as const;

/** The change against the same metric a year earlier; the sign, arrow, tone shape and word carry the colour. */
export function YearChange({
  metricKey,
  change,
  unit,
  prior,
  current,
  priorValue,
}: {
  metricKey: string;
  change: string;
  unit?: string | null;
  prior: string;
  current?: string | number | null;
  priorValue?: string | number | null;
}) {
  const sign = changeSign(change);
  const kind = tone(metricKey, change, current ?? null, priorValue ?? null);
  return (
    <p
      className={`cs-num flex min-w-0 flex-wrap items-center gap-x-1 text-sm tabular-nums ${colour[kind]}`}
    >
      {sign === 1 && <ArrowUp aria-hidden className="size-4 shrink-0" />}
      {sign === -1 && <ArrowDown aria-hidden className="size-4 shrink-0" />}
      {`${changeText(change, unit)} vs ${prior}`}
      {kind !== "none" && <ToneMark tone={kind} />}
    </p>
  );
}
