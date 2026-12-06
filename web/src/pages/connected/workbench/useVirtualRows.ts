import { useCallback, useEffect, useRef, useState } from "react";

/** Zero-dependency virtual row windowing with a deterministic zero-height jsdom fallback. */
export function useVirtualRows({
  count,
  rowHeight = 36,
  overscan = 8,
  defaultVisible = 20,
}: {
  count: number;
  rowHeight?: number;
  overscan?: number;
  defaultVisible?: number;
}) {
  const safeCount = Math.max(0, Math.floor(count));
  const safeRow = Math.max(1, rowHeight);
  const safeOver = Math.max(0, Math.floor(overscan));
  const safeDef = Math.max(1, Math.floor(defaultVisible));
  const [scrollTop, setScrollTop] = useState(0);
  const [height, setHeight] = useState(0);
  const nodeRef = useRef<HTMLDivElement | null>(null);
  const detachRef = useRef<(() => void) | null>(null);

  const containerRef = useCallback((node: HTMLDivElement | null) => {
    detachRef.current?.();
    detachRef.current = null;
    nodeRef.current = node;
    if (!node) return;
    const sync = () => {
      setScrollTop(node.scrollTop);
      setHeight(node.clientHeight);
    };
    node.addEventListener("scroll", sync, { passive: true });
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(sync);
    observer?.observe(node);
    detachRef.current = () => {
      node.removeEventListener("scroll", sync);
      observer?.disconnect();
    };
    sync();
  }, []);

  useEffect(
    () => () => {
      detachRef.current?.();
      detachRef.current = null;
    },
    [],
  );

  const totalHeight = safeCount * safeRow;
  let visibleStart = 0;
  let visibleEnd = 0;
  if (safeCount > 0) {
    if (height <= 0) {
      visibleStart = scrollTop > 0 ? Math.min(safeCount - 1, Math.floor(scrollTop / safeRow)) : 0;
      visibleEnd = Math.min(safeCount, visibleStart + safeDef);
    } else {
      const clamped = Math.max(0, Math.min(scrollTop, Math.max(0, totalHeight - height)));
      visibleStart = Math.max(0, Math.min(safeCount, Math.floor(clamped / safeRow) - safeOver));
      visibleEnd = Math.min(
        safeCount,
        Math.max(visibleStart, Math.ceil((clamped + height) / safeRow) + safeOver),
      );
    }
  }
  const paddingTop = visibleStart * safeRow;
  const paddingBottom = Math.max(0, (safeCount - visibleEnd) * safeRow);
  const scrollToIndex = useCallback(
    (index: number) => {
      if (safeCount === 0) return;
      const targetTop = Math.max(0, Math.min(safeCount - 1, Math.floor(index))) * safeRow;
      if (nodeRef.current) nodeRef.current.scrollTop = targetTop;
      setScrollTop(targetTop);
    },
    [safeCount, safeRow],
  );
  return {
    containerRef,
    visibleStart,
    visibleEnd,
    paddingTop,
    paddingBottom,
    totalHeight,
    scrollToIndex,
  };
}
