import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { RunContext } from "@/pages/library/parts/RunContext";
import { ModuleConfidence } from "./Confidence";

afterEach(cleanup);

type Confidence = Parameters<typeof ModuleConfidence>[0]["confidence"];

function draw(confidence: Confidence) {
  return render(
    <RunContext.Provider value={{ traces: {}, open: () => undefined }}>
      <ModuleConfidence confidence={confidence} trace={null} />
    </RunContext.Provider>,
  );
}
const arc = (container: HTMLElement) => container.querySelector("[data-gauge] svg [data-arc]");

it("draws a High score as a green ring gauge with its number inside", () => {
  const { container } = draw({ value: 89, band: "High" });
  const meter = screen.getByRole("meter");
  expect(meter).toHaveAttribute("aria-valuenow", "89");
  expect(meter).toHaveAttribute("aria-valuemin", "0");
  expect(meter).toHaveAttribute("aria-valuemax", "100");
  const gauge = container.querySelector("[data-gauge]");
  expect(gauge).not.toBeNull();
  expect(gauge).toHaveTextContent("89");
  expect(arc(container)).not.toBeNull();
  expect(arc(container)?.classList.contains("stroke-pastel-green-ink")).toBe(true);
  expect(screen.getByText("High")).toBeVisible();
  expect(screen.queryByText(/\/\s*100/)).toBeNull();
  expect(
    [...container.querySelectorAll("[style]")].every(
      (e) => !/%$/.test((e as HTMLElement).style.width),
    ),
  ).toBe(true);
});

it.each([
  [62, "Medium", "stroke-pastel-amber-ink"],
  [40, "Low", "stroke-pastel-red-ink"],
  [45, "Needs work", "stroke-pastel-red-ink"],
])("colours %i / %s", (value, band, cls) => {
  const { container } = draw({ value, band });
  expect(arc(container)?.classList.contains(cls)).toBe(true);
  expect(screen.getByText(band)).toBeVisible();
});

it.each([
  [80, "stroke-pastel-green-ink"],
  [60, "stroke-pastel-amber-ink"],
  [30, "stroke-pastel-red-ink"],
])("colours an unworded score %i by placeholder band", (value, cls) => {
  const { container } = draw({ value, band: "" });
  expect(arc(container)?.classList.contains(cls)).toBe(true);
  expect(screen.queryByText(/^(High|Medium|Low)$/)).toBeNull();
});

it("says why a score is missing and draws no gauge", () => {
  const { container } = draw({ missing: "no inputs" });
  expect(screen.getByText("Not scored: no inputs")).toBeInTheDocument();
  expect(container.querySelector("[data-gauge]")).toBeNull();
});

it("draws nothing for a run that predates the score", () => {
  const { container } = draw(undefined);
  expect(container.firstChild).toBeNull();
});
