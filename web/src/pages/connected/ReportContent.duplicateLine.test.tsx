import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportFindings } from "./ReportContent";
import type { OutputEntry, PublishedRun, Snapshot } from "./publishedReport";

afterEach(cleanup);

it("draws a text block and an unclosed-comment fault on one line without a duplicate React key", () => {
  const entry: OutputEntry = {
    output: { id: "case/output.md", sha256: "a".repeat(64), module: "CP-1B", href: "", label: "" },
    selected: true,
    sections: [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "Key findings",
        level: 3,
        line: 10,
        blocks: [
          { type: "text", line: 11, end: 11, text: "Some text\nBasis: Original filing, page 1." },
          {
            type: "tableError",
            line: 11,
            message: "Unclosed comment at line 11",
            raw: "<!-- note",
          },
        ],
      },
    ],
  };
  const run = { folder: "case", evidence: { handoffs: [] } } as unknown as PublishedRun;
  const snapshot = { chips: {} } as unknown as Snapshot;
  const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
  render(<ReportFindings snapshot={snapshot} run={run} entry={entry} entryIndex={0} />);
  const keyWarnings = error.mock.calls.filter((call) =>
    call.some((part) => String(part).includes("same key")),
  );
  error.mockRestore();
  expect(keyWarnings).toEqual([]);
});
