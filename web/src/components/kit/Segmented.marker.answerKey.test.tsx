import { fireEvent, render, screen, within } from "@testing-library/react";
import { type IProjectionNode, visualElementStore } from "motion/react";
import { useState } from "react";
import { SPRING } from "@/motion/tokens";
import { Segmented } from "./Segmented";

const segments = [
  { key: "chart", label: "Chart" },
  { key: "table", label: "Table", accessibleLabel: "Table view" },
];

function ChartControl({ label }: { label: string }) {
  const [current, select] = useState("chart");
  return <Segmented label={label} segments={segments} current={current} onSelect={select} />;
}

// D639/D643. Read the effective Motion id after any LayoutGroup namespacing.
function markerId(control: HTMLElement, selected: HTMLElement) {
  const markers = control.querySelectorAll<HTMLElement | SVGElement>("[data-motion]");
  expect(markers, "one Motion marker in the selected segment").toHaveLength(1);
  const marker = markers.item(0);
  expect(selected).toContainElement(marker);
  expect(marker).toHaveAttribute("aria-hidden", "true");
  expect(marker.tabIndex).toBe(-1);
  const visual = visualElementStore.get(marker);
  const id = (visual?.projection as IProjectionNode | undefined)?.options.layoutId;
  expect(id).toMatch(/./u);
  expect(SPRING).toEqual({ type: "spring", duration: 0.5, bounce: 0.2 });
  const transition = visual?.getProps().transition as Record<string, unknown> | undefined;
  expect(transition?.layout ?? transition?.default ?? transition).toMatchObject(SPRING);
  return id;
}

it("moves a button marker within its own chart control and preserves the button path", () => {
  render(
    <>
      <ChartControl label="Leverage view" />
      <ChartControl label="Liquidity view" />
    </>,
  );
  const first = screen.getByRole("group", { name: "Leverage view" });
  const second = screen.getByRole("group", { name: "Liquidity view" });
  const chart = within(first).getByRole("button", { name: "Chart", pressed: true });
  const table = within(first).getByRole("button", { name: "Table view", pressed: false });
  expect(within(first).getAllByRole("button")).toEqual([chart, table]);
  expect([chart.tabIndex, table.tabIndex]).toEqual([0, 0]);
  const id = markerId(first, chart);
  const otherChart = within(second).getByRole("button", { name: "Chart", pressed: true });
  const otherId = markerId(second, otherChart);
  expect(otherId).not.toBe(id);

  table.focus();
  fireEvent.click(table);
  expect(table).toHaveFocus();
  expect(table).toHaveAttribute("aria-pressed", "true");
  expect(chart).toHaveAttribute("aria-pressed", "false");
  expect(markerId(first, table)).toBe(id);
  expect(otherChart).toHaveAttribute("aria-pressed", "true");
  expect(markerId(second, otherChart)).toBe(otherId);
});

it("moves a link marker while preserving names, destinations and native tab stops", () => {
  const links = [
    { key: "overview", label: "Overview", href: "#overview" },
    { key: "evidence", label: "Evidence", href: "#evidence", accessibleLabel: "Run evidence" },
  ];
  const { rerender } = render(<Segmented label="Run views" segments={links} current="overview" />);
  const nav = screen.getByRole("navigation", { name: "Run views" });
  const overview = within(nav).getByRole("link", { name: "Overview", current: "page" });
  const evidence = within(nav).getByRole("link", { name: "Run evidence" });
  expect(within(nav).getAllByRole("link")).toEqual([overview, evidence]);
  expect(overview).toHaveAttribute("href", "#overview");
  expect(evidence).toHaveAttribute("href", "#evidence");
  expect(evidence).not.toHaveAttribute("aria-current");
  expect([overview.tabIndex, evidence.tabIndex]).toEqual([0, 0]);
  const id = markerId(nav, overview);

  rerender(<Segmented label="Run views" segments={links} current="evidence" />);
  expect(overview).not.toHaveAttribute("aria-current");
  expect(evidence).toHaveAttribute("aria-current", "page");
  expect(markerId(nav, evidence)).toBe(id);
});
