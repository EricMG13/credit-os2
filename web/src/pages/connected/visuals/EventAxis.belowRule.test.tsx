import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { EventAxis } from "./EventAxis";
import type { EventRecord } from "./EventLane";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const PLOT = 236;
const at = (date: string) => Date.parse(`${date}T00:00:00Z`);
const record = (index: number, over: Record<string, unknown>) =>
  ({
    index,
    status: "Scheduled",
    category: "Scheduled",
    source: "",
    ...over,
  }) as unknown as EventRecord;
const early = record(0, {
  date: "2026-07-10",
  precision: "day",
  event: "A",
  from: at("2026-07-10"),
  to: at("2026-07-10"),
});
const period = record(1, {
  date: "2026-Q4",
  precision: "quarter",
  event: "Synthetic maturity",
  from: at("2026-10-01"),
  to: at("2026-12-31"),
});

function draw(asOfDate: string | null) {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(PLOT);
  render(
    <EventAxis
      events={[early, period]}
      asOf={asOfDate === null ? null : { time: at(asOfDate), text: asOfDate }}
      rowId={(i) => `r${String(i)}`}
      onSelect={() => undefined}
      minPlotPx={0}
    />,
  );
  const rule = document.querySelector<HTMLElement>("[data-as-of-rule]");
  const ruleX = rule ? (Number.parseFloat(rule.style.left) / 100) * PLOT : null;
  const button = screen.getByRole("button", { name: /^Synthetic maturity,/ });
  const label = button.querySelector<HTMLElement>("[data-event-label]");
  const start = (Number.parseFloat(button.style.left) / 100) * PLOT;
  const left = start + Number.parseFloat(label?.style.marginLeft ?? "0");
  return { ruleX, label, button, left };
}

it("C-S2-EA: a below label the as-of rule would cross moves to the side of the rule that fits, whole", () => {
  const { ruleX, label, left } = draw("2026-12-20");
  const width = Number.parseFloat(label?.style.maxWidth ?? "0");
  expect(label).toHaveAttribute("data-label-side", "below");
  expect(label).toHaveTextContent("Synthetic maturity");
  expect(label?.textContent).not.toContain("…");
  expect(left).toBeGreaterThanOrEqual(0);
  expect(left + width).toBeLessThanOrEqual(PLOT + 1);
  // The rule sits outside the label's extent, with the clear gap kept.
  expect(ruleX).not.toBeNull();
  expect(left + width <= (ruleX ?? 0) - 4 || left >= (ruleX ?? 0) + 4).toBe(true);
  // The early mark's label still has its own row; nothing else is on the bar's label row.
  expect(screen.getByRole("button", { name: /^A,/ }).style.top).toBe("4px");
});

it("C-S2-EA: a below label already clear of the rule is unchanged", () => {
  const without = draw(null);
  expect(without.label).toHaveAttribute("data-label-side", "below");
  cleanup();
  const { label, left, ruleX } = draw("2026-07-20");
  expect(label).toHaveAttribute("data-label-side", "below");
  expect(ruleX).not.toBeNull();
  expect(left).toBeCloseTo(without.left, 0);
});

it("C-S2-EA: a below label that fits on neither side of the rule stays whole at the bar end and drops its background", () => {
  const without = draw(null);
  cleanup();
  const { label, left, ruleX } = draw("2026-11-15");
  const width = Number.parseFloat(label?.style.maxWidth ?? "0");
  // Wider than both the room left of the rule and the room right of it.
  expect(width).toBeGreaterThan((ruleX ?? 0) - 4);
  expect(width).toBeGreaterThan(PLOT - (ruleX ?? 0) - 4);
  expect(label).toHaveAttribute("data-label-side", "below");
  expect(label).toHaveTextContent("Synthetic maturity");
  expect(label?.textContent).not.toContain("…");
  expect(label).not.toHaveClass("bg-surface-card");
  expect(left).toBeGreaterThanOrEqual(0);
  expect(left + width).toBeLessThanOrEqual(PLOT + 1);
  expect(without.label).toHaveClass("bg-surface-card");
});

it("C-S2-EA: a label moved clear of the rule keeps its background", () => {
  const { label } = draw("2026-12-20");
  expect(label).toHaveClass("bg-surface-card");
});
