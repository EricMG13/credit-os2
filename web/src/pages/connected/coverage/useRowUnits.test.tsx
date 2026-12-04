import { act, cleanup, render } from "@testing-library/react";
import { useRowUnits } from "./useRowUnits";
import type { CardId } from "../coverageBento/layoutRows";

let observed: ((entries: unknown[]) => void) | null = null;
let heightOf: (el: HTMLElement) => number = () => 0;

beforeEach(() => {
  Object.defineProperty(HTMLElement.prototype, "offsetHeight", {
    configurable: true,
    get(this: HTMLElement) {
      return heightOf(this);
    },
  });
  Object.defineProperty(HTMLElement.prototype, "clientHeight", {
    configurable: true,
    get(this: HTMLElement) {
      return Number(this.dataset.client ?? 0);
    },
  });
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(callback: (entries: unknown[]) => void) {
        observed = callback;
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(HTMLElement.prototype, "offsetHeight");
  Reflect.deleteProperty(HTMLElement.prototype, "clientHeight");
  observed = null;
});

const seen = {
  get rows(): Partial<Record<CardId, number>> {
    const text = document.querySelector("output")?.textContent ?? "{}";
    return JSON.parse(text) as Partial<Record<CardId, number>>;
  },
};

function Harness({ ids }: { ids: readonly CardId[] }) {
  const { rows, measure } = useRowUnits(null);
  return (
    <>
      <output>{JSON.stringify(rows)}</output>
      {ids.map((id) => (
        <section key={id} data-card={id} style={{ padding: "16px", border: "1px solid black" }}>
          {id === "scatter" ? (
            <div data-client="100">
              <div ref={measure(id)}>body</div>
            </div>
          ) : (
            <div ref={measure(id)}>body</div>
          )}
        </section>
      ))}
    </>
  );
}

describe("useRowUnits", () => {
  it("gives a card whose wrapper sits in the card its height plus the card's padding and border", () => {
    // wrapper 14 + padding 32 + border 2 = 48 -> 2 units; wrapper 60 -> 94 -> 3 units
    heightOf = (el) => (el.closest("section")?.dataset.card === "strip" ? 14 : 60);
    render(<Harness ids={["strip", "trend"]} />);
    expect(seen.rows.strip).toBe(2);
    expect(seen.rows.trend).toBe(3);
  });

  it("adds, for a wrapper in a scroll box, the card's height less the box's", () => {
    // section 200, box 100, wrapper 150 -> 250 -> 6 units (32n + 16(n-1) >= 250 -> n = 6)
    heightOf = (el) => (el.tagName === "SECTION" ? 200 : 150);
    render(<Harness ids={["scatter"]} />);
    expect(seen.rows.scatter).toBe(6);
  });

  it("reads again when a wrapper resizes, and gives no entry to a card that is gone", () => {
    heightOf = () => 14;
    const { rerender } = render(<Harness ids={["strip", "trend"]} />);
    expect(seen.rows.strip).toBe(2);
    heightOf = (el) => (el.closest("section")?.dataset.card === "strip" ? 100 : 14);
    act(() => {
      observed?.([]);
    });
    expect(seen.rows.strip).toBe(4);
    rerender(<Harness ids={["strip"]} />);
    expect(seen.rows.trend).toBeUndefined();
  });

  it("reads again when the window resizes", () => {
    heightOf = () => 14;
    render(<Harness ids={["strip"]} />);
    heightOf = () => 100;
    act(() => {
      window.dispatchEvent(new Event("resize"));
    });
    expect(seen.rows.strip).toBe(4);
  });
});
