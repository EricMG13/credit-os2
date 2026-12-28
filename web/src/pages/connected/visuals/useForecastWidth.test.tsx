import { act, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useForecastWidth } from "./useForecastWidth";

function Drawing({ fallback, minimum }: { fallback: number; minimum?: number }) {
  const { ref, width } = useForecastWidth(fallback, minimum);
  return <div ref={ref}>{width}</div>;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it.each([
  { chart: "path", fallback: 872, minimum: 300, narrow: 300 },
  { chart: "cash", fallback: 524, minimum: undefined, narrow: 259 },
  { chart: "breaks", fallback: 400, minimum: 260, narrow: 260 },
])(
  "retains the last positive observed width for $chart and disconnects on unmount",
  ({ fallback, minimum, narrow }) => {
    const observe = vi.fn();
    const disconnect = vi.fn();
    let notify: (entries: { contentRect: { width: number } }[]) => void;
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(callback: typeof notify) {
          notify = callback;
        }
        observe = observe;
        disconnect = disconnect;
      },
    );
    const layoutRead = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect");
    const { container, unmount } = render(<Drawing fallback={fallback} minimum={minimum} />);
    expect(container.textContent).toBe(String(fallback));
    expect(observe).toHaveBeenCalledExactlyOnceWith(container.firstChild);
    expect(layoutRead).not.toHaveBeenCalled();

    act(() => {
      notify([{ contentRect: { width: 600.5 } }]);
    });
    expect(container.textContent).toBe("601");
    act(() => {
      notify([{ contentRect: { width: 259.4 } }]);
    });
    expect(container.textContent).toBe(String(narrow));
    for (const entries of [
      [],
      [{ contentRect: { width: 0 } }],
      [{ contentRect: { width: 0.49 } }],
      [{ contentRect: { width: -1 } }],
    ]) {
      act(() => {
        notify(entries);
      });
      expect(container.textContent).toBe(String(narrow));
    }
    expect(disconnect).not.toHaveBeenCalled();
    unmount();
    expect(disconnect).toHaveBeenCalledTimes(1);
  },
);
