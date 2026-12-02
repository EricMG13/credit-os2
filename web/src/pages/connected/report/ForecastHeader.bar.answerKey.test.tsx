import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun } from "../publishedReport";
import type { ReportView } from "../reportView";
import { ForecastHeader } from "./ForecastHeader";

afterEach(cleanup);

const run = { folder: "current", issuer: "Northbridge" } as PublishedRun;
const entry: OutputEntry = {
  selected: true,
  output: {
    id: "forward",
    sha256: "b".repeat(64),
    module: "CP-2G",
    label: "",
    href: "",
    state: { established: true, declared: null },
  },
  sections: [
    { heading: "Findings", level: 2, line: 17, blocks: [] },
    {
      heading: "Bottom line",
      level: 3,
      line: 19,
      blocks: [{ type: "text", line: 21, end: 21, text: "The view." }],
    },
  ],
};
const view = {
  catalogue: undefined,
  lead: undefined,
  entries: [entry],
  modules: [{ id: "CP-2G", name: "Forward credit model", state: "Delivered", outputs: [entry] }],
  models: [],
} as unknown as ReportView;

function header(onSelect = vi.fn()) {
  return render(
    <ForecastHeader
      run={run}
      view={view}
      preview={false}
      handoff={entry}
      cases={[
        { name: "Base", rawGroup: "Base", hatched: false },
        { name: "Downside", rawGroup: "Downside", hatched: false },
      ]}
      current="Base"
      onSelect={onSelect}
      basis={[{ label: "Units", value: "USD millions" }]}
      hasModel
    />,
  );
}

it("holds the case switch and Open module in one toolbar", () => {
  header();
  const bars = screen.getAllByRole("toolbar");
  expect(bars).toHaveLength(1);
  const bar = within(screen.getByRole("toolbar", { name: "Forecast controls" }));
  const group = within(bar.getByRole("radiogroup", { name: "Case" }));
  expect(group.getByRole("radio", { name: "Base" })).toHaveAttribute("aria-checked", "true");
  expect(group.getByRole("radio", { name: "Downside" })).toBeInTheDocument();
  expect(bar.getByRole("link", { name: "Open module" })).toHaveAttribute("href", "#modules/CP-2G");
});

it("selects a case from the toolbar", () => {
  const onSelect = vi.fn();
  header(onSelect);
  fireEvent.click(screen.getByRole("radio", { name: "Downside" }));
  expect(onSelect).toHaveBeenCalledWith("Downside");
});

it("draws no case buttons outside the toolbar", () => {
  header();
  const bar = screen.getByRole("toolbar", { name: "Forecast controls" });
  const outside = [
    ...screen.queryAllByRole("radiogroup"),
    ...screen.queryAllByRole("group"),
  ].filter((g) => !bar.contains(g));
  expect(outside).toEqual([]);
});
