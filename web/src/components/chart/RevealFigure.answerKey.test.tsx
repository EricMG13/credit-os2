import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MotionConfig, MotionGlobalConfig } from "motion/react";
import { useContext, type ComponentProps, type ComponentType } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { CrossFade, CrossFadeSwapContext } from "@/motion/CrossFade";
import * as tokens from "@/motion/tokens";
import { Bento, Tile } from "@/pages/connected/report/overview/Tile";
import { ChartFrame } from "./ChartFrame";
import { ChartPrintContext } from "./ChartPrintContext";
import { RevealFigure } from "./RevealFigure";

// Widen the fixture's accepted props so the same key type-checks before the props ship.
const Loader: ComponentType<ComponentProps<typeof CrossFade> & { propagateSwap?: boolean }> =
  CrossFade;
const OptInBento: ComponentType<ComponentProps<typeof Bento> & { animate?: boolean }> = Bento;
const clipped = "inset(0% 100% 0% 0%)";

function enableObservation() {
  MotionGlobalConfig.skipAnimations = false;
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      media: query,
      matches: false,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  );
  const watchers = new Map<Element, ObservedIntersection>();

  class ObservedIntersection implements IntersectionObserver {
    readonly root = null;
    readonly rootMargin = "0px";
    readonly scrollMargin = "0px";
    readonly thresholds = [0];

    constructor(private readonly deliver: IntersectionObserverCallback) {}

    observe = vi.fn((target: Element) => watchers.set(target, this));
    unobserve = vi.fn((target: Element) => watchers.delete(target));
    takeRecords = (): IntersectionObserverEntry[] => [];
    disconnect = vi.fn(() => {
      for (const [target, observer] of watchers) {
        if (observer === this) watchers.delete(target);
      }
    });

    emit(target: Element, isIntersecting: boolean) {
      const box = target.getBoundingClientRect();
      this.deliver(
        [
          {
            target,
            isIntersecting,
            intersectionRatio: isIntersecting ? 1 : 0,
            boundingClientRect: box,
            intersectionRect: isIntersecting ? box : new DOMRect(),
            rootBounds: null,
            time: performance.now(),
          },
        ],
        this,
      );
    }
  }

  vi.stubGlobal("IntersectionObserver", ObservedIntersection);
  return watchers;
}

afterEach(() => {
  vi.unstubAllGlobals();
  MotionGlobalConfig.skipAnimations = true;
});

function plot(name: string) {
  return (
    <svg role="img" aria-label={name}>
      <text x="12" y="18">
        1.23×
      </text>
    </svg>
  );
}

function plotContainer(name: string) {
  const parent = screen.getByRole("img", { name }).parentElement;
  assert.ok(parent instanceof HTMLDivElement, `${name} has a dedicated plot container`);
  return parent;
}

function SwapChart({ name }: { name: string }) {
  const swapped = useContext(CrossFadeSwapContext);
  return (
    <>
      <span data-testid={name}>{String(swapped)}</span>
      <RevealFigure>{plot(name)}</RevealFigure>
    </>
  );
}

function expectDrawn(node: HTMLElement) {
  expect(node).toHaveStyle({ clipPath: "none" });
  expect(["", "1"]).toContain(node.style.opacity);
  expect(["", "none"]).toContain(node.style.transform);
}

function sampleTile() {
  return (
    <Tile span={6} label="Overview example">
      Net debt 388
    </Tile>
  );
}

it("retires the CSS reveal module", () => {
  const chartDir = path.dirname(fileURLToPath(import.meta.url));
  expect(existsSync(path.join(chartDir, "RevealFigure.tsx"))).toBe(true);
  expect(existsSync(path.join(chartDir, "RevealFigure.module.css"))).toBe(false);
});

it("exports REVEAL with the D647 duration and the shared easing", () => {
  const reveal: unknown = Reflect.get(tokens, "REVEAL");
  assert.ok(
    reveal && typeof reveal === "object" && "duration" in reveal && "ease" in reveal,
    "REVEAL is exported",
  );
  expect([0.2, 0.32]).toContain(reveal.duration);
  expect(reveal.ease).toEqual(tokens.ENVELOPE.ease);
});

