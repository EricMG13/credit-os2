import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun } from "../publishedReport";
import { EvidenceGaps } from "./EvidenceGaps";

afterEach(cleanup);

it("lists a written limitation for a run without a module table, in entry order", () => {
  const entry: OutputEntry = {
    selected: true,
    output: { id: "r/CP-1.md", module: "CP-1", label: "a", href: "", sha256: "a".repeat(64) },
    sections: [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "Limitations",
        level: 3,
        line: 5,
        blocks: [{ type: "text", line: 6, end: 6, text: "Only one period was supplied." }],
      },
    ],
  };
  const run = { folder: "case" } as unknown as PublishedRun;
  render(<EvidenceGaps run={run} entries={[entry]} />);
  expect(screen.getByText("Only one period was supplied.")).toBeVisible();
  expect(screen.queryByText(/No module limitations recorded/)).toBeNull();
});
