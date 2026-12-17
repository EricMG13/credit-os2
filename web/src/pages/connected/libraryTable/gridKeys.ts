import {
  useEffect,
  useLayoutEffect,
  useRef,
  type FocusEvent,
  type KeyboardEvent,
  type UIEvent,
} from "react";

const GRID_NAVIGATION = /^(Arrow(Up|Down|Left|Right)|Page(Up|Down)|Home|End|Tab)$/u;

function restoreVisibleRow(box: HTMLElement) {
  const active = document.activeElement;
  const current = active?.closest("tbody tr") ?? null;
  if (active !== document.body && !box.contains(current)) return;

  const header = box.querySelector("thead th");
  if (!header) return;
  const top = header.getBoundingClientRect().bottom;
  const bottom = box.getBoundingClientRect().top + box.clientTop + box.clientHeight;
  const visible = (rect: DOMRect) => rect.top >= top && rect.bottom <= bottom && rect.height > 0;
  const currentRect = current?.getBoundingClientRect();
  if (currentRect && visible(currentRect)) return;

  const anchor = currentRect?.top ?? top;
  let nearest: HTMLElement | null = null;
  let distance = Infinity;
  for (const row of box.querySelectorAll<HTMLElement>("tbody tr")) {
    const rect = row.getBoundingClientRect();
    const gap = Math.abs(rect.top - anchor);
    if (gap < distance && visible(rect)) {
      nearest = row;
      distance = gap;
    }
  }
  const entry = active === document.body && box.querySelector<HTMLElement>('[role="grid"]');
  (nearest || entry || null)?.focus({ preventScroll: true });
}

/**
 * Home and End focus the first and last row once drawn. A scroll that unmounts the focused row
 * may leave React Aria's replacement behind the sticky header. Recover once within that window.
 */
export function useGridKeys(options: {
  box: { current: HTMLElement | null };
  count: number;
  scrollToIndex: (index: number) => void;
  start: number;
  end: number;
}) {
  const { box, count, scrollToIndex, start, end } = options;
  const scroll = useRef<{ top: number; focused: Element | null }>({ top: 0, focused: null });
  const navigationFrame = useRef(0);

  useLayoutEffect(() => {
    const element = box.current;
    const previous = scroll.current.focused;
    if (!element || !previous || navigationFrame.current) return;
    const recover = () => {
      const rows = element.querySelectorAll("tbody tr");
      const drawn =
        rows.length === end - start &&
        (rows.length === 0 || rows[0]?.getAttribute("aria-rowindex") === String(start + 2));
      if (previous.isConnected && !drawn) return;
      observer.disconnect();
      if (scroll.current.focused !== previous) return;
      scroll.current.focused = null;
      if (!previous.isConnected) restoreVisibleRow(element);
    };
    // React Aria may commit the row collection after the scroll window's parent commits.
    const observer = new MutationObserver(recover);
    observer.observe(element, { childList: true, subtree: true });
    recover();
    return () => {
      observer.disconnect();
    };
  }, [box, start, end]);

  useEffect(
    () => () => {
      cancelAnimationFrame(navigationFrame.current);
    },
    [],
  );

  return {
    onBlurCapture: (event: FocusEvent<HTMLElement>) => {
      const next = event.relatedTarget;
      if (next && !event.currentTarget.contains(next)) scroll.current.focused = null;
    },
    onScrollCapture: (event: UIEvent<HTMLElement>) => {
      const element = event.currentTarget;
      if (event.target !== element || element.scrollTop === scroll.current.top) return;
      scroll.current.top = element.scrollTop;
      const active = document.activeElement;
      scroll.current.focused =
        !navigationFrame.current && element.contains(active?.closest("tbody tr") ?? null)
          ? active
          : null;
    },
    onKeyDownCapture: (event: KeyboardEvent<HTMLElement>) => {
      const inGrid = event.target instanceof Element && event.target.closest("table") !== null;
      if (!inGrid || !GRID_NAVIGATION.test(event.key)) return;
      scroll.current.focused = null;
      cancelAnimationFrame(navigationFrame.current);
      // The first frame can focus a Home or End destination and trigger a second scroll event.
      navigationFrame.current = requestAnimationFrame(() => {
        navigationFrame.current = requestAnimationFrame(() => {
          navigationFrame.current = 0;
        });
      });
      if (count === 0 || (event.key !== "Home" && event.key !== "End")) return;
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
