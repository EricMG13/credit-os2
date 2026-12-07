import { Tooltip, TooltipTrigger } from "@/components/base/tooltip/tooltip";
import { cx } from "@/utils/cx";

const WARM_BAND = /^(.+?)–(.+?) warm band$/;

/**
 * S6-Q37: the kit's `temperatureName` is file-local, so Coverage builds the same words itself:
 * "warm: 5.5x to 7.0x band" for a warm band written "5.5x–7.0x warm band"; otherwise "<level>: <band>".
 * It reads the band text only and holds no threshold.
 */
function dotName(level: "warm" | "hot", band: string): string {
  const [, low, high] = (level === "warm" ? WARM_BAND.exec(band) : null) ?? [];
  return low !== undefined && high !== undefined
    ? `warm: ${low} to ${high} band`
    : `${level}: ${band}`;
}

/**
 * The dot a credit figure in a band carries (G-3): amber or red, no text. The band is its tooltip and
 * its accessible name. The dot is centered inside the transparent trigger.
 */
export function TemperatureDot({
  mark,
  className,
}: {
  mark: { level: "warm" | "hot"; band: string };
  className?: string;
}) {
  return (
    <Tooltip title={mark.band}>
      <TooltipTrigger
        data-temperature={mark.level}
        data-band={mark.band}
        aria-label={dotName(mark.level, mark.band)}
        className={cx(
          "inline-flex size-6 flex-none items-center justify-center rounded-ds-full outline-hidden focus-visible:ring-2 focus-visible:ring-offset-2",
          className,
        )}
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
