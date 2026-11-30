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

it("draws a High gap as the diamond shape and the word in ink, with no badge colour", () => {
  const { container } = render(
    <EvidenceGaps run={{ folder: "case" } as unknown as PublishedRun} entries={[entry]} />,
  );
  const shape = container.querySelector("th [data-shape='diamond']");
  expect(shape).not.toBeNull();
  const label = shape?.parentElement;
  expect(label).toHaveTextContent(/^High$/);
  expect(label).toHaveClass("text-text-primary");
  expect(label?.outerHTML).not.toMatch(/bg-(error|warning|success|brand)|text-(error|warning)/);
  expect(screen.getByText("A high gap")).toBeVisible();
});

it("parses inline severity prefixes when no structured severity was set, sorts most-severe first, and renders ink-only badges", () => {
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
  const { container } = render(
    <EvidenceGaps run={{ folder: "case" } as unknown as PublishedRun} entries={[inlineEntry]} />,
  );
  const heads = [...container.querySelectorAll('th[scope="rowgroup"]')].map(
    (cell) => cell.textContent,
  );
  expect(heads).toEqual(["High1", "Material1", "Medium1", "Low1", "Scope limit1"]);
  const badges = [...container.querySelectorAll(".cs-severity-ink")];
  expect(badges.map((node) => node.textContent)).toEqual([
    "High",
    "Material",
    "Medium",
    "Low",
    "Scope limit",
  ]);
  for (const badge of badges) {
    expect(badge.outerHTML).not.toMatch(/bg-(error|warning|success|brand)|text-(error|warning)/);
  }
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
        run={{ folder: "case" } as unknown as PublishedRun}
        entries={[makeEntry(blocks)]}
      />,
    );
    const stripLabels = [
      ...view.container.querySelectorAll('[aria-label="Gaps by severity"] dt'),
    ].map((node) => node.textContent);
    const ledgerGroups = [...view.container.querySelectorAll('th[scope="rowgroup"]')].map(
      (cell) => cell.querySelector(".cs-severity-ink")?.textContent,
    );
    expect(stripLabels).toEqual(["High", "Material", "Medium", "Low", "Scope limit"]);
    expect(ledgerGroups).toEqual(["High", "Material", "Low", "Scope limit"]);
    view.unmount();
  }
});
