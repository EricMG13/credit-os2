import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Metric } from "../slice";
import { LibraryMetricTile as MetricTile } from "./MetricTile";
import { RunContext } from "./RunContext";
import { TraceMetadata } from "./TraceCitations";

const metric: Metric = {
  label: "Source files",
  value: { kind: "value", at: null, text: "97" },
  note: "read in full",
  trace: null,
};

function tile(traced?: boolean) {
  render(
    <RunContext.Provider value={{ traces: {}, open: () => undefined }}>
      <TraceMetadata.Provider value={(trace) => trace}>
        <ul>
          <MetricTile metric={metric} traced={traced} />
        </ul>
      </TraceMetadata.Provider>
    </RunContext.Provider>,
  );
}

it("opens a source pane for the written note even without a source address (§1.3)", () => {
  tile();
  expect(screen.queryByText("read in full")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Sources · 1 note" }));
  const pane = within(screen.getByRole("dialog", { name: "Sources for Source files" }));
  expect(pane.getByText("read in full")).toBeVisible();
  expect(pane.getByText("97")).toBeVisible();
});

it("draws no trace control and no marker when traced is false, as on the Evidence page", () => {
  tile(false);
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.getByText("97")).toBeInTheDocument();
  expect(screen.getByText("read in full")).toBeVisible();
});
