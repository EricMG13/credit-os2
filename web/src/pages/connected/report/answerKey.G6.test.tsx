// Answer key S3-T4a, ruling G-6 (bento on module pages). Northbridge synthetic run, as of
// 2025-03-31. Visible text and roles only; the implementer does not edit this file.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import { ReportEvidence } from "./Evidence";
import { northbridge, renderModulePage } from "./answerKey.fixture";

afterEach(cleanup);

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

// Same harness as gapReader.answerKey.test.tsx renderEvidence.
function renderEvidence(entries: OutputEntry[], target: string) {
  const run = { folder: "case", evidence: emptyEvidence } as unknown as PublishedRun;
  const snapshot = {
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  } as unknown as Snapshot;
  return render(
    <ReportEvidence
      snapshot={snapshot}
      run={run}
      entries={entries}
      target={target}
      mode="synthetic"
    />,
  );
}

/** The Northbridge CP-2E handoff with every cell of its hedge schedule "Not supplied: x". */
function withoutHedgeSchedule(): OutputEntry {
  const source = northbridge("CP-2E");
  return {
    ...source,
    sections: source.sections.map((section) =>
      section.heading === "T2F.3 - Hedge schedule"
        ? {
            ...section,
            blocks: section.blocks.map((block) =>
              block.type === "table"
                ? {
                    ...block,
                    rows: block.rows.map((row) => ({
                      ...row,
                      cells: row.cells.map(() => "Not supplied: x"),
                    })),
                  }
                : block,
            ),
          }
        : section,
    ),
  };
}

describe("G-6 a slot with nothing supplied", () => {
  it("G-6 no card: a slot whose every value is 'Not supplied' draws no card", () => {
    renderModulePage("CP-2E", "Rates, FX & hedging", withoutHedgeSchedule());
    expect(screen.queryAllByRole("region", { name: "Hedge terms" })).toHaveLength(0);
    expect(screen.queryAllByRole("heading", { name: "Hedge terms" })).toHaveLength(0);
  });

  it("G-6 gap listed: What's missing lists one row naming the Hedge terms slot", () => {
    // S2's unfilled-slot helper supplies the row; with none on this branch the row is absent.
    renderEvidence([withoutHedgeSchedule()], "missing");
    const ledger = screen.getByRole("table", { name: "Recorded gaps" });
    const rows = within(ledger)
      .getAllByRole("row")
      .filter((row) => /Hedge terms/.test(row.textContent));
    expect(rows).toHaveLength(1);
  });
});

describe("G-6 chart card expand", () => {
  it("G-6 expand: a chart card has 'Expand <title>'; pressing it reads 'Collapse <title>'", () => {
    renderModulePage("CP-2E", "Rates, FX & hedging", northbridge("CP-2E"));
    fireEvent.click(screen.getByRole("button", { name: "Expand Rate sensitivity" }));
    expect(screen.getByRole("button", { name: "Collapse Rate sensitivity" })).toBeDefined();
    expect(screen.queryAllByRole("button", { name: "Expand Rate sensitivity" })).toHaveLength(0);
  });

  it("G-6 expand: a fresh render returns 'Expand <title>'", () => {
    renderModulePage("CP-2E", "Rates, FX & hedging", northbridge("CP-2E"));
    expect(screen.getByRole("button", { name: "Expand Rate sensitivity" })).toBeDefined();
  });
});

describe("G-6 layout (browser)", () => {
  it.todo("G-6 column spans at 1440 px (browser)");
  it.todo("G-6 column spans at 1280 px (browser)");
  it.todo("G-6 column spans at 1024 px (browser)");
  it.todo("G-6 no sideways scroll (browser)");
});
