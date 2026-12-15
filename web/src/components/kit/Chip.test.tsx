import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MotionConfig, MotionGlobalConfig } from "motion/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ChipGroup, RemovableChip, RemovableChips } from "./Chip";

afterEach(() => {
  cleanup();
  MotionGlobalConfig.skipAnimations = true;
  vi.restoreAllMocks();
});

it("draws All and each choice as pressed-state buttons in one labelled group", () => {
  const onChange = vi.fn();
  render(
    <ChipGroup label="Sector" choices={["Food", "Mining"]} value="Food" onChange={onChange} />,
  );
  const group = screen.getByRole("group", { name: "Sector" });
  expect(within(group).getByRole("button", { name: "Food" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(within(group).getByRole("button", { name: "All" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  fireEvent.click(within(group).getByRole("button", { name: "Mining" }));
  expect(onChange).toHaveBeenCalledWith("Mining");
  fireEvent.click(within(group).getByRole("button", { name: "All" }));
  expect(onChange).toHaveBeenLastCalledWith("all");
});

it("keeps a chosen value that no longer exists, marked unavailable and pressed", () => {
  render(<ChipGroup label="Sector" choices={["Food"]} value="Mining" onChange={vi.fn()} />);
  expect(screen.getByRole("button", { name: "Mining (unavailable)" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

it("pressing the chosen chip again returns to All", () => {
  const onChange = vi.fn();
  render(<ChipGroup label="Sector" choices={["Food"]} value="Food" onChange={onChange} />);
  fireEvent.click(screen.getByRole("button", { name: "Food" }));
  expect(onChange).toHaveBeenCalledWith("all");
});

it("draws a removable chip named for the filter it removes", () => {
  const onRemove = vi.fn();
  render(<RemovableChip onRemove={onRemove}>Module: Legal</RemovableChip>);
  fireEvent.click(screen.getByRole("button", { name: "Remove filter Module: Legal" }));
  expect(onRemove).toHaveBeenCalledTimes(1);
});

it("wraps a long filter chip inside its column and keeps the remove mark in view", () => {
  const long = "Module: Business & governance, No output; run plan not recorded";
  render(<RemovableChip onRemove={vi.fn()}>{long}</RemovableChip>);
  const chip = screen.getByRole("button", { name: `Remove filter ${long}` });
  expect(chip).not.toHaveClass("whitespace-nowrap");
  expect(chip).toHaveClass("max-w-full", "break-words");
  expect(chip).toHaveAttribute("title", long);
  expect(chip.querySelector("svg")).toHaveClass("flex-none");
});

it("keeps RemovableChips in-flow until the last exiting chip finishes", async () => {
  MotionGlobalConfig.skipAnimations = false;
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(32);

  function Rail({ reduced }: { reduced: boolean }) {
    const [items, setItems] = useState(["Telecoms"]);
    return (
      <MotionConfig reducedMotion={reduced ? "always" : "user"}>
        <RemovableChips
          label="Active filters"
          className={(hasVisibleChips) =>
            hasVisibleChips ? "relative gap-1.5" : "pointer-events-none absolute inset-x-0"
          }
          items={items.map((item) => ({
            key: item,
            label: item,
            onRemove: () => {
              setItems([]);
            },
          }))}
          focusFallback={() => null}
        />
      </MotionConfig>
    );
  }

  const { container, rerender } = render(<Rail reduced={false} />);
  const chip = screen.getByRole("button", { name: "Remove filter Telecoms" });
  const rail = chip.closest("div");
  if (!rail) throw new Error("Expected RemovableChips rail div");
  expect(rail).toHaveClass("relative");

  fireEvent.click(chip);
  expect(rail).toHaveClass("relative");
  expect(rail).not.toHaveClass("absolute");
  expect(rail.style.minHeight).toBe("32px");
  expect(container.querySelector('[data-motion="leaving"]')).not.toBeNull();

  await waitFor(() => {
    expect(container.querySelector('[data-motion="leaving"]')).toBeNull();
  });
  expect(rail).toHaveClass("absolute");
  expect(rail.style.minHeight).toBe("");

  cleanup();
  const { container: secondContainer, rerender: rerenderSecond } = render(<Rail reduced={false} />);
  const secondChip = screen.getByRole("button", { name: "Remove filter Telecoms" });
  const secondRail = secondChip.closest("div");
  if (!secondRail) throw new Error("Expected second RemovableChips rail div");
  fireEvent.click(secondChip);
  expect(secondRail).toHaveClass("relative");
  expect(secondRail.style.minHeight).toBe("32px");

  rerenderSecond(<Rail reduced />);
  expect(secondContainer.querySelector('[data-motion="leaving"]')).toBeNull();
  expect(secondRail).toHaveClass("absolute");
  expect(secondRail.style.minHeight).toBe("");
});
