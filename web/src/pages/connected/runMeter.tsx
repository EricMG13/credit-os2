import { cx } from "@/utils/cx";

/**
 * The one meter of the run screens: a value against a total, on a track you can see. `name` is
 * its accessible name; `valueText` says the reading in words.
 */
export function Meter({
  value,
  max,
  name,
  valueText,
  className,
}: {
  value: number;
  max: number;
  name: string;
  valueText?: string;
  className?: string;
}) {
  const share = max > 0 ? Math.min(1, Math.max(0, value / max)) * 100 : 0;
  return (
    <div
      role="progressbar"
      aria-label={name}
      aria-valuenow={value}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuetext={valueText}
      className={cx(
        "relative h-2.5 w-full min-w-0 overflow-hidden rounded-ds-full border border-border-container bg-surface-subtle",
        className,
      )}
    >
      <div className="h-full rounded-ds-full bg-chart-1" style={{ width: `${String(share)}%` }} />
    </div>
  );
}
