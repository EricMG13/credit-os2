import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun } from "../publishedReport";
import type { ReportView } from "../reportView";
import { ForecastHeader } from "./ForecastHeader";

afterEach(cleanup);

const view = {
  entries: [],
  modules: [{ id: "CP-2G", name: "Forward credit model", state: "Delivered", outputs: [] }],
  models: [],
} as unknown as ReportView;

function header(cases: { name: string; rawGroup: string; hatched: boolean; absent?: string }[]) {
  return render(
    <ForecastHeader
      run={{ folder: "c", issuer: "Northbridge" } as PublishedRun}
      view={view}
      preview={false}
      handoff={undefined}
      cases={cases}
      current={cases[0]?.name}
      onSelect={vi.fn()}
      basis={[]}
      hasModel
    />,
  );
}

it("keeps Open module in the toolbar when there is one case and no chips", () => {
  header([{ name: "Base", rawGroup: "Base", hatched: false }]);
  const bar = within(screen.getByRole("toolbar", { name: "Forecast controls" }));
  expect(bar.getByRole("link", { name: "Open module" })).toBeInTheDocument();
  expect(bar.queryByRole("radiogroup")).toBeNull();
});

it("keeps every control in the normal tab order: one tab stop for the selected chip", () => {
  header([
    { name: "Base", rawGroup: "Base", hatched: false },
    { name: "Downside", rawGroup: "Downside", hatched: false },
  ]);
  expect(screen.getByRole("radio", { name: "Base" })).toHaveAttribute("tabindex", "0");
  expect(screen.getByRole("radio", { name: "Downside" })).toHaveAttribute("tabindex", "-1");
});

// Replaces the two deleted stacking tests ("stacks the case switch one case per row..." and "keeps
// the case switch on one row..."): the chips wrap, so every case stays one press away, name whole.
it("draws every case as one chip with its full name, a hatched one with its reason, and wraps", () => {
  const long = "Downside shock with refinancing at a 300 bp wider spread";
  header([
    { name: "Base", rawGroup: "Base", hatched: false },
    { name: long, rawGroup: long, hatched: false },
    { name: "Upside", rawGroup: "Upside", hatched: true, absent: "not in this run" },
  ]);
  const group = screen.getByRole("radiogroup", { name: "Case" });
  const radios = within(group).getAllByRole("radio");
  expect(radios).toHaveLength(3);
  expect(radios[0]).toHaveTextContent("Base");
  expect(radios[1]?.textContent).toContain(long);
  expect(radios[2]?.textContent).toContain("Upside: not in this run");
  expect(group.classList.contains("flex-wrap")).toBe(true);
});
