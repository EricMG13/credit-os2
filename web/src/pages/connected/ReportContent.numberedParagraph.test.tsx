import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ReportFindings } from "./ReportContent";
import { readParagraph } from "./publishedReport";
import type { OutputEntry, PublishedRun, Snapshot } from "./publishedReport";

// WEBAPP-X-REPORTS-Q-024 (D1494): a passage drawn as a plain paragraph keeps its "1." as written.
afterEach(cleanup);

it("readParagraph keeps a leading number", () => {
  expect(readParagraph("1. Numbered point").body).toBe("1. Numbered point");
});

it("draws a numbered contrary-evidence passage as written", () => {
  const entry: OutputEntry = {
    output: { id: "case/output.md", sha256: "a".repeat(64), module: "CP-1B", href: "", label: "" },
    selected: true,
    sections: [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "Contrary evidence and what would change the view",
        level: 3,
        line: 10,
        blocks: [
          {
            type: "text",
            line: 11,
            end: 11,
            text: "1. Something\nBasis: Original filing, page 1.",
          },
        ],
      },
    ],
  };
  const run = { folder: "case", evidence: { handoffs: [] } } as unknown as PublishedRun;
  const snapshot = { chips: {} } as unknown as Snapshot;
  const shown = render(
    <ReportFindings snapshot={snapshot} run={run} entry={entry} entryIndex={0} />,
  );
  expect(shown.container.textContent).toContain("1. Something");
});
