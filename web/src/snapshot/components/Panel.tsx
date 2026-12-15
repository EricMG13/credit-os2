// The flat panel every Snapshot block is drawn in, and the two rules they all share.
import type { ReactNode } from "react";

export const orDash = (value: string | null): string =>
  value === null || value === "" ? "–" : value;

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
