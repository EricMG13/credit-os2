import type { ReactNode } from "react";

const LAYOUT =
  "min-h-0 bg-zinc-100 tabular-nums [&>[data-iq-nav]]:w-56 [&>[data-iq-work]]:w-[min(376px,100%)] " +
  "min-[1360px]:[&>[data-iq-nav]]:static min-[1360px]:[&>[data-iq-work]]:static " +
  "[&>[data-iq-work]]:shadow-xl min-[1360px]:[&>[data-iq-work]]:shadow-none " +
  "[&_header_button]:min-h-9 [&_[data-iq-work]]:motion-safe:transition-[width] " +
  "[&_[data-iq-work]]:motion-safe:duration-150";

export function IqWorkspacePreview({
  className,
  children,
}: {
  className: string;
  children: ReactNode;
}) {
  return <div className={`${className} ${LAYOUT}`}>{children}</div>;
}
