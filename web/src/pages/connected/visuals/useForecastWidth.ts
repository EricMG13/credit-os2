import { useLayoutEffect, useRef, useState } from "react";

/** The drawing's width in CSS pixels, so its text keeps its size as the container resizes. */
export function useForecastWidth(fallback: number, minimum = 0) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(fallback);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return;
    const observer = new ResizeObserver(([entry]) => {
      const next = Math.round(entry?.contentRect.width ?? 0);
      if (next > 0) setWidth(Math.max(minimum, next));
    });
    observer.observe(node);
    return () => {
      observer.disconnect();
    };
  }, [minimum]);
  return { ref, width };
}
