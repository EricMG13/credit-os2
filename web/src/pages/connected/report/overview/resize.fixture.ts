/** A ResizeObserver stub reporting every observed element as `width` × 240 pixels. */
export function fixedResizeObserver(width: number): typeof ResizeObserver {
  return class FixedResizeObserver implements ResizeObserver {
    constructor(private readonly callback: ResizeObserverCallback) {}
    observe(target: Element): void {
      const rect = { width, height: 240, x: 0, y: 0, top: 0, left: 0, right: width, bottom: 240 };
      const size = [{ inlineSize: width, blockSize: 240 }];
      this.callback(
        [
          {
            target,
            contentRect: { ...rect, toJSON: () => rect },
            borderBoxSize: size,
            contentBoxSize: size,
            devicePixelContentBoxSize: size,
          },
        ],
        this,
      );
    }
    unobserve(): void {}
    disconnect(): void {}
  };
}

/** Every frame measured at `width` pixels until the returned restore is called. */
export function measuredAt(width: number) {
  const Original = globalThis.ResizeObserver;
  globalThis.ResizeObserver = fixedResizeObserver(width);
  return () => {
    globalThis.ResizeObserver = Original;
  };
}
