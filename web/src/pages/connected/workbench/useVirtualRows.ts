import { useCallback, useEffect, useRef, useState } from "react";

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));
type Opts = { count: number; rowHeight?: number; overscan?: number; defaultVisible?: number };

/** Zero-dependency virtual row windowing with a deterministic zero-height jsdom fallback. */
export function useVirtualRows({ count, rowHeight = 36, overscan = 8, defaultVisible = 20 }: Opts) {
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
    const ob = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(sync);
    ob?.observe(node);
    detachRef.current = () => {
      node.removeEventListener("scroll", sync);
      ob?.disconnect();
    };
    sync();
  }, []);
  useEffect(() => () => detachRef.current?.(), []);
  const totalHeight = safeCount * safeRow;
  let visibleStart = 0;
  let visibleEnd = 0;
  if (safeCount > 0) {
    if (height <= 0) {
      visibleStart = Math.min(
        scrollTop > 0 ? Math.floor(scrollTop / safeRow) : 0,
        Math.max(0, safeCount - safeDef),
      );
      visibleEnd = Math.min(safeCount, visibleStart + safeDef);
    } else {
      const c = clamp(scrollTop, 0, Math.max(0, totalHeight - height));
      visibleStart = clamp(Math.floor(c / safeRow) - safeOver, 0, safeCount);
      visibleEnd = clamp(Math.ceil((c + height) / safeRow) + safeOver, visibleStart, safeCount);
    }
  }
  const scrollToIndex = useCallback(
    (index: number) => {
      if (safeCount === 0) return;
      const top = clamp(Math.floor(index), 0, safeCount - 1) * safeRow;
      if (nodeRef.current) nodeRef.current.scrollTop = top;
      setScrollTop(top);
    },
    [safeCount, safeRow],
  );
  return {
    containerRef,
    visibleStart,
    visibleEnd,
    paddingTop: visibleStart * safeRow,
    paddingBottom: Math.max(0, (safeCount - visibleEnd) * safeRow),
    totalHeight,
    scrollToIndex,
  };
}
