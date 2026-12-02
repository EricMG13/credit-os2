import { Tooltip, TooltipTrigger } from "@/components/base/tooltip/tooltip";
import { temperatureName } from "@/components/kit/MetricTile";
import { cx } from "@/utils/cx";

/**
 * The dot a credit figure in a band carries (G-3): amber or red, no text. The band is its tooltip and
 * its accessible name. The trigger is a transparent 24 px square within the 32 px row (L3); the dot
 * is drawn inside it.
 */
export function TemperatureDot({ mark }: { mark: { level: "warm" | "hot"; band: string } }) {
  return (
    <Tooltip title={mark.band}>
      <TooltipTrigger
        data-temperature={mark.level}
        data-band={mark.band}
        aria-label={temperatureName(mark.level, mark.band)}
        className="inline-flex size-6 flex-none items-center justify-center rounded-ds-full outline-hidden focus-visible:ring-2 focus-visible:ring-offset-2"
      >
        <span
          aria-hidden="true"
          className={cx(
            "size-2 rounded-ds-full",
            mark.level === "warm" ? "bg-pastel-amber-ink" : "bg-pastel-red-ink",
          )}
        />
      </TooltipTrigger>
    </Tooltip>
  );
}
