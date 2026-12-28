import type { ReactElement } from "react";

/** Spec §6.2's stale mark: the value beside it is the RV book's last good read. */
export function StaleMark(): ReactElement {
  return (
    <span
      title="Last good read of the RV book"
      className="inline-block whitespace-nowrap rounded-ds-sm border border-border-control px-1 text-caption text-text-primary"
    >
      stale
      <span className="sr-only">, last good read of the RV book</span>
    </span>
  );
}
