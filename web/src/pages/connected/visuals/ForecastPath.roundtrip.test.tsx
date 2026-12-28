import { act, fireEvent, render, screen } from "@testing-library/react";
import { MotionGlobalConfig } from "motion/react";
import { afterEach, expect, it, vi } from "vitest";
import { forecastMeasure } from "../report/forecastData";
import { LeveragePath } from "./ForecastPath";

const clipped = "inset(0% 100% 0% 0%)";
const delivered: IntersectionObserverCallback[] = [];

afterEach(() => {
  vi.unstubAllGlobals();
  MotionGlobalConfig.skipAnimations = true;
});

function measure() {
  const cell = (exact: string) => ({ status: "value", exact, display: `${exact}x` });
  return forecastMeasure(
    {
      cashflow: {
        columns: ["FY2025E", "FY2026E"].map((label) => ({ label, group: "Base case" })),
        rows: [
          {
            label: "Net leverage (net debt / Adj EBITDA)",
            band: "Leverage",
            kind: "multiple",
            total: false,
            cells: [cell("3.0"), cell("2.5")],
          },
        ],
      },
    },
    /^Net leverage\b/,
    /net debt \/ Adj EBITDA/,
  );
}

it("draws the leverage chart in once, not again on return from Table", () => {
  MotionGlobalConfig.skipAnimations = false;
  vi.stubGlobal("matchMedia", (query: string) => ({
    media: query,
    matches: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  delivered.length = 0;
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(deliver: IntersectionObserverCallback) {
        delivered.push(deliver);
      }
      observe = vi.fn();
      disconnect = vi.fn();
      unobserve = vi.fn();
      takeRecords = () => [];
    },
  );
  const { container } = render(
    <LeveragePath
      measure={measure()}
      group="Base case"
      caseName="Base case"
      schedule={{ years: [], offAxis: [] }}
    />,
  );
  const reveal = () => container.querySelector("svg")?.closest("[data-motion]") ?? null;
  expect(reveal()).toHaveStyle({ clipPath: clipped });
  act(() => {
    delivered[0]?.(
      [{ isIntersecting: true }] as IntersectionObserverEntry[],
      {} as IntersectionObserver,
    );
  });

  fireEvent.click(screen.getByRole("button", { name: "Table" }));
  fireEvent.click(screen.getByRole("button", { name: "Chart" }));

  expect(reveal()).not.toBeNull();
  expect(reveal()).not.toHaveStyle({ clipPath: clipped });
  expect(delivered).toHaveLength(1);
});
