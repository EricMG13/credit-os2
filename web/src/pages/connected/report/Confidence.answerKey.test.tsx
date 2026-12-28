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
it("draws a High score as a green pill with its number inside", () => {
  const { container } = draw({ value: 89, band: "High" });
  const meter = screen.getByRole("meter");
  expect(meter).toHaveAttribute("aria-valuenow", "89");
  expect(meter).toHaveAttribute("aria-valuemin", "0");
  expect(meter).toHaveAttribute("aria-valuemax", "100");
  const gauge = container.querySelector("[data-gauge]");
  expect(gauge).not.toBeNull();
  expect(gauge).toHaveTextContent("89");
  expect(gauge?.querySelector("svg")).toBeNull();
  expect(gauge).toHaveClass("text-pastel-green-ink");
  expect(screen.getByText("High")).toBeVisible();
  expect(screen.queryByText(/\/\s*100/)).toBeNull();
  expect(
    [...container.querySelectorAll("[style]")].every(
      (e) => !/%$/.test((e as HTMLElement).style.width),
    ),
  ).toBe(true);
});

it.each([
  [62, "Medium", "text-pastel-amber-ink"],
  [40, "Low", "text-pastel-red-ink"],
  [45, "Needs work", "text-pastel-red-ink"],
])("colours %i / %s", (value, band, cls) => {
  draw({ value, band });
  expect(screen.getByRole("meter")).toHaveClass(cls);
  expect(screen.getByText(band)).toBeVisible();
});

it.each([
  [80, "text-pastel-green-ink"],
  [60, "text-pastel-amber-ink"],
  [30, "text-pastel-red-ink"],
])("colours an unworded score %i by placeholder band", (value, cls) => {
  draw({ value, band: "" });
  expect(screen.getByRole("meter")).toHaveClass(cls);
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
