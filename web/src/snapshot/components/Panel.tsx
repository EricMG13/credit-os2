// The flat panel every Snapshot block is drawn in, and the two rules they all share.
import type { ReactNode } from "react";

export const orDash = (value: string | null): string =>
  value === null || value === "" ? "–" : value;

export const SELECTED = "bg-surface-selected ring-1 ring-inset ring-action";

export const FIELD =
  "min-h-8 w-full border-0 border-b border-border-control bg-transparent text-sm text-text-primary";

export const BUTTON =
  "inline-flex min-h-8 min-w-8 items-center justify-center gap-1.5 rounded-ds-xs px-3 text-sm font-medium";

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
          <tr
            key={index}
            className={`break-inside-avoid border-t border-border-hairline ${marked?.(index) === true ? SELECTED : ""}`}
          >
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
