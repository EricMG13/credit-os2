import type { ReactElement, ReactNode } from "react";
import { Tooltip, TooltipTrigger } from "@/components/base/tooltip/tooltip";
import { cx } from "@/utils/cx";
import { DeltaBadge, type DeltaBadgeProps } from "./DeltaBadge";

export interface MetricTileProps {
  label: string;
  /** `displayNumber` output, e.g. "2.80x". `null` means no figure: the tile renders nothing. */
  value: string | null;
  /** A second value on the tile, e.g. "PF 6.02x". */
  proForma?: string;
  /** `periodLabel` output, e.g. "FY24". */
  period: string;
  /** `basisTag` output, or `null` when the basis is unread. */
  basis?: string | null;
  /** Omitted or `null` when there is no prior period. */
  delta?: DeltaBadgeProps | null;
  /** The band text is the tooltip, e.g. "5.5x–7.0x warm band". */
  temperature?: { level: "warm" | "hot"; band: string } | null;
  /** The tile's source icon: a `TraceControl` or `TraceButton` element (§1.9.4). */
  source: ReactNode;
  /** Makes the whole tile a link (hover lift). */
  href?: string;
}

const WARM_BAND = /^(.+?)–(.+?) warm band$/;

/** "warm: 5.5x to 7.0x band" for a warm band written "5.5x–7.0x warm band"; otherwise "<level>: <band>". */
export function temperatureName(level: "warm" | "hot", band: string): string {
  const [, low, high] = (level === "warm" ? WARM_BAND.exec(band) : null) ?? [];
  return low !== undefined && high !== undefined
    ? `warm: ${low} to ${high} band`
    : `${level}: ${band}`;
}

const TILE =
  "relative flex min-w-0 flex-col gap-2 rounded-ds-md border border-border-hairline bg-surface-card p-3";
const LINK =
  "transition duration-150 hover:-translate-y-px hover:shadow-card-hover motion-reduce:transition-none motion-reduce:hover:translate-y-0 has-[a:focus-visible]:outline-2 has-[a:focus-visible]:outline-offset-2 has-[a:focus-visible]:outline-focus-ring";
const STRETCH =
  "outline-hidden after:absolute after:inset-0 after:rounded-ds-md after:content-['']";

/** One headline figure: label and source, the value (with its temperature dot), then period, basis and change. */
export function MetricTile({
  label,
  value,
  proForma,
  period,
  basis,
  delta,
  temperature,
  source,
  href,
}: MetricTileProps): ReactElement | null {
  if (value === null) return null;
  const body = (
    <>
      <div className="flex items-start justify-between gap-2">
        {href === undefined ? (
          <span className="text-small font-medium text-text-small-strong">{label}</span>
        ) : (
          <a href={href} className={cx("text-small font-medium text-text-small-strong", STRETCH)}>
            {label}
          </a>
        )}
        <span className="relative z-10 flex size-8 flex-none items-center justify-center">
          {source}
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="text-h2 wrap-anywhere tabular-nums">{value}</span>
        {proForma != null && (
          <span className="text-small text-text-small-strong tabular-nums">{`· ${proForma}`}</span>
        )}
        {temperature != null && (
          <Tooltip title={temperature.band}>
            <TooltipTrigger
              data-temperature={temperature.level}
              data-band={temperature.band}
              aria-label={temperatureName(temperature.level, temperature.band)}
              className={cx(
                "relative z-10 size-8 flex-none rounded-ds-full bg-clip-content p-3 outline-hidden focus-visible:ring-2 focus-visible:ring-offset-2",
                temperature.level === "warm" ? "bg-pastel-amber-ink" : "bg-pastel-red-ink",
              )}
            />
          </Tooltip>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-small text-text-small-strong">
        <span>{basis == null ? period : `${period} · ${basis}`}</span>
        {delta != null && <DeltaBadge {...delta} />}
      </div>
    </>
  );
  return (
    <div
      data-trace-item={source ? true : undefined}
      className={cx(TILE, href !== undefined && LINK)}
    >
      {body}
    </div>
  );
}
