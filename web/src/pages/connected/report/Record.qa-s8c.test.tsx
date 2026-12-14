import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import { AdminCosts } from "../costVisibility.testWrapper";
import { ReportEvidence } from "./Evidence";
import type { ForecastModel } from "./ForecastRecord";

const evidence = {
  sources: [],
  unused: [],
  unrecorded: [],
  noSourcesModules: [],
  handoffs: [],
  zip: null,
  downloads: [],
  record: { hashes: [], instructions: [], calls: [], cap: null },
};
const SENTENCE =
  "Handoffs written by: gpt-6.1-sol · medium (CP-0, CP-1); writer not recorded (replayed) (CP-2).";
const scope = `Literal handoff delivery. ${SENTENCE}`;

const base = { id: "m", sources: [], cashflow: null, href: "m", download: "m" };

function show(deliveredScope: string | undefined, models: Partial<ForecastModel>[]) {
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  const snapshot = {
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  } as unknown as Snapshot;
  render(
    <ReportEvidence
      snapshot={snapshot}
      run={{ folder: "case", evidence, scope: deliveredScope } as unknown as PublishedRun}
      entries={[]}
      target="record"
      mode="synthetic"
      models={models.map((model) => ({ ...base, ...model })) as ForecastModel[]}
    />,
    { wrapper: AdminCosts },
  );
  fireEvent.click(screen.getByText("Show the run record", { selector: "summary" }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it.each([{ models: [] }, { models: [{ scope: "Different file scope" }] }])(
  "draws the delivery scope once with forecast models $models",
  ({ models }) => {
    show(scope, models);
    expect(screen.getAllByText(/Handoffs written by:/)).toHaveLength(1);
    expect(screen.getByText("Scope:")).toBeVisible();
    expect(
      screen.getByText(
        (_, node) => node?.tagName === "P" && node.textContent === `Scope: ${scope}`,
      ),
    ).toBeVisible();
  },
);

it("draws nothing for a run whose delivery recorded no scope", () => {
  show(undefined, [{ scope }]);
  expect(screen.queryByText("Scope:")).toBeNull();
});
