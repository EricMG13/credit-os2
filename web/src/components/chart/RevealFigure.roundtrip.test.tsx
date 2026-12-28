import { act, fireEvent, render, screen } from "@testing-library/react";
import { MotionGlobalConfig } from "motion/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChartFrame } from "./ChartFrame";

const clipped = "inset(0% 100% 0% 0%)";
const observers: { deliver: IntersectionObserverCallback; target?: Element }[] = [];

function enableObservation() {
  MotionGlobalConfig.skipAnimations = false;
  vi.stubGlobal("matchMedia", (query: string) => ({
    media: query,
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  observers.length = 0;
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      readonly entry: { deliver: IntersectionObserverCallback; target?: Element };
      constructor(deliver: IntersectionObserverCallback) {
        this.entry = { deliver };
        observers.push(this.entry);
      }
      observe = (target: Element) => {
        this.entry.target = target;
      };
      disconnect = vi.fn();
      unobserve = vi.fn();
      takeRecords = () => [];
    },
  );
}

function intersect(observed: (typeof observers)[number]) {
  act(() => {
    observed.deliver(
      [{ isIntersecting: true, target: observed.target }] as IntersectionObserverEntry[],
      {} as IntersectionObserver,
    );
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  MotionGlobalConfig.skipAnimations = true;
});

const frame = (title: string) => (
  <ChartFrame title={title}>
    {(view) => (view === "chart" ? <svg role="img" aria-label={`${title} chart`} /> : <p>rows</p>)}
  </ChartFrame>
);

it("draws a chart in once when it first appears, not on each return from Table", () => {
  enableObservation();
  render(frame("Net debt path"));
  const first = screen.getByRole("img", { name: "Net debt path chart" }).parentElement;
  expect(first).toHaveStyle({ clipPath: clipped });
  const [watch] = observers;
  expect(watch).toBeDefined();
  if (!watch) return;
  intersect(watch);

  fireEvent.click(screen.getByRole("button", { name: "Table" }));
  fireEvent.click(screen.getByRole("button", { name: "Figure" }));

  const back = screen.getByRole("img", { name: "Net debt path chart" }).parentElement;
  expect(back).not.toHaveStyle({ clipPath: clipped });
  expect(observers).toHaveLength(1);
});

it("keeps the draw-in per mounted figure: a new figure draws in on its own", () => {
  enableObservation();
  const { unmount } = render(frame("First"));
  const [watch] = observers;
  if (watch) intersect(watch);
  unmount();

  render(frame("Second"));
  const second = screen.getByRole("img", { name: "Second chart" }).parentElement;
  expect(second).toHaveStyle({ clipPath: clipped });
});
