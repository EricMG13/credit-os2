import { useRef, useState, type ReactNode } from "react";
import { Focusable } from "react-aria-components";
import { Tooltip } from "@/components/base/tooltip/tooltip";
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
  revealClipped = false,
}: {
  name: string;
  folder: string | null | undefined;
  /** The label when it is more than the plain name (a search highlight); defaults to the name. */
  children?: ReactNode;
  /** Reveal the full name on the existing link when a compact row clips it. */
  revealClipped?: boolean;
}) {
  const text = useRef<HTMLSpanElement>(null);
  const [revealed, setRevealed] = useState(false);
  const usable = folder && folder !== "." && folder !== "..";
  if (!usable) {
    return (
      <span data-no-report className="inline-flex items-baseline gap-x-1.5 xl:gap-x-2">
        <span data-text title={name} className="max-w-[14rem] truncate">
          {children ?? name}
        </span>{" "}
        <span className="text-text-tertiary">No report yet</span>
      </span>
    );
  }
  const link = (
    <a
      href={reportPath(folder)}
      title={revealClipped ? undefined : name}
      className={cx(textLinkClass(), "min-h-8")}
    >
      <span ref={text} data-text className="max-w-[14rem] truncate">
        {children ?? name}
      </span>
    </a>
  );
  return revealClipped ? (
    <Tooltip
      title={<span className="wrap-anywhere">{name}</span>}
      placement="bottom start"
      delay={0}
      isOpen={revealed}
      onOpenChange={(open) => {
        const label = text.current;
        setRevealed(open && label !== null && label.scrollWidth > label.clientWidth);
      }}
    >
      <Focusable>{link}</Focusable>
    </Tooltip>
  ) : (
    link
  );
}