it.each([true, 96] as const)("draws immediately in chart print context %s", (print) => {
  const watchers = enableObservation();
  render(
    <ChartPrintContext value={print}>
      <RevealFigure>{plot("Print chart")}</RevealFigure>
      <OptInBento animate>{sampleTile()}</OptInBento>
    </ChartPrintContext>,
  );

  const tile = screen.getByRole("region", { name: "Overview example" });
  expect(tile.tagName).toBe("SECTION");
  expect(tile).not.toHaveAttribute("data-motion");
  expect(tile).not.toHaveAttribute("style");
  expectDrawn(plotContainer("Print chart"));
  expect(watchers.size).toBe(0);
});

it("draws immediately in an environment without IntersectionObserver", () => {
  enableObservation();
  vi.stubGlobal("IntersectionObserver", undefined);
  render(<RevealFigure>{plot("No observer")}</RevealFigure>);
  expectDrawn(plotContainer("No observer"));
});

it("starts fully clipped, waits for an intersection, and never replays after drawing", async () => {
  const watchers = enableObservation();
  const { rerender } = render(<RevealFigure>{plot("Observed chart")}</RevealFigure>);
  const node = plotContainer("Observed chart");
  const observer = watchers.get(node);
  assert.ok(observer, "the reveal observes its own container");
  expect(node).toHaveAttribute("data-motion");
  expect(node).toHaveStyle({ clipPath: clipped });
  expect(["", "1"]).toContain(node.style.opacity);
  expect(["", "none"]).toContain(node.style.transform);

  act(() => {
    observer.emit(node, false);
  });
  expect(node).toHaveStyle({ clipPath: clipped });
  expect(observer.disconnect).not.toHaveBeenCalled();

  act(() => {
    observer.emit(node, true);
  });
  expect(observer.disconnect).toHaveBeenCalledOnce();
  expect(watchers.has(node)).toBe(false);
  await waitFor(() => {
    expectDrawn(node);
  });

  act(() => {
    observer.emit(node, false);
    observer.emit(node, true);
  });
  rerender(<RevealFigure>{plot("Updated chart")}</RevealFigure>);
  expect(plotContainer("Updated chart")).toBe(node);
  expectDrawn(node);
  expect(watchers.has(node)).toBe(false);
});

it("latches the swap context when the chart mounts", () => {
  const watchers = enableObservation();
  const chart = (swapped: boolean) => (
    <CrossFadeSwapContext value={swapped}>
      <RevealFigure>{plot("Latched chart")}</RevealFigure>
    </CrossFadeSwapContext>
  );
  const { rerender } = render(chart(true));
  const node = plotContainer("Latched chart");
  expectDrawn(node);
  expect(watchers.has(node)).toBe(false);
  rerender(chart(false));
  expect(plotContainer("Latched chart")).toBe(node);
  expectDrawn(node);
  expect(watchers.has(node)).toBe(false);
});

it("draws immediately when mounted directly or through a nested CrossFade in a swapped layer", () => {
  const watchers = enableObservation();
  const { rerender } = render(<CrossFade stateKey="loading">Loading</CrossFade>);
  rerender(
    <CrossFade stateKey="ready">
      <SwapChart name="Direct swap" />
      <CrossFade stateKey="inner">
        <SwapChart name="Nested swap" />
      </CrossFade>
    </CrossFade>,
  );
  expect(screen.getByTestId("Direct swap")).toHaveTextContent("true");
  expect(screen.getByTestId("Nested swap")).toHaveTextContent("true");
  const direct = plotContainer("Direct swap");
  const nested = plotContainer("Nested swap");
  expect({
    directObserved: watchers.has(direct),
    nestedObserved: watchers.has(nested),
  }).toEqual({ directObserved: false, nestedObserved: false });
  expectDrawn(direct);
  expectDrawn(nested);
});

it("lets a long-lived loader opt out of propagating its own swap", () => {
  const watchers = enableObservation();
  const { rerender } = render(
    <Loader stateKey="loading" propagateSwap={false}>
      Loading
    </Loader>,
  );
  rerender(
    <Loader stateKey="ready" propagateSwap={false}>
      <SwapChart name="Loader chart" />
    </Loader>,
  );
  expect(screen.getByTestId("Loader chart")).toHaveTextContent("false");
  const node = plotContainer("Loader chart");
  expect(watchers.has(node)).toBe(true);
  expect(node).toHaveStyle({ clipPath: clipped });
});

it("keeps an inherited swap even when the inner loader opts out", () => {
  const watchers = enableObservation();
  const { rerender } = render(<CrossFade stateKey="loading">Loading</CrossFade>);
  rerender(
    <CrossFade stateKey="ready">
      <Loader stateKey="inner" propagateSwap={false}>
        <SwapChart name="Inherited swap" />
      </Loader>
    </CrossFade>,
  );
  expect(screen.getByTestId("Inherited swap")).toHaveTextContent("true");
  const node = plotContainer("Inherited swap");
  expect(watchers.has(node)).toBe(false);
  expectDrawn(node);
});

