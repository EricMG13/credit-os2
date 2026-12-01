import { useCallback, useMemo, useRef, useState } from "react";

export const MAX_WINDOW_ROWS = 10_000;

const DEFAULT_BUFFER = 8;

export type RowWindowOptions = {
  /** Rows in the list. Above MAX_WINDOW_ROWS the hook throws a RangeError naming the count (fail loud; controller rule). */
  count: number;
  /** Height in px of row `index`. The caller passes the drawn heights (36 for a Library issuer row). */
  heightOf: (index: number) => number;
  /** Rows drawn beyond each edge of the view. Default 8. */
  buffer?: number;
  /** Px inside the scroll box above the first row: the table's sticky header. Default 0. */
  offset?: number;
};

export type RowWindow = {
  /** Callback ref for the scroll box the caller owns, names and makes focusable. */
  scrollRef: (element: HTMLElement | null) => void;
  /** Draw rows[start, end). */
  start: number;
  end: number;
  /** Px kept above and below the drawn rows; the caller draws a spacer of each outside the table. */
  before: number;
  after: number;
  /** Writes the box's scrollTop so row `index` sits just under the header, and updates the window at once. */
  scrollToIndex: (index: number) => void;
};

type View = { scrollTop: number; clientHeight: number };

const NO_BOX: View = { scrollTop: 0, clientHeight: 0 };

/** Smallest i in [0, count) for which `holds(i)` is true (`holds` is monotone false->true), else count. */
function firstWhere(count: number, holds: (index: number) => boolean): number {
  let low = 0;
  let high = count;
  // Each pass halves [low, high); the bound is log2(count) + 1 passes.
  for (let pass = 0; pass <= 32 && low < high; pass += 1) {
    const mid = Math.floor((low + high) / 2);
    if (holds(mid)) high = mid;
    else low = mid + 1;
  }
  return low;
}

/**
 * Row windowing for a scroll box the caller owns. Draws nothing: the caller renders rows
 * [start, end) between a spacer of `before` px and one of `after` px.
 *
 * Fails loud: more than MAX_WINDOW_ROWS rows throws a RangeError naming the count.
 */
export function useRowWindow(options: RowWindowOptions): RowWindow {
  const { count, heightOf, buffer = DEFAULT_BUFFER, offset = 0 } = options;
  if (count > MAX_WINDOW_ROWS) {
    throw new RangeError(
      `useRowWindow: ${count.toLocaleString("en-US")} rows exceeds the ${MAX_WINDOW_ROWS.toLocaleString("en-US")}-row limit`,
    );
  }

  const top = useMemo(() => {
    const sums = new Float64Array(count + 1);
    for (let i = 0; i < count; i += 1) sums[i + 1] = (sums[i] ?? 0) + heightOf(i);
    return sums;
  }, [count, heightOf]);

  const [view, setView] = useState<View>(NO_BOX);
  const elementRef = useRef<HTMLElement | null>(null);
  const detachRef = useRef<(() => void) | null>(null);

  const scrollRef = useCallback((element: HTMLElement | null) => {
    detachRef.current?.();
    detachRef.current = null;
    elementRef.current = element;
    if (element === null) {
      setView(NO_BOX);
      return;
    }
    const read = () => {
      const next = { scrollTop: element.scrollTop, clientHeight: element.clientHeight };
      setView((prev) =>
        prev.scrollTop === next.scrollTop && prev.clientHeight === next.clientHeight ? prev : next,
      );
    };
    element.addEventListener("scroll", read, { passive: true });
    // ResizeObserver is absent in some environments (jsdom); without it the box is still read on scroll.
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(read);
    observer?.observe(element);
    detachRef.current = () => {
      element.removeEventListener("scroll", read);
      observer?.disconnect();
    };
    read();
  }, []);

  const total = top[count] ?? 0;
  const topOf = (i: number) => top[i] ?? 0;

  const scrollToIndex = (index: number) => {
    const element = elementRef.current;
    if (element === null) return;
    const clamped = Math.min(Math.max(index, 0), Math.max(count - 1, 0));
    const target = Math.min(topOf(clamped), Math.max(0, offset + total - element.clientHeight));
    element.scrollTop = target;
    setView({ scrollTop: element.scrollTop, clientHeight: element.clientHeight });
  };

  const { scrollTop: s, clientHeight: h } = view;
  const first = firstWhere(count, (i) => offset + topOf(i + 1) > s);
  const last = firstWhere(count, (i) => offset + topOf(i) >= s + h) - 1;
  const start = Math.max(0, first - buffer);
  const end = Math.min(count, Math.max(last + 1, first) + buffer);

  return {
    scrollRef,
    start,
    end,
    before: topOf(start),
    after: total - topOf(end),
    scrollToIndex,
  };
}
