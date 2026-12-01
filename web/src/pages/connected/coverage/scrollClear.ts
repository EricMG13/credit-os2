import type { FocusEvent } from "react";

/**
 * R16-37: a control focused inside a `.cs-cov-table-wrap` is scrolled fully into the box, clear of the pinned
 * column (its `scroll-padding-left`) and of the box's edges. Chromium leaves a partly visible control where it
 * is, so the scroll padding alone is not enough. The box's own focus (its tab stop) scrolls nothing.
 */
export function scrollClear(event: FocusEvent<HTMLElement>): void {
  if (event.target === event.currentTarget) return;
  event.target.scrollIntoView({ block: "nearest", inline: "nearest" });
}
