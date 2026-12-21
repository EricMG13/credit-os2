import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MotionConfig, MotionGlobalConfig } from "motion/react";
import { useState, type ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ScreenerControls } from "./ScreenerControls";
import type { HeatmapMode } from "./screenerHeatmap";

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
        heatmapMode="off"
        onHeatmapMode={vi.fn()}
      />
      {extra}
    </MotionConfig>
  );
  const view = render(ui());
  const trigger = screen.getByRole("button", { name: "Columns 1" });
  const heatmap = screen.getByRole("button", { name: /^Heatmap/ });
  const getPanel = (btn: HTMLElement = trigger) => {
    const id = btn.getAttribute("aria-controls");
    const panel = id ? document.getElementById(id) : null;
    if (!panel) throw new Error("Missing popover panel");
    return panel;
  };
  return { ...view, trigger, heatmap, getPanel, ui };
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

it("closes Heatmap on outside blur and settles if reducedMotion flips while closing", () => {
  MotionGlobalConfig.skipAnimations = false;
  const { rerender, heatmap, getPanel, ui } = renderChooser(
    vi.fn(),
    <button type="button">Outside control</button>,
  );
  expect(screen.queryByRole("button", { name: "Display" })).toBeNull();
  expect(heatmap.querySelectorAll("svg")).toHaveLength(2);
  const outside = screen.getByRole("button", { name: "Outside control" });
  heatmap.focus();
  fireEvent.click(heatmap);
  expect(heatmap).toHaveAttribute("aria-expanded", "true");
  const panel = getPanel(heatmap);
  const off = within(within(panel).getByRole("radiogroup")).getByRole("radio", { name: /^Off/ });
  fireEvent.blur(heatmap, { relatedTarget: off });
  expect(heatmap).toHaveAttribute("aria-expanded", "true");
  fireEvent.blur(off, { relatedTarget: null });
  expect(heatmap).toHaveAttribute("aria-expanded", "true");
  fireEvent.blur(off, { relatedTarget: outside });
  expect(heatmap).toHaveAttribute("aria-expanded", "false");
  expect(panel).toHaveAttribute("data-motion", "leaving");
  rerender(ui(true));
  expect(panel).toHaveAttribute("hidden");
  expect(panel).toHaveAttribute("data-motion", "");
});

it("supports Heatmap radiogroup arrow nav, focus return, and active trigger chrome", () => {
  const cls = ["border-success-edge", "bg-surface-selected", "text-pastel-blue-ink"];
  function Controlled() {
    const [mode, setMode] = useState<HeatmapMode>("off");
    const p = { totalCount: 5, mode: "issuers" as const, activeIds: ["issuer.name"] };
    const fns = { onMode: vi.fn(), onToggleCol: vi.fn(), onHeatmapMode: setMode };
    return <ScreenerControls {...p} {...fns} heatmapMode={mode} />;
  }
  render(<Controlled />);
  const d = document;
  const btn = (n: string) => screen.getByRole("button", { name: n });
  const ck = (n: string) => [btn(n).getAttribute("aria-expanded"), btn(n) === d.activeElement];
  fireEvent.click(btn("Heatmap"));
  const grp = within(screen.getByRole("radiogroup", { name: "Heatmap shading" }));
  const [off, rel, col] = [/^Off/, /^Relative/, /^Collective/].map((n) =>
    grp.getByRole("radio", { name: n }),
  );
  if (!off || !rel || !col) throw new Error("Missing heatmap radios");
  expect([off.tabIndex, rel.tabIndex, col.tabIndex]).toEqual([0, -1, -1]);
  off.focus();
  const hit = (el: HTMLElement, key: string) => {
    fireEvent.keyDown(el, { key });
    return d.activeElement;
  };
  expect([hit(off, "ArrowDown"), rel.getAttribute("aria-checked")]).toEqual([rel, "true"]);
  expect(hit(rel, "End")).toBe(col);
  expect(col).toHaveAttribute("aria-checked", "true");
  expect(btn("Heatmap · Collective")).toHaveClass(...cls);
  expect(hit(col, "Home")).toBe(off);
  expect(hit(off, "ArrowUp")).toBe(col);
  fireEvent.keyDown(col, { key: "Enter" });
  expect(ck("Heatmap · Collective")).toEqual(["false", true]);
  fireEvent.click(btn("Heatmap · Collective"));
  const menu = within(screen.getByRole("radiogroup"));
  fireEvent.click(menu.getByRole("radio", { name: /^Relative/ }));
  expect(ck("Heatmap · Relative")).toEqual(["false", true]);
  expect(btn("Heatmap · Relative")).toHaveClass(...cls);
});
