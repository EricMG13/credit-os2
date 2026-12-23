import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ConfidenceGauge } from "./ConfidenceGauge";

afterEach(cleanup);

it("shows the written score and band without an SVG", () => {
  const { container } = render(<ConfidenceGauge value={50} band="Medium" />);
  expect(screen.getByRole("meter")).toHaveTextContent("50 · Medium");
  expect(container.querySelector("svg")).toBeNull();
});

it("keeps the written number for historical scores outside the scale", () => {
  const { container } = render(<ConfidenceGauge value={140} band="High" />);
  expect(container.querySelector("svg")).toBeNull();
  expect(screen.getByRole("meter")).toHaveAttribute("aria-valuenow", "140");
});

it("matches the word case-insensitively and draws it as written", () => {
  render(<ConfidenceGauge value={90} word="needs WORK" />);
  expect(screen.getByRole("meter")).toHaveClass("text-pastel-red-ink");
  expect(screen.getByText("needs WORK")).toBeVisible();
});

it("falls back to bands for an unknown word and still draws the word", () => {
  render(<ConfidenceGauge value={80} band="Solid" />);
  expect(screen.getByRole("meter")).toHaveClass("text-pastel-green-ink");
  expect(screen.getByText("Solid")).toBeVisible();
  expect(screen.getByRole("meter")).toHaveAccessibleName("Confidence score 80, Solid");
});

it("names the meter without a band when none is written", () => {
  render(<ConfidenceGauge value={30} band="  " />);
  expect(screen.getByRole("meter")).toHaveAccessibleName("Confidence score 30");
});

it("shows a neutral pill for zero with Insufficient Information (D-05)", () => {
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
  [53, "Low", "text-pastel-red-ink"],
  [78, "High", "text-pastel-green-ink"],
  [0, "Low", "text-pastel-red-ink"],
])("shows a non-ring pill for %i / %s", (value, band, tone) => {
  const { container } = render(<ConfidenceGauge value={value} band={band} />);
  const gauge = container.querySelector("[data-gauge]");
  expect(gauge).toHaveAttribute("role", "meter");
  expect(gauge).toHaveAttribute("aria-valuenow", String(value));
  expect(gauge?.querySelector("svg")).toBeNull();
  expect(gauge).toHaveClass(tone);
  expect(screen.getByText(String(value), { exact: true })).toBeVisible();
  expect(screen.getByText(band, { exact: true })).toBeVisible();
  expect(screen.queryByText("Legacy Archive")).toBeNull();
});

it("shows the archive badge when explicitly marked legacy", () => {
  render(<ConfidenceGauge value={0} word="Low" legacy />);
  expect(screen.getByText("Legacy Archive")).toBeVisible();
});
