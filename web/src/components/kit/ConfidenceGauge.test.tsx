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

it("draws a compact neutral pill instead of an empty ring for 0 Insufficient Information (D-05)", () => {
  const { container } = render(<ConfidenceGauge value={0} band="Insufficient Information" />);
  const meter = screen.getByRole("meter");
  expect(meter).toHaveAttribute("aria-label", "Confidence score 0, Insufficient Information");
  expect(meter).toHaveAttribute("aria-valuenow", "0");
  expect(meter).toHaveAttribute("aria-valuemin", "0");
  expect(meter).toHaveAttribute("aria-valuemax", "100");

  const gauge = container.querySelector("[data-gauge]");
  expect(gauge).toBe(meter);
  expect(gauge).toHaveClass("border-border-subtle", "bg-surface-subtle", "text-text-small-strong");
  expect(gauge).toHaveTextContent("0 · Insufficient Information");
  expect(screen.getByText("0", { exact: true })).toBeVisible();
  expect(screen.getByText("Insufficient Information", { exact: true })).toBeVisible();

  expect(container.querySelector("svg")).toBeNull();
  expect(container.querySelector("[data-arc]")).toBeNull();
  expect(container.querySelector(".stroke-pastel-red-ink, .text-pastel-red-ink")).toBeNull();
});

it("matches insufficient bands case-insensitively at zero and preserves the trimmed wording", () => {
  const { container } = render(<ConfidenceGauge value={0} band="  insufficient evidence  " />);
  const meter = screen.getByRole("meter");
  expect(meter).toHaveAttribute("aria-label", "Confidence score 0, insufficient evidence");
  expect(screen.getByText("insufficient evidence", { exact: true })).toBeVisible();
  expect(container.querySelector("svg")).toBeNull();
});

it.each([
  [53, "Low", "stroke-pastel-red-ink"],
  [78, "High", "stroke-pastel-green-ink"],
  [0, "Low", "stroke-pastel-red-ink"],
])("keeps the ring gauge intact for %i / %s", (value, band, arcClass) => {
  const { container } = render(<ConfidenceGauge value={value} band={band} />);
  const gauge = container.querySelector("[data-gauge]");
  expect(gauge).toHaveAttribute("role", "meter");
  expect(gauge).toHaveAttribute("aria-valuenow", String(value));
  expect(gauge?.querySelector("svg")).not.toBeNull();
  const arc = container.querySelector("[data-gauge] svg [data-arc]");
  expect(arc).not.toBeNull();
  expect(arc).toHaveClass(arcClass);
  expect(screen.getByText(String(value), { exact: true })).toBeVisible();
  expect(screen.getByText(band, { exact: true })).toBeVisible();
});
