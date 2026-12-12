import { ChevronRight } from "@untitledui/icons";
import type { ReactNode } from "react";

/** Keep real rows, including zeroes, in view. Collapse only a nonempty set of missing rows. */
export function CollapsedRows({
  present,
  singular,
  plural,
  description,
  children,
}: {
  /** One flag per row: true if the row has any written figure. */
  present: readonly boolean[];
  singular: string;
  plural: string;
  /** Short description of the shared absence, not the source or limitation sentence. */
  description: string;
  children: ReactNode;
}) {
  if (present.length === 0) return null;
  if (present.some(Boolean)) return children;
  return (
    <details className="motion-none group/missing min-w-0">
      <summary className="flex min-h-8 cursor-pointer list-none items-center gap-2 rounded-ds-xs text-small text-text-secondary focus-visible:ring-2 focus-visible:ring-focus [&::-webkit-details-marker]:hidden">
        <ChevronRight
          aria-hidden="true"
          className="size-4 shrink-0 motion-safe:transition-transform group-open/missing:rotate-90"
        />
        {`${String(present.length)} ${present.length === 1 ? singular : plural} · ${description}`}
      </summary>
      <div className="min-w-0 pt-2">{children}</div>
    </details>
  );
}
