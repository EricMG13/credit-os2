// Answer key M7 of the 2026-12-19 a11y Mediums (spec v2): the waterfall carries a legend (Increase,
// Decrease, Total) and prints each bar's value as text, so colour is not the only signal.
import { cleanup, render, screen, within } from "@testing-library/react";
import { cloneElement, type ReactElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type * as Recharts from "recharts";
import type { SnapshotPayload } from "../types";
import { EbitdaBridgeChart } from "./EbitdaBridgeChart";
import { makePayload } from "./payload.fixture";
import { TraceContext } from "./TraceButton";

// Draw the chart at a fixed size (jsdom has no layout) so its text can render.
vi.mock("recharts", async (orig) => {
  const real = await orig<typeof Recharts>();
  return {
    ...real,
    ResponsiveContainer: ({ children }: { children: ReactElement }) =>
      cloneElement(children as ReactElement<{ width?: number; height?: number }>, {
        width: 640,
        height: 240,
      }),
  };
});

afterEach(cleanup);

// One positive and one negative add-back: 100 + 12.3 - 4.5 = 107.8.
function bridge(): SnapshotPayload["ebitdaBridge"] {
  return {
    ...makePayload().ebitdaBridge,
    gapReason: null,
    reported: "100",
    realisedAddBacks: [
      { label: "Restructuring", value: "12.3" },
      { label: "Disposal", value: "-4.5" },
    ],
    adjEbitda: "107.8",
    unrealisedAddBacks: [],
    unclassifiedAddBacks: [],
    structuringEbitda: "107.8",
  };
}

function draw(mode: "edit" | "reader") {
  return render(
    <TraceContext.Provider value={{ traceById: {}, onTrace: vi.fn(), mode }}>
      <EbitdaBridgeChart bridge={bridge()} />
    </TraceContext.Provider>,
  );
}

describe.each(["edit", "reader"] as const)(
  "M7 EBITDA bridge colour-independent cues (%s mode)",
  (mode) => {
    it("M7 a visible legend reads Increase, Decrease and Total", () => {
      draw(mode);
      const panel = within(screen.getByRole("region", { name: /EBITDA bridge/ }));
      expect(panel.getByText("Increase")).toBeVisible();
      expect(panel.getByText("Decrease")).toBeVisible();
      expect(panel.getByText("Total")).toBeVisible();
    });

    it("M7 each bar shows its value as text: add-backs signed, totals unsigned", () => {
      draw(mode);
      const region = screen.getByRole("region", { name: /EBITDA bridge/ });
      // Bar labels only: SVG text outside the axes, so a y-axis tick of 100 cannot pass for the label.
      const labels = [...region.querySelectorAll("svg text")]
        .filter((text) => text.closest(".recharts-cartesian-axis") === null)
        .map((text) => text.textContent.trim());
      expect(labels).toContain("+12.3");
      expect(labels).toContain("-4.5");
      expect(labels).toContain("100");
      expect(labels).toContain("107.8");
      expect(labels).not.toContain("+107.8");
      expect(labels).not.toContain("+100");
    });
  },
);
