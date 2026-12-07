/* eslint-disable jsx-a11y/no-redundant-roles -- explicit table roles keep the table semantics when the parts are drawn as stacked blocks on a phone */
import type { ReactNode } from "react";
import { cx } from "@/utils/cx";
import { STACK } from "./evidenceKit";

/** Scrollable region + stacked-on-phone table shell shared by Evidence tables. */
export function StackedEvidenceTable({
  ariaLabel,
  caption,
  headings,
  wrapperClassName,
  children,
}: {
  ariaLabel: string;
  caption: string;
  headings: readonly string[];
  wrapperClassName?: string;
  children: ReactNode;
}) {
  return (
    <div
      role="region"
      aria-label={ariaLabel}
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      className={cx(
        wrapperClassName,
        "min-w-0 overflow-x-auto rounded-ds-md border border-border-hairline",
      )}
    >
      <table role="table" className={STACK.table}>
        <caption className="sr-only">{caption}</caption>
        <thead role="rowgroup" className={STACK.head}>
          <tr role="row">
            {headings.map((heading) => (
              <th key={heading} role="columnheader" scope="col" className="px-4 py-3 font-medium">
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody role="rowgroup" className={STACK.body}>
          {children}
        </tbody>
      </table>
    </div>
  );
}
