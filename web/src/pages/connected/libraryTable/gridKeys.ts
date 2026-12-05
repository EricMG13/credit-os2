import { useEffect, useRef, type KeyboardEvent } from "react";

/**
 * Home and End on the grid scroll to the first and last row (the table draws only a window of
 * them), then focus that row once it is drawn. The scroll box takes no focus of its own (it has no
 * tabindex, so the grid is the one tab stop): when the focused row leaves the window, the focus() call
 * below does nothing and focus rests on the page body until the next key or click.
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
      // A no-op while the box has no tabindex (E-LB-08); kept for a caller whose box is focusable.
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
      // The window redraws after this event; focus the end row once it is there.
      requestAnimationFrame(() => {
        const rows = box.current?.querySelectorAll<HTMLElement>("tbody tr");
        (first ? rows?.[0] : rows?.[rows.length - 1])?.focus();
      });
    },
  };
}
