import { useEffect, useState } from "react";

/**
 * The drawn width of an element in pixels, so a chart can draw at 1:1 and keep its text at the size
 * the page sets (DESIGN.md render check: chart text is measured on screen). Until the element is
 * measured, or where the browser cannot measure, `fallback`.
 */
export function useWidth<T extends HTMLElement>(fallback: number) {
  const [node, setNode] = useState<T | null>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    if (!node || typeof ResizeObserver === "undefined") return;
    // Read the laid-out width from the element: a browser reports it, a layout-less test does not.
    const watch = new ResizeObserver(() => {
      if (node.clientWidth > 0) setWidth(node.clientWidth);
    });
    watch.observe(node);
    return () => {
      watch.disconnect();
    };
  }, [node]);
  return [setNode, width] as const;
}
