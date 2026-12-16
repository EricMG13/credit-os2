// The flat panel every Snapshot block is drawn in, and the two rules they all share.
import type { ReactNode } from "react";
import type { RecommendationPortfolio } from "../types";

export const FOCUS_RING =
  "focus-visible:outline-2 focus-visible:outline-offset-0 " +
  "focus-visible:outline-focus focus-visible:outline-solid";

export const orDash = (value: string | null): string =>
  value === null || value.trim() === "" ? "–" : value;

export const SELECTED = "bg-surface-selected ring-1 ring-inset ring-action";

// The quiet editable surface every Snapshot field shares; callers add size, padding and border.
export const QUIET_SURFACE =
  "rounded-ds-sm bg-transparent text-sm text-text-primary transition-colors duration-150 " +
  "motion-reduce:transition-none hover:bg-surface-subtle focus:border-border-control " +
  `focus:bg-surface-card ${FOCUS_RING}`;

export const FIELD_BASE = `min-h-8 border border-border-hairline px-2 py-1 ${QUIET_SURFACE}`;

export const FIELD = `${FIELD_BASE} w-full`;

export const BUTTON =
  "inline-flex min-h-8 min-w-8 items-center justify-center gap-1.5 rounded-ds-xs px-3 " +
  `text-sm font-medium ${FOCUS_RING}`;

const TR_BASE = "break-inside-avoid border-t border-border-hairline";

// The hold, breach, not-read and message lines a portfolio carries, shared by the strip and tab 3.
export function portfolioNotes(portfolio: RecommendationPortfolio): string[] {
  return [
    portfolio.heldToMw ? "Held to 3 · MW" : "",
    portfolio.breachedLimits.length > 0
      ? `Limits breached: ${portfolio.breachedLimits.join(", ")}`
      : "",
    portfolio.notReadLimits.length > 0
      ? `Limits not read: ${portfolio.notReadLimits.join(", ")}`
      : "",
    portfolio.message,
  ].filter(Boolean);
}

export function Panel({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      aria-label={title}
      className="rounded-ds-sm border border-border-container bg-surface-card p-4"
    >
      <div className="flex items-center justify-between gap-2 pb-2">
        <h2 className="text-sm font-semibold text-text-primary">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

// A hairline-ruled semantic table; every cell is already a node, every row keyed by its first cell.
export function Table({
  heads,
  rows,
  marked,
}: {
  heads: readonly string[];
  rows: readonly (readonly ReactNode[])[];
  marked?: (row: number) => boolean;
}) {
  return (
    <table className="w-full text-left text-sm text-text-primary">
      <thead>
        <tr className="text-xs text-text-secondary">
          {heads.map((head) => (
            <th key={head} scope="col" className="py-1 pr-3 font-medium">
              {head}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((cells, index) => (
          <tr key={index} className={`${TR_BASE} ${marked?.(index) === true ? SELECTED : ""}`}>
            {cells.map((cell, column) => (
              <td key={column} className="py-1 pr-3 align-top">
                {cell}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
