import { Maximize01, Minimize01 } from "@untitledui/icons";
import { type ReactElement, type ReactNode, useState } from "react";
import { cx } from "@/utils/cx";

/** Frozen §1.9.8 contract type; consumers land with S3/S5. @public */
export type BentoSize = "metric" | "list" | "chart" | "table" | "prose";

export interface BentoProps {
  /** "module": rows of at least `--bento-row`. "terminal": `--bento-row-terminal` units (Coverage). */
  density?: "module" | "terminal";
  /** The region's accessible name, when the grid is a landmark. */
  label?: string;
  children: ReactNode;
}

const GRID = "grid grid-cols-12 items-start gap-[var(--bento-gap)] [grid-auto-flow:row_dense]";
const ROWS = {
  module: "[grid-auto-rows:minmax(var(--bento-row),auto)]",
  terminal: "[grid-auto-rows:var(--bento-row-terminal)]",
} as const;

/** The 12-column bento grid; with a label it is a named region. */
export function BentoGrid({ density = "module", label, children }: BentoProps): ReactElement {
  const className = cx(GRID, ROWS[density]);
  if (label) {
    return (
      <section aria-label={label} className={className}>
        {children}
      </section>
    );
  }
  return <div className={className}>{children}</div>;
}

export interface BentoCardProps {
  size: BentoSize;
  /** The card's name; the expand button reads "Expand <title>" and "Collapse <title>". */
  title: string;
  /** Draws only on `chart`: widens the card to the full row. A `table` card spans it already, so
   * it takes no button (one would cover its top-right content). Not kept on reload. */
  expandable?: boolean;
  /** Columns of 12, overriding `size`. For the Coverage layout only: 4, 8 or 12. */
  span?: 4 | 8 | 12;
  /** Row units in the "terminal" density. */
  rows?: number;
  children: ReactNode;
}

/** One cell is 3 columns from 1280 px and 4 columns below it. */
const SIZE_CLASS: Record<BentoSize, string> = {
  metric: "col-span-4 min-[1280px]:col-span-3",
  list: "col-span-8 min-[1280px]:col-span-6",
  chart: "col-span-8 min-[1280px]:col-span-6",
  table: "col-span-12",
  prose: "col-span-8 min-[1280px]:col-span-6 row-span-2",
};
const SPAN_CLASS = {
  4: "col-span-4",
  8: "col-span-8",
  12: "col-span-12",
} as const;
const EXPANDED = "col-span-12";
const CARD =
  "relative min-w-0 rounded-ds-lg border border-border-hairline bg-surface-card p-4 shadow-card";
const EXPAND_BUTTON =
  "absolute top-2 right-4 inline-flex size-8 cursor-pointer items-center justify-center rounded-ds-xs text-text-secondary outline-focus-ring hover:bg-surface-subtle hover:text-text-primary focus-visible:outline-2 focus-visible:outline-offset-2";

/** A card in the grid; empty content draws nothing (the empty rule). */
export function BentoCard({
  size,
  title,
  expandable,
  span,
  rows,
  children,
}: BentoCardProps): ReactElement | null {
  const [expanded, setExpanded] = useState(false);
  if (children === null || children === undefined || children === false) return null;
  const canExpand = expandable === true && size === "chart";
  const width = expanded && canExpand ? EXPANDED : span ? SPAN_CLASS[span] : SIZE_CLASS[size];
  const Icon = expanded ? Minimize01 : Maximize01;
  return (
    <section
      data-bento-card
      aria-label={title}
      className={cx(CARD, width, canExpand && "pt-11")}
      style={rows === undefined ? undefined : { gridRow: `span ${String(rows)}` }}
    >
      {canExpand ? (
        <button
          type="button"
          aria-expanded={expanded}
          aria-label={`${expanded ? "Collapse" : "Expand"} ${title}`}
          className={EXPAND_BUTTON}
          onClick={() => {
            setExpanded((open) => !open);
          }}
        >
          <Icon aria-hidden="true" className="size-4" />
        </button>
      ) : null}
      {children}
    </section>
  );
}
