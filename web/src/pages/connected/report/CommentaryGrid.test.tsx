import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunContext } from "@/pages/library/parts/RunContext";
import type { OutputEntry, Section } from "../publishedReport";
import { traceKey } from "../reportView";
import { CommentaryGrid } from "./CommentaryGrid";
import type { CommentarySection } from "./narrativeModel";

afterEach(cleanup);

let line = 10;
function makeCommentary(heading: string, paragraphs: string[]): CommentarySection {
  const blocks = paragraphs.map((text) => ({
    type: "text" as const,
    line: (line += 1),
    end: line,
    text,
  }));
  const section: Section = { heading, level: 3, line: (line += 1), blocks };
  return {
    section,
    title: heading,
    paragraphs: blocks,
    words: paragraphs.join(" ").trim().split(/\s+/).length,
  };
}

const entry: OutputEntry = {
  output: {
    id: "CP-1B-1",
    module: "CP-1B",
    label: "CP-1B",
    href: "CP-1B.md",
    sha256: "a".repeat(64),
  },
  sections: [],
  selected: true,
};

describe("CommentaryGrid", () => {
  it("returns null when empty (G-5 empty rule)", () => {
    const { container } = render(<CommentaryGrid sections={[]} entry={entry} folder="run-1" />);
    expect(container.firstChild).toBeNull();

    const emptySection: CommentarySection = {
      section: { heading: "Empty commentary", level: 3, line: 999, blocks: [] },
      title: "Empty commentary",
      paragraphs: [],
      words: 0,
    };
    const { container: c2 } = render(
      <CommentaryGrid sections={[emptySection]} entry={entry} folder="run-1" />,
    );
    expect(c2.firstChild).toBeNull();
  });

  it("renders a 2-column preview with one control to open the full commentary", () => {
    const single = makeCommentary("Working capital", [
      "**Inventory build:** Receivables and inventory rose modestly ahead of Q4 deliveries.",
    ]);
    const multi = makeCommentary("Segment commentary", [
      "Lead: Defense end-markets drove margin expansion\nNorth America defense revenue grew 14% year over year while commercial fleet deliveries softened modestly. Demand for fleet upgrades remained subdued over the period.",
      "Off-highway aftermarket service contracts lifted recurring gross profit across EMEA facilities.",
      "Capital expenditure remained concentrated in automated transmission assembly lines.",
    ]);

    const { container } = render(
      <CommentaryGrid sections={[single, multi]} entry={entry} folder="run-1" />,
    );

    const gridRegion = screen.getByRole("region", { name: "Analytical commentary" });
    const grid = gridRegion.querySelector(".grid.grid-cols-1.lg\\:grid-cols-2");
    expect(grid).not.toBeNull();

    const singleCard = within(screen.getByRole("region", { name: "Working capital" }));
    expect(singleCard.queryByText("1 paragraph")).toBeNull();
    expect(singleCard.getByText("Inventory build:")).toBeVisible();
    expect(singleCard.queryByRole("button", { name: /Read all/i })).toBeNull();

    const multiCardEl = screen.getByRole("region", { name: "Segment commentary" });
    const multiCard = within(multiCardEl);
    expect(multiCard.queryByText("3 paragraphs", { exact: true })).toBeNull();
    expect(multiCard.getByText("Defense end-markets drove margin expansion")).toBeVisible();
    expect(multiCard.queryByText(/Off-highway aftermarket/)).toBeNull();
    expect(container.querySelector("ol[data-timeline]")).toBeNull();

    const expandBtn = multiCard.getByRole("button", { name: "Read all 3 paragraphs" });
    expect(multiCard.queryByRole("button", { name: "More" })).toBeNull();
    expect(expandBtn).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(expandBtn);

    expect(expandBtn).toHaveAttribute("aria-expanded", "true");
    expect(expandBtn).toHaveTextContent("Show summary");
    const timeline = multiCardEl.querySelector("ol[data-timeline]");
    expect(timeline).not.toBeNull();
    expect(timeline?.querySelectorAll("li")).toHaveLength(3);
    expect(multiCard.getByText(/Off-highway aftermarket/)).toBeVisible();
    expect(multiCard.getByText(/Capital expenditure remained concentrated/)).toBeVisible();
    expect(multiCardEl.querySelector("p.line-clamp-2")).toBeNull();
  });

  it("renders per-paragraph RunContext TraceControls when provided and PublishedSource fallback outside RunContext", () => {
    const multi = makeCommentary("Regional breakdown", [
      "Americas revenue rose 5.2% on aftermarket volume.",
      "Europe declined 2.1% on OEM truck build moderation.",
    ]);
    const open = vi.fn();
    const firstBlock = multi.paragraphs[0];
    if (!firstBlock) throw new Error("expected first paragraph");
    const line1 = firstBlock.line;
    const key1 = traceKey(entry, line1);
    const traces = {
      [key1]: {
        title: "Sources for Regional breakdown",
        heading: "Regional breakdown",
        subtitle: "Earnings commentary",
        statement: "Americas revenue rose 5.2%.",
        derivation: { label: "Evidence", value: "", note: null, children: [] },
        excerpt: null,
        qualification: null,
        evidenceItem: `CP-1B-1~${entry.output.sha256}-${String(line1)}`,
      },
    };

    const { rerender } = render(
      <RunContext.Provider value={{ traces, open }}>
        <CommentaryGrid sections={[multi]} entry={entry} folder="run-1" />
      </RunContext.Provider>,
    );

    const traceBtn = screen.getByRole("button", { name: "Show sources for Regional breakdown" });
    fireEvent.click(traceBtn);
    expect(open).toHaveBeenCalledWith(key1);

    fireEvent.click(screen.getByRole("button", { name: "Read all 2 paragraphs" }));
    expect(
      screen.getByRole("button", { name: "Show sources for Regional breakdown" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", {
        name: "Show sources for Regional breakdown: no source recorded",
      }),
    ).toBeVisible();

    rerender(
      <CommentaryGrid
        sections={[multi]}
        entry={entry}
        folder="run-1"
        renderTrace={(block, title) => (
          <span data-testid={`custom-trace-${String(block.line)}`}>{title}</span>
        )}
      />,
    );
    expect(screen.getAllByText("Regional breakdown").length).toBeGreaterThanOrEqual(2);
  });

  it("never leaks cited filenames in commentary paragraphs", () => {
    const cited = makeCommentary("Audit note", [
      "See annual_report.pdf p. 88 for lease obligation detail.",
    ]);
    const { container } = render(
      <CommentaryGrid sections={[cited]} entry={entry} folder="run-1" />,
    );
    expect(container.textContent).not.toContain("annual_report.pdf");
    expect(screen.getByRole("link", { name: /Read this passage in Evidence/i })).toBeVisible();
  });
});
