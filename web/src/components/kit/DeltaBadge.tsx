import { ArrowDown, ArrowUp } from "@untitledui/icons";
import type { ReactElement } from "react";
import { cx } from "@/utils/cx";

/** Frozen §1.9.2 contract type; consumers land with L-S2b. @public */
export type DeltaTone = "better" | "worse" | "flat" | "none";

export interface DeltaBadgeProps {
  /** `changeText(change, unit, comparison)` output, e.g. "+7.1% YoY". The badge formats nothing. */
  text: string;
  /** 1 a rise, -1 a fall, 0 no change. Sets the arrow. */
  sign: -1 | 0 | 1;
  /** `tone(key, change, current, prior)` output. Sets the colour role. */
  tone: DeltaTone;
  /** The sentence a screen reader hears, e.g. "fell 0.95x year on year, better". */
  label: string;
}

const COLOUR: Readonly<Record<DeltaTone, string>> = {
  better: "bg-pastel-green-fill text-pastel-green-ink",
  worse: "bg-pastel-red-fill text-pastel-red-ink",
  flat: "bg-pastel-grey-fill text-pastel-grey-ink",
  none: "bg-pastel-grey-fill text-pastel-grey-ink",
};

/** A change drawn as a pastel badge: an arrow for the direction, the caller's text, the label as its accessible name. */
export function DeltaBadge({ text, sign, tone, label }: DeltaBadgeProps): ReactElement {
  return (
    <span
      role="img"
      aria-label={label}
      data-tone={tone}
      className={cx(
        "inline-flex h-5 items-center gap-0.5 rounded-ds-xs px-1.5 text-caption whitespace-nowrap tabular-nums",
        COLOUR[tone],
      )}
    >
      {sign === 1 && <ArrowUp aria-hidden="true" data-arrow="up" className="size-3 shrink-0" />}
      {sign === -1 && (
        <ArrowDown aria-hidden="true" data-arrow="down" className="size-3 shrink-0" />
      )}
      <span aria-hidden="true">{text}</span>
    </span>
  );
}
