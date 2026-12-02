import { useEffect, useRef, type KeyboardEvent } from "react";

/**
 * Home and End on the grid scroll to the first and last row (the table draws only a window of
 * them), then focus that row once it is drawn. When the focused row leaves the window, focus moves to
 * the scroll box so the keyboard is not dropped on the page.
 */
export function useGridKeys(options: {
  box: { current: HTMLElement | null };
  count: number;
  scrollToIndex: (index: number) => void;
  /** Changes whenever the drawn window does. */
  drawn: string;
}) {
  const { box, count, scrollToIndex, drawn } = options;
  const focused = useRef<Element | null>(null);

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    if (
      focused.current &&
      !focused.current.isConnected &&
      document.activeElement === document.body
    ) {
      element.focus();
    }
    if (focused.current && !focused.current.isConnected) focused.current = null;
  }, [box, drawn]);

  return {
    onFocusCapture: (event: { target: EventTarget }) => {
      focused.current = event.target instanceof Element ? event.target : null;
    },
    onKeyDownCapture: (event: KeyboardEvent<HTMLElement>) => {
      const inGrid = event.target instanceof Element && event.target.closest("table") !== null;
      if (!inGrid || count === 0 || (event.key !== "Home" && event.key !== "End")) return;
      event.preventDefault();
      event.stopPropagation();
      const first = event.key === "Home";
      const target = first ? 0 : count - 1;
      scrollToIndex(target);
      // The window redraws after this event, and the box can only scroll as far as what was drawn
      // when it was written: scroll again with the end rows in place, then focus the end row.
      requestAnimationFrame(() => {
        scrollToIndex(target);
        const rows = box.current?.querySelectorAll<HTMLElement>("tbody tr");
        (first ? rows?.[0] : rows?.[rows.length - 1])?.focus();
      });
    },
  };
}
