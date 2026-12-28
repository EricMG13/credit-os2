import type { ReactNode } from "react";

const LAYOUT =
  "min-h-0 bg-surface-subtle tabular-nums [&_header_button]:min-h-9 " +
  "[&>[data-iq-nav]_:is(a,button,input)]:min-h-9 " +
  "[&>[data-iq-nav]]:shrink-0 min-[1360px]:[&>[data-iq-nav]]:static " +
  "[&>[data-iq-nav][data-compact]]:static [&>[data-iq-nav][data-compact]]:w-14 " +
  "min-[1280px]:[&>[data-iq-nav]:not([data-compact])]:w-56 max-[1280px]:[&>[data-iq-nav]]:w-full " +
  "[&>[data-iq-nav]]:motion-safe:transition-[width] [&>[data-iq-nav]]:motion-safe:duration-150 " +
  "[&>[data-iq-work]]:motion-safe:transition-opacity " +
  "[&>[data-iq-work]]:motion-safe:duration-150 motion-safe:starting:[&>[data-iq-work]]:opacity-0";

export function IqWorkspacePreview({
  className,
  children,
}: {
  className: string;
  children: ReactNode;
}) {
  return <div className={`${className} ${LAYOUT}`}>{children}</div>;
}
