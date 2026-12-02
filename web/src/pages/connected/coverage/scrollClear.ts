import type { FocusEvent } from "react";

/**
 * R16-37: a control focused inside a `.cs-cov-table-wrap` box (the Scatter and Trend tables) is scrolled fully into
 * the part of the box the sticky header leaves clear. The box has no `scroll-padding` (Chromium applies it to sticky
 * cells too), and an axis a control is stuck on is never moved: one in the header keeps scrollTop. The box's own
 * focus (its tab stop) scrolls nothing.
 *
 * The pinned-column branch (R16-43) is gone (the kit pins the first column), and so is R16-44's branch (a keyboard
 * focus under the app top bar): the grid's rows and cells clear the bar through CSS `scroll-margin-top` in
 * clean-sheet-coverage.css (S6-Q38), not through this function.
 */
export function scrollClear(event: FocusEvent<HTMLElement>): void {
  const box = event.currentTarget;
  const target = event.target;
  if (target === box) return;
  const view = box.getBoundingClientRect();
  const at = target.getBoundingClientRect();
  const head = box.querySelector("thead")?.getBoundingClientRect().height ?? 0;
  const left = view.left + box.clientLeft;
  const top = view.top + box.clientTop;
  const dx = shift(at.left, at.right, left, left + box.clientWidth);
  const dy = target.closest("thead")
    ? 0
    : shift(at.top, at.bottom, top + head, top + box.clientHeight);
  if (dx) box.scrollLeft += dx;
  if (dy) box.scrollTop += dy;
}

/** How far to scroll so [start, end] sits in [low, high]; a control wider than the gap lines its start up. */
const shift = (start: number, end: number, low: number, high: number) =>
  start < low ? start - low : end > high ? Math.min(end - high, start - low) : 0;
