import { describe, expect, it } from "vitest";
import { traceDetails } from "./ReportContent";
import type { OutputEntry, Section, Snapshot } from "./publishedReport";

// WEBAPP-X-REPORTS-Q-024: a numbered list shares one Basis line like a dash list does.
const snapshot = { chips: {} } as unknown as Snapshot;
const entry = {
  output: { id: "run/CP-2D.md" },
  sections: [],
  selected: true,
} as unknown as OutputEntry;

describe("numbered list items", () => {
  it("take the Basis written once at the end of the list", () => {
    const section: Section = {
      heading: "Key findings",
      level: 3,
      line: 1,
      blocks: [
        { type: "text", line: 3, end: 3, text: "1. First point" },
        { type: "text", line: 4, end: 5, text: "2. Second point\nBasis: report, page 4" },
      ],
    };
    const first = section.blocks[0];
    if (first?.type !== "text") throw new Error("fixture");
    expect(traceDetails(snapshot, entry, section, first, first.line).basis).toBe("report, page 4");
  });
});
