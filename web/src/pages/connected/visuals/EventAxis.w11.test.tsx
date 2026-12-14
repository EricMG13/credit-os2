import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { EventAxis } from "./EventAxis";
import type { EventRecord } from "./EventLane";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const at = (date: string) => Date.parse(`${date}T00:00:00Z`);
const mark = (
  index: number,
  date: string,
  event: string,
  precision: EventRecord["precision"] = "day",
) =>
  ({
    index,
    date,
    precision,
    status: "Scheduled",
    category: "Scheduled",
    event,
    source: "",
    from: at(precision === "month" ? `${date}-01` : date),
    to: at(precision === "month" ? `${date}-28` : date),
  }) as unknown as EventRecord;

function setupPlot(plotPx: number) {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(plotPx);
}

function labelExtent(button: HTMLElement, plotPx: number) {
  const label = button.querySelector<HTMLElement>("[data-event-label]");
  const side = label?.getAttribute("data-label-side");
  const maxWidth = Number.parseFloat(label?.style.maxWidth ?? "0");
  const startPx = (Number.parseFloat(button.style.left) / 100) * plotPx;
  if (side === "left") {
    const right = startPx - 22 - 6;
    return { side, left: right - maxWidth, right };
  }
  if (side === "below") {
    const left = startPx + Number.parseFloat(label?.style.marginLeft || "0");
    return { side, left, right: left + maxWidth };
  }
  const left = startPx + 22 + 6;
  return { side, left, right: left + maxWidth };
}

it.each<[number, ...string[]]>([
  [340, "2024-07-12 Receivables facility capacity increased from USD 450 million"],
  [
    360,
    "2023-03-31 Live year-end swaps and cap became effective",
    "2026-09-30 USD 2,000m swaps mature",
  ],
  [360, "2023-03-31 Swaps entered", "2026-09-30 USD 2,000m swaps mature"],
  [360, "2023-03-31 First event", "2024-09-30 As-of day update", "2026-03-31 Final maturity"],
])("keeps day labels readable and clear of As of at %ipx", (plotPx, ...specs) => {
  setupPlot(plotPx);
  const events = specs.map((s, i) => mark(i, s.slice(0, 10), s.slice(11)));
  const asOf = { time: at("2024-09-30"), text: "2024-09-30" };
  const props = { events, asOf, minPlotPx: 0, rowId: String, onSelect: () => undefined };
  const { container } = render(<EventAxis {...props} />);
  const rule = container.querySelector<HTMLElement>("[data-as-of-rule]");
  const ruleX = (Number.parseFloat(rule?.style.left ?? "") / 100) * plotPx;
  for (const button of within(screen.getByTestId("event-axis")).getAllByRole("button")) {
    const startPx = (Number.parseFloat(button.style.left) / 100) * plotPx;
    const { left, right } = labelExtent(button, plotPx);
    if (startPx <= ruleX) expect(right).toBeLessThanOrEqual(ruleX - 6);
    else expect(left).toBeGreaterThanOrEqual(ruleX + 6);
    expect(right - left).toBeGreaterThanOrEqual(140);
  }
});

it("W-11: keeps truncated mark labels clear of the As-of rule instead of running through it", () => {
  const PLOT = 420;
  setupPlot(PLOT);
  // Swap point mark near middle-right so neither left nor right fits the whole 400px string,
  // and right side crosses ruleX while left side is clear of ruleX!
  render(
    <EventAxis
      events={[
        mark(0, "2024-06-01", "Credit agreement executed"),
        mark(
          1,
          "2025-11-15",
          "Interest-rate swaps fixing USD 500m variable borrowing through maturity",
        ),
        mark(2, "2027-06-30", "Term loan maturity"),
      ]}
      asOf={{ time: at("2026-11-13"), text: "2026-11-13" }}
      minPlotPx={0}
      rowId={(i) => `r-${String(i)}`}
      onSelect={() => undefined}
    />,
  );

  const rule = document.querySelector<HTMLElement>("[data-as-of-rule]");
  const ruleX = (Number.parseFloat(rule?.style.left ?? "0") / 100) * PLOT;
  const swapBtn = screen.getByRole("button", { name: /^Interest-rate swaps fixing/ });
  const ext = labelExtent(swapBtn, PLOT);

  // Label must either stay entirely left of ruleX - 4, or entirely right of ruleX + 4!
  const clearsRule = ext.right <= ruleX - 4 || ext.left >= ruleX + 4;
  expect(clearsRule).toBe(true);
});

it("W-11: grow() does not extend narrowed mark labels across the As-of rule", () => {
  const PLOT = 520;
  setupPlot(PLOT);
  // 5 marks clustered left of As-of trigger NARROW_PX shrinking + grow().
  render(
    <EventAxis
      events={[
        mark(0, "2025-01-10", "First facility execution with long descriptive title"),
        mark(1, "2025-02-15", "Second amendment execution with long descriptive title"),
        mark(2, "2025-03-20", "Third swap confirmation with long descriptive title"),
        mark(3, "2025-04-25", "Fourth hedge confirmation with long descriptive title"),
        mark(4, "2025-05-30", "Fifth covenant compliance filing with long descriptive title"),
        mark(5, "2027-08-01", "Senior notes maturity"),
      ]}
      asOf={{ time: at("2026-11-13"), text: "2026-11-13" }}
      minPlotPx={0}
      rowId={(i) => `r-${String(i)}`}
      onSelect={() => undefined}
    />,
  );

  const rule = document.querySelector<HTMLElement>("[data-as-of-rule]");
  const ruleX = (Number.parseFloat(rule?.style.left ?? "0") / 100) * PLOT;
  const buttons = screen.getAllByRole("button");
  for (const btn of buttons) {
    const label = btn.querySelector<HTMLElement>("[data-event-label]");
    const side = label?.getAttribute("data-label-side");
    if (side === "left" || side === "right") {
      const ext = labelExtent(btn, PLOT);
      const startPx = (Number.parseFloat(btn.style.left) / 100) * PLOT;
      if (startPx < ruleX - 24 && side === "right") {
        expect(ext.right).toBeLessThanOrEqual(ruleX - 4);
      }
      if (startPx > ruleX + 24 && side === "left") {
        expect(ext.left).toBeGreaterThanOrEqual(ruleX + 4);
      }
    }
  }
});

it("W-11: starts the As-of rule below the As-of badge row and flips badge left near right edge on narrow plots", () => {
  const PLOT = 320;
  setupPlot(PLOT);
  // As of at ~74% on a 320px plot: 74% <= 80%, yet 237px + 125px ("As of 13 Nov 2026") > 332px!
  render(
    <EventAxis
      events={[mark(0, "2026-01-01", "Start"), mark(1, "2027-04-01", "End")]}
      asOf={{ time: at("2026-11-13"), text: "2026-11-13" }}
      minPlotPx={0}
      rowId={(i) => `r-${String(i)}`}
      onSelect={() => undefined}
    />,
  );

  const badge = screen.getByText("As of 13 Nov 2026");
  expect(badge).toHaveClass("-translate-x-full");
  const rule = document.querySelector<HTMLElement>("[data-as-of-rule]");
  expect(rule?.parentElement?.parentElement).toHaveClass("top-11");
});
