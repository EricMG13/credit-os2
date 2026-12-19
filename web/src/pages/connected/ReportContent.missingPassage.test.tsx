import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ReportFindings } from "./ReportContent";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "./publishedReport";

const GAP = "Not established for this run. The module wrote no such passage.";
const CONTRARY = "Contrary evidence and what would change the view";
const PROSE = ["Bottom line", "Key findings", CONTRARY, "Limitations"];
const digest = "a".repeat(64);

afterEach(cleanup);

function passage(heading: string, index: number): Section {
  const line = 10 + index * 10;
  return {
    heading,
    level: 3,
    line,
    blocks: [
      {
        type: "text",
        line: line + 1,
        end: line + 1,
        text: `Written ${heading} judgement.\nBasis: Original filing, page ${String(index + 1)}.`,
      },
    ],
  };
}

function renderModule(module: string, headings: string[]) {
  const entry: OutputEntry = {
    output: { id: "case/output.md", sha256: digest, module, href: "", label: "" },
    selected: true,
    sections: [{ heading: "Findings", level: 2, line: 1, blocks: [] }, ...headings.map(passage)],
  };
  const run = { folder: "case", evidence: { handoffs: [] } } as unknown as PublishedRun;
  const snapshot = { chips: {} } as unknown as Snapshot;
  return render(<ReportFindings snapshot={snapshot} run={run} entry={entry} entryIndex={0} />);
}

function sectionOf(heading: string) {
  const title = screen.getByRole("heading", { name: heading });
  const section = title.closest("section");
  if (!section) throw new Error(`No section around ${heading}`);
  return section;
}

it("draws no gap text when the module wrote every passage (control)", () => {
  renderModule("CP-5", PROSE);
  expect(screen.getByText("Written Key findings judgement.")).toBeVisible();
  expect(screen.queryByText(GAP)).toBeNull();
});

it.each(["Key findings", "Bottom line", CONTRARY])(
  "draws the explicit gap, not an empty heading, when a prose module wrote no %s",
  (missing) => {
    renderModule(
      "CP-5",
      PROSE.filter((name) => name !== missing),
    );
    const section = sectionOf(missing);
    expect(within(section).getByText(GAP)).toBeVisible();
    expect(screen.getAllByText(GAP)).toHaveLength(1);
  },
);

it("draws the explicit gap when a data module wrote no Bottom line", () => {
  renderModule("CP-1", ["Key findings"]);
  expect(within(sectionOf("Bottom line")).getByText(GAP)).toBeVisible();
  expect(screen.getAllByText(GAP)).toHaveLength(1);
});

it("draws no gap for a data module that wrote its Bottom line (control)", () => {
  renderModule("CP-1", ["Bottom line"]);
  expect(screen.getByText("Written Bottom line judgement.")).toBeVisible();
  expect(screen.queryByText(GAP)).toBeNull();
});
