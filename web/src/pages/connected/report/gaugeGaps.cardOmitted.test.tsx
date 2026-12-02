// G-5 item U, C-S3-13 item 1: an empty CP-1 lists each gauge figure's gap once in Evidence > What's
// missing and no "Credit gauges" row; a CP-1 with a gauge figure collected still draws the card.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun } from "../publishedReport";
import { EvidenceGaps } from "./EvidenceGaps";
import { Modules } from "./Modules";
import { cp1Entry, leadProps } from "./leads/fixtures/load";

afterEach(cleanup);

const empty: OutputEntry = {
  selected: true,
  output: { id: "a", module: "CP-1", label: "a", href: "", sha256: "a".repeat(64) },
  sections: [],
};
const FIGURES = ["Total leverage", "Net leverage", "Interest cover", "Cash", "Undrawn facilities"];

it("Evidence lists each gauge figure's gap once for an empty CP-1 (the Evidence de-duplication only)", () => {
  render(<EvidenceGaps run={{ folder: "case" } as unknown as PublishedRun} entries={[empty]} />);
  const missing = screen.getByRole("region", { name: "Figures not drawn" });
  for (const label of FIGURES)
    expect(screen.getAllByText(new RegExp(`^${label}: `))).toHaveLength(1);
  expect(within(missing).getAllByText(/^[A-Za-z ]+: not in this run$/)).toHaveLength(5);
  expect(screen.queryByText(/^Credit gauges: /)).toBeNull();
  // The other five slots stay listed.
  expect(screen.getByText(/^Margins and KPIs: not in this run$/)).toBeVisible();
});

it("draws no Credit gauges region for an empty CP-1 module page", () => {
  const entry = empty;
  const { run, snapshot } = leadProps(entry);
  render(
    <Modules
      run={run}
      snapshot={{ ...snapshot, chips: {} }}
      module="CP-1"
      view={{
        ...({} as never),
        entries: [entry],
        modules: [
          { id: "CP-1", name: "Financial foundation", state: "Delivered", outputs: [entry] },
        ],
      }}
    />,
  );
  expect(screen.getByRole("region", { name: "Financial foundation" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Credit gauges" })).toBeNull();
});

it("still draws the Credit gauges card when a gauge figure is collected", () => {
  const { run, view, snapshot } = leadProps(cp1Entry());
  render(
    <Modules
      run={run}
      snapshot={{ ...snapshot, chips: {} }}
      module="CP-1"
      view={{
        ...view,
        modules: [
          { id: "CP-1", name: "Financial foundation", state: "Delivered", outputs: [cp1Entry()] },
        ],
      }}
    />,
  );
  expect(screen.getByRole("region", { name: "Credit gauges" })).toBeVisible();
});
