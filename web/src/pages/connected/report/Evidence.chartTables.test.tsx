import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ReportEvidence } from "./Evidence";
import { Forecast } from "./Forecast";
import type { PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";

const emptyEvidence = {
  sources: [],
  unused: [],
  unrecorded: [],
  noSourcesModules: [],
  handoffs: [],
  zip: null,
  downloads: [],
  record: { hashes: [], instructions: [], calls: [], cap: null },
};

const view = {
  catalogue: undefined,
  lead: undefined,
  entries: [],
  modules: [],
  models: [],
} as unknown as ReportView;

function renderEvidence(target: string, withView = true) {
  const run = { folder: "case", evidence: emptyEvidence } as unknown as PublishedRun;
  const snapshot = {
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  } as unknown as Snapshot;
  return render(
    <ReportEvidence
      snapshot={snapshot}
      run={run}
      entries={[]}
      target={target}
      mode="synthetic"
      view={withView ? view : undefined}
    />,
  );
}

afterEach(cleanup);

it("G-31-a: Forecast draws no chart tables region", () => {
  const run = { folder: "case", asOf: "2026-01-01" } as unknown as PublishedRun;
  const { rerender } = render(<Forecast view={view} run={run} />);
  expect(screen.queryByRole("region", { name: "Chart tables from this run" })).toBeNull();
  expect(document.getElementById("forecast-run-charts")).toBeNull();
  rerender(<Forecast view={view} run={run} section="run-charts" />);
  expect(screen.queryByRole("region", { name: "Chart tables from this run" })).toBeNull();
  expect(document.getElementById("forecast-run-charts")).toBeNull();
});

it("G-31-b: the Audit tab draws the chart tables open, outside the Audit records details", () => {
  renderEvidence("audit");
  const region = screen.getByRole("region", { name: "Chart tables from this run" });
  expect(region).toHaveTextContent("No charts were published for this run.");
  const wrapper = document.getElementById("evidence-run-charts");
  expect(wrapper).not.toBeNull();
  expect(wrapper?.contains(region)).toBe(true);
  expect(wrapper?.closest("details")).toBeNull();
});

it("G-31-b: no view, no region", () => {
  renderEvidence("audit", false);
  expect(screen.queryByRole("region", { name: "Chart tables from this run" })).toBeNull();
});

it.each(["trust", "sources", "gaps"])("G-31-c: the %s tab has no chart tables", (target) => {
  renderEvidence(target);
  expect(screen.queryByRole("region", { name: "Chart tables from this run" })).toBeNull();
  expect(document.getElementById("evidence-run-charts")).toBeNull();
});
