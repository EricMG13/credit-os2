import { motion } from "motion/react";
import { useId, type ReactNode } from "react";
import { SPRING } from "@/motion/tokens";
import { cx } from "@/utils/cx";

const ITEM =
  "relative flex min-h-8 items-center rounded-ds-sm border border-transparent px-3 text-small font-medium whitespace-nowrap outline-focus-ring transition duration-100 ease-linear focus-visible:outline-2 focus-visible:outline-offset-2 forced-colors:border-[Canvas] max-[480px]:min-h-11";
const OFF = "text-text-secondary hover:bg-surface-card hover:text-text-primary";

interface Segment {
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
  const markerId = useId();
  const frame = cx(
    "isolate flex w-fit max-w-full flex-wrap gap-0.5 rounded-ds-md border border-border-hairline bg-surface-subtle p-1",
    className,
  );
  const items = segments.map((segment) => {
    const on = segment.key === current;
    const classes = cx(ITEM, on ? "text-text-primary" : OFF);
    const content = (
      <>
        {on && (
          <motion.span
            aria-hidden="true"
            data-motion
            layoutId={markerId}
            layoutDependency={current}
            initial={false}
            transition={SPRING}
            className="pointer-events-none absolute -inset-px -z-10 rounded-ds-sm border border-border-hairline bg-surface-card print:border-text-primary print:[print-color-adjust:exact] forced-colors:z-0 forced-colors:border-[Highlight] forced-colors:bg-transparent forced-colors:[forced-color-adjust:none]"
          />
        )}
        {segment.label}
      </>
    );
    return segment.href === undefined ? (
      <button
        key={segment.key}
        type="button"
        aria-label={segment.accessibleLabel}
        aria-pressed={on}
        className={cx(classes, "cursor-pointer")}
        onClick={() => onSelect?.(segment.key)}
      >
        {content}
      </button>
    ) : (
      <a
        key={segment.key}
        href={segment.href}
        aria-label={segment.accessibleLabel}
        aria-current={on ? "page" : undefined}
        className={classes}
      >
        {content}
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
