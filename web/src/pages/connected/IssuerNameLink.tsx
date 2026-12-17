import type { ReactNode } from "react";
import { textLinkClass } from "@/pages/run/TextLink";
import { cx } from "@/utils/cx";
import { reportPath } from "./publishedReport";

/**
 * An issuer name that opens the issuer's latest completed report (D362). With no completed
 * report, or a folder that is not a single path segment (`.`, `..`), it is plain text followed
 * by "No report yet".
 */
export function IssuerNameLink({
  name,
  folder,
  children,
}: {
  name: string;
  folder: string | null | undefined;
  /** The label when it is more than the plain name (a search highlight); defaults to the name. */
  children?: ReactNode;
}) {
  const usable = folder && folder !== "." && folder !== "..";
  if (!usable) {
    const status = "No report yet";
    return (
      <span
        data-no-report
        role="group"
        aria-label={`${name} ${status}`}
        className="inline-flex items-baseline gap-x-1.5 xl:gap-x-2"
      >
        <span data-text title={name} className="max-w-[14rem] truncate">
          {children ?? name}
        </span>
        <span className="text-text-tertiary">{status}</span>
      </span>
    );
  }
  return (
    <a href={reportPath(folder)} title={name} className={cx(textLinkClass(), "min-h-8")}>
      <span data-text className="max-w-[14rem] truncate">
        {children ?? name}
      </span>
    </a>
  );
}