it("keeps two ChartFrame references unique and reveals only the plot of each figure", () => {
  const watchers = enableObservation();
  const title = "Net leverage";
  const subtitle = "As published";
  render(
    <>
      {["Base case", "Downside"].map((name) => (
        <ChartFrame key={name} title={title} subtitle={subtitle}>
          {(view) =>
            view === "chart" ? (
              plot(name)
            ) : (
              <table aria-label={name}>
                <tbody>
                  <tr>
                    <td>1.23×</td>
                  </tr>
                </tbody>
              </table>
            )
          }
        </ChartFrame>
      ))}
    </>,
  );
  const figures = screen.getAllByRole("figure", { name: title });
  expect(figures).toHaveLength(2);
  const ids = figures.flatMap((figure) => {
    return (["aria-labelledby", "aria-describedby"] as const).map((attr) => {
      const id = figure.getAttribute(attr);
      assert.ok(id, `figure has ${attr}`);
      const target = document.getElementById(id);
      expect(figure).toContainElement(target);
      expect(target).toHaveTextContent(attr === "aria-labelledby" ? title : subtitle);
      return id;
    });
  });
  expect(new Set(ids).size).toBe(4);

  const base = plotContainer("Base case");
  const downside = plotContainer("Downside");
  expect(base).not.toBe(downside);
  for (const name of ["Base case", "Downside"]) {
    const svg = screen.getByRole("img", { name });
    const numeral = within(svg).getByText("1.23×");
    expect(svg.closest("[data-motion]")).toBe(plotContainer(name));
    expect(svg.matches("[data-motion]")).toBe(false);
    expect(svg.querySelector("[data-motion]")).toBeNull();
    expect(numeral).not.toHaveAttribute("transform");
    expect(numeral).not.toHaveAttribute("style");
  }
  expect(watchers.has(base) && watchers.has(downside)).toBe(true);
  const baseFrame = figures.find((figure) => figure.contains(base));
  assert.ok(baseFrame, "Base case figure contains its plot");
  fireEvent.click(within(baseFrame).getByRole("button", { name: "Table" }));
  const table = within(baseFrame).getByRole("table", { name: "Base case" });
  expect(table.closest("[data-motion]")).toBeNull();
  expect(base).not.toBeInTheDocument();
  expect(downside).toBeInTheDocument();
  expect(watchers.has(base)).toBe(false);
  expect(watchers.has(downside)).toBe(true);
});

it("animates an opted-in tile from 8px and opacity zero to its normal position", async () => {
  enableObservation();
  const { rerender } = render(<OptInBento animate>{sampleTile()}</OptInBento>);
  const tile = screen.getByRole("region", { name: "Overview example" });
  expect(tile.tagName).toBe("SECTION");
  expect(tile).toHaveAttribute("data-motion");
  expect(tile).toHaveStyle({ opacity: "0", transform: "translateY(8px)" });
  await waitFor(() => expect(tile).toHaveStyle({ opacity: "1", transform: "none" }));
  rerender(<OptInBento animate>{sampleTile()}</OptInBento>);
  expect(screen.getByRole("region", { name: "Overview example" })).toBe(tile);
  expect(tile).toHaveStyle({ opacity: "1", transform: "none" });
});

it("does not hide or displace the opted-in tile or chart under reduced motion", () => {
  const watchers = enableObservation();
  render(
    <MotionConfig reducedMotion="always">
      <OptInBento animate>{sampleTile()}</OptInBento>
      <RevealFigure>{plot("Reduced chart")}</RevealFigure>
    </MotionConfig>,
  );
  const tile = screen.getByRole("region", { name: "Overview example" });
  expect(tile.tagName).toBe("SECTION");
  expect(tile).toHaveStyle({ opacity: "1", transform: "none" });
  expectDrawn(plotContainer("Reduced chart"));
  expect(watchers.size).toBe(0);
});

it("keeps a default Bento tile a plain section", () => {
  enableObservation();
  render(<Bento>{sampleTile()}</Bento>);
  const tile = screen.getByRole("region", { name: "Overview example" });
  expect(tile.tagName).toBe("SECTION");
  expect(tile).not.toHaveAttribute("data-motion");
  expect(tile).not.toHaveAttribute("style");
});
