import type { ReactNode } from "react";
import { cx } from "@/utils/cx";

const ITEM =
  "flex min-h-8 items-center rounded-ds-sm border px-3 text-small font-medium whitespace-nowrap outline-focus-ring transition duration-100 ease-linear focus-visible:outline-2 focus-visible:outline-offset-2 max-[480px]:min-h-11";
const ON = "border-border-hairline bg-surface-card text-text-primary";
const OFF = "border-transparent text-text-secondary hover:bg-surface-card hover:text-text-primary";

export interface Segment {
  key: string;
  label: ReactNode;
  /** A link segment navigates; without it the segment is a button that calls `onSelect`. */
  href?: string;
  accessibleLabel?: string;
}

/**
 * One segmented control: sections of a page (links, `aria-current`) or views of a tile (buttons,
 * `aria-pressed`). The current segment is a raised card-coloured segment with a hairline border.
 */
export function Segmented({
  label,
  segments,
  current,
  onSelect,
  className,
}: {
  label: string;
  segments: readonly Segment[];
  current: string;
  onSelect?: (key: string) => void;
  className?: string;
}) {
  const frame = cx(
    "flex w-fit max-w-full flex-wrap gap-0.5 rounded-ds-md border border-border-hairline bg-surface-subtle p-1",
    className,
  );
  const items = segments.map((segment) => {
    const on = segment.key === current;
    const classes = cx(ITEM, on ? ON : OFF);
    return segment.href === undefined ? (
      <button
        key={segment.key}
        type="button"
        aria-label={segment.accessibleLabel}
        aria-pressed={on}
        className={cx(classes, "cursor-pointer")}
        onClick={() => onSelect?.(segment.key)}
      >
        {segment.label}
      </button>
    ) : (
      <a
        key={segment.key}
        href={segment.href}
        aria-label={segment.accessibleLabel}
        aria-current={on ? "page" : undefined}
        className={classes}
      >
        {segment.label}
      </a>
    );
  });
  return segments.some((segment) => segment.href !== undefined) ? (
    <nav aria-label={label} className={frame}>
      {items}
    </nav>
  ) : (
    <div role="group" aria-label={label} className={frame}>
      {items}
    </div>
  );
}
