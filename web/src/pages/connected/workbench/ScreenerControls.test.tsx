import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MotionConfig, MotionGlobalConfig } from "motion/react";
import type { ReactNode } from "react";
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

function renderChooser(onToggleCol: (id: string) => void = vi.fn(), extra?: ReactNode) {
  const ui = (reduced = false) => (
    <MotionConfig reducedMotion={reduced ? "always" : "user"}>
      <ScreenerControls
        totalCount={1}
        mode="instruments"
        activeIds={["issuer.name"]}
        onMode={vi.fn()}
        onToggleCol={onToggleCol}
        displayOptions={[{ id: "spark", label: "Sparklines", checked: false, onToggle: vi.fn() }]}
      />
      {extra}
    </MotionConfig>
  );
  const view = render(ui());
  const trigger = screen.getByRole("button", { name: "Columns 1" });
  const display = screen.getByRole("button", { name: "Display" });
  const getPanel = (btn: HTMLElement = trigger) => {
    const id = btn.getAttribute("aria-controls");
    const panel = id ? document.getElementById(id) : null;
    if (!panel) throw new Error("Missing popover panel");
    return panel;
  };
  return { ...view, trigger, display, getPanel, ui };
}

it("closes ColumnChooser on outside blur while keeping internal focus open", () => {
  const { trigger, getPanel } = renderChooser(
    vi.fn(),
    <button type="button">Outside control</button>,
  );
  const outside = screen.getByRole("button", { name: "Outside control" });
  trigger.focus();
  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  const figi = within(getPanel()).getByRole("checkbox", { name: "FIGI" });
  fireEvent.blur(trigger, { relatedTarget: figi });
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  fireEvent.blur(figi, { relatedTarget: outside });
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("checkbox", { name: "FIGI" })).not.toBeInTheDocument();
});

it("keeps ColumnChooser open on null relatedTarget blur and toggles on label click", () => {
  const onToggleCol = vi.fn();
  const { trigger, getPanel } = renderChooser(onToggleCol);
  trigger.focus();
  fireEvent.click(trigger);
  const panel = getPanel();
  const figi = within(panel).getByRole("checkbox", { name: "FIGI" });
  fireEvent.blur(trigger, { relatedTarget: null });
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(panel).not.toHaveAttribute("inert");
  fireEvent.click(within(panel).getByText("FIGI"));
  expect(onToggleCol).toHaveBeenCalledWith("rv.FIGI");
  fireEvent.blur(figi, { relatedTarget: null });
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(panel).not.toHaveAttribute("inert");
});

it("settles ColumnChooser to closed if reducedMotion flips on while closing", () => {
  MotionGlobalConfig.skipAnimations = false;
  const { rerender, trigger, getPanel, ui } = renderChooser();
  fireEvent.click(trigger);
  const panel = getPanel();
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

it("closes Display on outside blur and settles if reducedMotion flips while closing", () => {
  MotionGlobalConfig.skipAnimations = false;
  const { rerender, display, getPanel, ui } = renderChooser(
    vi.fn(),
    <button type="button">Outside control</button>,
  );
  const outside = screen.getByRole("button", { name: "Outside control" });
  display.focus();
  fireEvent.click(display);
  expect(display).toHaveAttribute("aria-expanded", "true");
  const panel = getPanel(display);
  const spark = within(panel).getByRole("switch", { name: "Sparklines" });
  fireEvent.blur(display, { relatedTarget: spark });
  expect(display).toHaveAttribute("aria-expanded", "true");
  fireEvent.blur(spark, { relatedTarget: null });
  expect(display).toHaveAttribute("aria-expanded", "true");
  fireEvent.blur(spark, { relatedTarget: outside });
  expect(display).toHaveAttribute("aria-expanded", "false");
  expect(panel).toHaveAttribute("data-motion", "leaving");
  rerender(ui(true));
  expect(panel).toHaveAttribute("hidden");
  expect(panel).toHaveAttribute("data-motion", "");
});
