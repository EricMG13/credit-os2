import type { FocusEvent } from "react";

/**
 * R16-37, R16-43: a control focused inside a `.cs-cov-table-wrap` is scrolled fully into the part of the box the
 * sticky header and the pinned Issuer column leave clear. The box has no `scroll-padding` (Chromium applies it to
 * the pinned cells too, so focusing one moved the box sideways), and an axis a control is stuck on is never moved:
 * a control in the pinned column keeps scrollLeft, one in the header keeps scrollTop. The box's own focus (its
 * tab stop) scrolls nothing.
 *
 * R16-44: Chrome scrolls the page before `focusin` fires, so a keyboard focus on a row below the fold can leave the
 * grid box's top (and with it the sticky header) under the app top bar. After the box's own arithmetic, a keyboard
 * focus inside the Coverage grid box scrolls the page back by the overlap. A focus the browser does not mark :focus-visible (after a pointer press), and the
 * other tables' boxes, never move the page.
 */
const TOP_BAR_GAP = 16;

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
  // `:focus-visible` is the browser's own keyboard-focus test (false after a pointer press).
  if (!target.matches(":focus-visible") || box.getAttribute("aria-label") !== "Coverage grid") return;
  const bar = document.querySelector(".cs-topbar");
  if (!bar) return;
  const gap = view.top - (bar.getBoundingClientRect().bottom + TOP_BAR_GAP);
  if (gap < 0) window.scrollBy(0, gap);
}

/** How far to scroll so [start, end] sits in [low, high]; a control wider than the gap lines its start up. */
const shift = (start: number, end: number, low: number, high: number) =>
  start < low ? start - low : end > high ? Math.min(end - high, start - low) : 0;
