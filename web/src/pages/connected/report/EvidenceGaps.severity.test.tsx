import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun } from "../publishedReport";
import { EvidenceGaps } from "./EvidenceGaps";

afterEach(cleanup);

const entry: OutputEntry = {
  selected: true,
  output: { id: "CP-1/h.md", module: "CP-1", label: "Saved", href: "h.md", sha256: "a".repeat(64) },
  sections: [
    {
      heading: "Gaps",
      level: 2,
      line: 1,
      blocks: [
        {
          type: "table",
          line: 2,
          headers: ["Gap", "Severity", "Effect"],
          rows: [{ line: 3, cells: ["A high gap", "High", "y"] }],
        },
      ],
    },
  ],
};

it("draws a High gap as Material in the severity column", () => {
  render(
    <EvidenceGaps
      run={
        {
          folder: "case",
          modules: {},
        } as unknown as PublishedRun /* G-8: the reader needs the run's module table */
      }
      entries={[entry]}
    />,
  );
  const row = screen.getByRole("row", { name: /A high gap/ });
  expect(row.firstElementChild?.textContent).toBe("Material");
});

it("parses inline severity prefixes when no structured severity was set", () => {
  const inlineEntry: OutputEntry = {
    ...entry,
    sections: [
      {
        heading: "Gaps",
        level: 2,
        line: 10,
        blocks: [
          { type: "text", line: 11, end: 11, text: "- Scope limit: Standalone perimeter only." },
          { type: "text", line: 12, end: 12, text: "- Low: Minor footnote omission." },
          { type: "text", line: 13, end: 13, text: "- Material: Debt schedule incomplete." },
          { type: "text", line: 14, end: 14, text: "- High: Missing maturity schedule." },
          {
            type: "table",
            line: 15,
            headers: ["Gap", "Effect"],
            rows: [{ line: 16, cells: ["Medium: Partial segment margin", "Limits trend"] }],
          },
        ],
      },
    ],
  };
  render(
    <EvidenceGaps
      run={
        {
          folder: "case",
          modules: {},
        } as unknown as PublishedRun /* G-8: the reader needs the run's module table */
      }
      entries={[inlineEntry]}
    />,
  );
  const table = screen.getByRole("table", { name: "Recorded gaps" });
  const labels = Array.from(
    table.querySelectorAll("tbody tr"),
    (row) => row.firstElementChild?.textContent,
  );
  expect(labels).toEqual(["Material", "Material", "Minor", "Minor", "Scope limit"]);
  expect(screen.getByText("Missing maturity schedule.")).toBeVisible();
  expect(screen.getByText("Standalone perimeter only.")).toBeVisible();
});

it("orders structured and inline severities deterministically and matches GapCounts to GapLedger", () => {
  const structuredMaterial = {
    type: "table" as const,
    line: 20,
    headers: ["Gap", "Severity"],
    rows: [
      { line: 21, cells: ["Structured scope item", "Scope limit"] },
      { line: 22, cells: ["Structured material item", "Material"] },
      { line: 23, cells: ["Structured low item", "Low"] },
    ],
  };
  const inlineMaterial = {
    type: "text" as const,
    line: 24,
    end: 24,
    text: "- Material: Inline material item.",
  };
  const highBlock = {
    type: "text" as const,
    line: 25,
    end: 25,
    text: "- High: High item.",
  };

  const makeEntry = (blocks: OutputEntry["sections"][number]["blocks"]): OutputEntry => ({
    ...entry,
    sections: [{ heading: "Gaps", level: 2, line: 1, blocks }],
  });

  for (const blocks of [
    [structuredMaterial, inlineMaterial, highBlock],
    [inlineMaterial, structuredMaterial, highBlock],
  ]) {
    const view = render(
      <EvidenceGaps
        run={
          {
            folder: "case",
            modules: {},
          } as unknown as PublishedRun /* G-8: the reader needs the run's module table */
        }
        entries={[makeEntry(blocks)]}
      />,
    );
    const headers = Array.from(
      screen
        .getByRole("table", { name: "Gap counts by severity and module" })
        .querySelectorAll("th[scope=col]"),
      (node) => node.textContent,
    );
    const rows = Array.from(
      screen.getByRole("table", { name: "Recorded gaps" }).querySelectorAll("tbody tr"),
      (row) => row.firstElementChild?.textContent,
    );
    expect(headers).toEqual(["Module", "Critical", "Material", "Minor", "Scope limit"]);
    expect(rows).toEqual(["Material", "Material", "Material", "Minor", "Scope limit"]);
    view.unmount();
  }
});
