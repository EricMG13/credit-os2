/* eslint-disable jsx-a11y/aria-role -- `role` is StatusChip's colour-role prop, not an ARIA role */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PeriodChips, comparatorFor } from "./PeriodChips";
import { StatusChip, recommendationRole, relativeValueRole } from "./StatusChip";
import { ToggleChips } from "./ToggleChips";

afterEach(cleanup);

it("draws only the period kinds supplied", () => {
  render(<PeriodChips kinds={["FY"]} value="FY" onChange={vi.fn()} />);
  const chips = screen.getAllByRole("radio");
  expect(chips).toHaveLength(1);
  expect(screen.getByRole("radio", { name: "FY" })).toHaveAttribute("aria-checked", "true");
  expect(screen.queryByRole("radio", { name: "LTM" })).toBeNull();
  expect(screen.queryByRole("radio", { name: "Quarter" })).toBeNull();
  expect(screen.getByRole("radiogroup")).toBeInTheDocument();
});

it("draws nothing when no period kind is supplied", () => {
  const { container } = render(<PeriodChips kinds={[]} value="FY" onChange={vi.fn()} />);
  expect(container.firstChild).toBeNull();
});

it("pairs each period kind with its comparator", () => {
  expect(comparatorFor("Quarter")).toBe("QoQ");
  expect(comparatorFor("LTM")).toBe("YoY");
  expect(comparatorFor("FY")).toBe("YoY");
});

it("draws a named toggle group and reports the chosen option", () => {
  const onChange = vi.fn();
  render(
    <ToggleChips
      label="Case"
      options={[
        { value: "base", label: "Base" },
        { value: "downside", label: "Downside" },
      ]}
      value="base"
      onChange={onChange}
    />,
  );
  expect(screen.getByRole("radiogroup", { name: "Case" })).toBeInTheDocument();
  expect(screen.getByRole("radiogroup", { name: "Case" })).toHaveClass("border-border-hairline");
  const base = screen.getByRole("radio", { name: "Base" });
  expect(base).toHaveClass(
    "border-success-edge",
    "bg-surface-selected",
    "text-pastel-blue-ink",
    "focus-visible:outline-2",
  );
  expect(base.className).not.toMatch(/border-border-(?:control|strong)/);
  fireEvent.click(screen.getByRole("radio", { name: "Downside" }));
  expect(onChange).toHaveBeenCalledWith("downside");
});

it("draws no toggle group without options", () => {
  const { container } = render(
    <ToggleChips label="Case" options={[]} value="base" onChange={vi.fn()} />,
  );
  expect(container.firstChild).toBeNull();
});

it("maps relative value words to roles", () => {
  expect(relativeValueRole("Fair")).toBe("grey");
  expect(relativeValueRole("Unclear")).toBe("amber");
  expect(relativeValueRole("attractive")).toBe("green");
  expect(relativeValueRole("Expensive")).toBe("red");
});

it("maps recommendation words to roles", () => {
  expect(recommendationRole("Requires More Work")).toBe("amber");
  expect(recommendationRole("Neutral")).toBeNull();
  expect(recommendationRole("OW")).toBe("green");
  expect(recommendationRole("UW")).toBe("red");
  expect(recommendationRole("MW")).toBe("grey");
});

it("draws an amber chip with the amber fill and ink", () => {
  const { container } = render(<StatusChip role="amber">Requires More Work</StatusChip>);
  expect(screen.getByText("Requires More Work")).toBeInTheDocument();
  expect(container.querySelector('[data-role="amber"]')).toHaveClass(
    "bg-pastel-amber-fill",
    "text-pastel-amber-ink",
  );
});

it("draws a role-less chip as an outline", () => {
  const { container } = render(<StatusChip role={null}>Neutral</StatusChip>);
  expect(screen.getByText("Neutral")).toBeInTheDocument();
  const chip = container.querySelector('[data-role="outline"]');
  expect(chip).not.toBeNull();
  expect(chip?.className ?? "").not.toMatch(/bg-pastel/);
});

it("draws a count beside the label", () => {
  const { container } = render(
    <StatusChip role="red" count={1}>
      Material
    </StatusChip>,
  );
  expect(container.textContent).toMatch(/Material\s*1/);
});

it("draws a pressable chip as a button", () => {
  const onPress = vi.fn();
  render(
    <StatusChip role="green" onPress={onPress}>
      OW
    </StatusChip>,
  );
  fireEvent.click(screen.getByRole("button", { name: /OW/ }));
  expect(onPress).toHaveBeenCalled();
});
