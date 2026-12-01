import type { FocusEvent } from "react";

/**
 * R16-37, R16-43: a control focused inside a `.cs-cov-table-wrap` is scrolled fully into the part of the box the
 * sticky header and the pinned Issuer column leave clear. The box has no `scroll-padding` (Chromium applies it to
 * the pinned cells too, so focusing one moved the box sideways), and an axis a control is stuck on is never moved:
 * a control in the pinned column keeps scrollLeft, one in the header keeps scrollTop. The box's own focus (its
 * tab stop) scrolls nothing.
 */
export function scrollClear(event: FocusEvent<HTMLElement>): void {
  const box = event.currentTarget;
  const target = event.target;
  if (target === box) return;
  const view = box.getBoundingClientRect();
  const at = target.getBoundingClientRect();
  const pin = box.querySelector("thead th.cs-cov-name")?.getBoundingClientRect().width ?? 0;
  const head = box.querySelector("thead")?.getBoundingClientRect().height ?? 0;
  const left = view.left + box.clientLeft;
  const top = view.top + box.clientTop;
  const dx = target.closest(".cs-cov-name") ? 0 : shift(at.left, at.right, left + pin, left + box.clientWidth);
  const dy = target.closest("thead") ? 0 : shift(at.top, at.bottom, top + head, top + box.clientHeight);
  if (dx) box.scrollLeft += dx;
  if (dy) box.scrollTop += dy;
}

/** How far to scroll so [start, end] sits in [low, high]; a control wider than the gap lines its start up. */
const shift = (start: number, end: number, low: number, high: number) =>
  start < low ? start - low : end > high ? Math.min(end - high, start - low) : 0;
