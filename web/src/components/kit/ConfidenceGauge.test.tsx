import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ConfidenceGauge } from "./ConfidenceGauge";

afterEach(cleanup);

it("fills the arc in proportion to the value", () => {
  const { container } = render(<ConfidenceGauge value={50} band="Medium" />);
  const arc = container.querySelector("[data-arc]");
  const total = Number(arc?.getAttribute("stroke-dasharray"));
  expect(Number(arc?.getAttribute("stroke-dashoffset"))).toBeCloseTo(total / 2, 5);
});

it("clamps out-of-range values for the arc but keeps the written number", () => {
  const { container } = render(<ConfidenceGauge value={140} band="High" />);
  expect(Number(container.querySelector("[data-arc]")?.getAttribute("stroke-dashoffset"))).toBe(0);
  expect(screen.getByRole("meter")).toHaveAttribute("aria-valuenow", "140");
});

it("matches the word case-insensitively and draws it as written", () => {
  const { container } = render(<ConfidenceGauge value={90} band="needs WORK" />);
  expect(container.querySelector("[data-arc]")?.classList.contains("stroke-pastel-red-ink")).toBe(
    true,
  );
  expect(screen.getByText("needs WORK")).toBeVisible();
});

it("falls back to bands for an unknown word and still draws the word", () => {
  const { container } = render(<ConfidenceGauge value={80} band="Solid" />);
  expect(container.querySelector("[data-arc]")?.classList.contains("stroke-pastel-green-ink")).toBe(
    true,
  );
  expect(screen.getByText("Solid")).toBeVisible();
  expect(screen.getByRole("meter")).toHaveAccessibleName("Confidence score 80, Solid");
});

it("names the meter without a band when none is written", () => {
  render(<ConfidenceGauge value={30} band="  " />);
  expect(screen.getByRole("meter")).toHaveAccessibleName("Confidence score 30");
});
