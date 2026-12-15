import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MotionConfig, MotionGlobalConfig } from "motion/react";
import { afterEach, expect, it, vi } from "vitest";
import { ScreenerControls } from "./ScreenerControls";

afterEach(() => {
  cleanup();
  MotionGlobalConfig.skipAnimations = true;
});

it("uses singular issuer/instrument when totalCount is 1 and plural for 0 or >= 2", () => {
  const cases = [
    [0, "issuers", "0 issuers"],
    [1, "issuers", "1 issuer"],
    [2, "issuers", "2 issuers"],
    [0, "instruments", "0 instruments"],
    [1, "instruments", "1 instrument"],
    [3, "instruments", "3 instruments"],
  ] as const;

  for (const [totalCount, mode, expected] of cases) {
    render(
      <ScreenerControls
        totalCount={totalCount}
        mode={mode}
        activeIds={["issuer.name"]}
        onMode={vi.fn()}
        onToggleCol={vi.fn()}
      />,
    );
    expect(screen.getByText(expected)).toBeVisible();
    cleanup();
  }
});

it("closes ColumnChooser on outside blur while keeping internal focus open", () => {
  render(
    <div>
      <ScreenerControls
        totalCount={1}
        mode="instruments"
        activeIds={["issuer.name"]}
        onMode={vi.fn()}
        onToggleCol={vi.fn()}
      />
      <button type="button">Outside control</button>
    </div>,
  );
  const trigger = screen.getByRole("button", { name: "Columns (1)" });
  const outside = screen.getByRole("button", { name: "Outside control" });
  const panelId = trigger.getAttribute("aria-controls");
  if (!panelId) throw new Error("Missing aria-controls on Columns button");

  trigger.focus();
  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  const panel = document.getElementById(panelId);
  if (!panel) throw new Error("Missing ColumnChooser panel");
  const figi = within(panel).getByRole("checkbox", { name: "FIGI" });

  fireEvent.blur(trigger, { relatedTarget: figi });
  expect(trigger).toHaveAttribute("aria-expanded", "true");

  fireEvent.blur(figi, { relatedTarget: outside });
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("checkbox", { name: "FIGI" })).not.toBeInTheDocument();
});

it("settles ColumnChooser to closed if reducedMotion flips on while closing", () => {
  MotionGlobalConfig.skipAnimations = false;
  const ui = (reduced: boolean) => (
    <MotionConfig reducedMotion={reduced ? "always" : "user"}>
      <ScreenerControls
        totalCount={1}
        mode="instruments"
        activeIds={["issuer.name"]}
        onMode={vi.fn()}
        onToggleCol={vi.fn()}
      />
    </MotionConfig>
  );

  const { rerender } = render(ui(false));
  const trigger = screen.getByRole("button", { name: "Columns (1)" });
  const panelId = trigger.getAttribute("aria-controls");
  if (!panelId) throw new Error("Missing aria-controls on Columns button");

  fireEvent.click(trigger);
  const panel = document.getElementById(panelId);
  if (!panel) throw new Error("Missing ColumnChooser panel");
  expect(panel).not.toHaveAttribute("hidden");

  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(panel).toHaveAttribute("data-motion", "leaving");
  expect(panel).not.toHaveAttribute("hidden");

  rerender(ui(true));
  expect(panel).toHaveAttribute("hidden");
  expect(panel).toHaveAttribute("data-motion", "");

  rerender(ui(false));
  expect(panel).toHaveAttribute("hidden");
  expect(panel).toHaveAttribute("data-motion", "");
});
