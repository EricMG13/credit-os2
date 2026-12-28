import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { ReportEvidence } from "./Evidence";

const loads = vi.hoisted(() => ({ count: 0 }));

vi.mock("./Changes", () => {
  // The named export is read when the lazy loader resolves: the first read rejects the import.
  const chunk = {};
  Object.defineProperty(chunk, "ComparisonTable", {
    enumerable: true,
    get() {
      loads.count += 1;
      if (loads.count === 1) throw new Error("chunk failed");
      return () => <p>Comparison table loaded</p>;
    },
  });
  return chunk;
});

afterEach(cleanup);

it("contains a failed comparison-table chunk in its panel and recovers on Try again", async () => {
  const errors = vi.spyOn(console, "error").mockImplementation(() => {});
  const run = {
    folder: "case",
    evidence: {
      sources: [],
      unused: [],
      unrecorded: [],
      noSourcesModules: [],
      handoffs: [],
      zip: null,
      downloads: [],
      record: { hashes: [], instructions: [], calls: [], cap: null },
    },
  } as unknown as PublishedRun;
  const change = {
    pack: {
      measures: [
        {
          key: "leverage",
          label: "Leverage",
          prior: { value: 3, unit: "x", period: "FY24" },
          current: { value: 4, unit: "x", period: "FY25" },
        },
      ],
    },
  } as unknown as NonNullable<Parameters<typeof ReportEvidence>[0]["change"]>;
  render(
    <ReportEvidence
      snapshot={
        {
          workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
          chips: {},
        } as unknown as Snapshot
      }
      run={run}
      entries={[]}
      target="trace"
      mode="synthetic"
      change={change}
      view={{ entries: [], modules: [], models: [] } as unknown as ReportView}
    />,
  );

  expect(await screen.findByRole("alert")).toHaveTextContent("could not be loaded");
  expect(screen.getByRole("heading", { name: "Comparison measures" })).toBeTruthy();
  expect(loads.count).toBe(1);

  fireEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByText("Comparison table loaded")).toBeTruthy();
  expect(loads.count).toBe(2);
  expect(screen.queryByRole("alert")).toBeNull();
  errors.mockRestore();
});
