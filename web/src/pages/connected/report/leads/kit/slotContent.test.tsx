import { cleanup, render, screen } from "@testing-library/react";
import { RunContext } from "@/pages/library/parts/RunContext";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../../../publishedReport";
import { traceKey, type ReportView } from "../../../reportView";
import { NamedCard } from "../parts";
import { slotPassages } from "./slotContent";

afterEach(cleanup);

const section = (heading: string, line: number, text: string): Section => ({
  heading,
  level: 3,
  line,
  blocks: [{ type: "text", line: line + 1, end: line + 1, text }],
});

function draw(sections: Section[], headings: string[], cardTitle: string | null = null) {
  const entry = {
    selected: true,
    output: { id: "r/CP-X.md", module: "CP-X", label: "a", href: "", sha256: "a".repeat(64) },
    sections: [{ heading: "Findings", level: 2, line: 1, blocks: [] }, ...sections],
  } as OutputEntry;
  const lead = {
    snapshot: { chips: {} } as Snapshot,
    run: { folder: "r", issuer: "I", asOf: "2026-10-31", pathway: null } as PublishedRun,
    view: {} as ReportView,
    entry,
    entryIndex: 0,
  };
  const found = slotPassages(lead, headings);
  if (!found) throw new Error("no section");
  // One held trace for each paragraph this test writes (its line is the section's line + 1).
  const held = { title: "Sources", heading: "Sources", subtitle: "", statement: "", excerpt: null };
  const traces: Record<string, unknown> = {};
  for (const { line } of sections) traces[traceKey(entry, line + 1)] = held;
  render(
    <RunContext.Provider value={{ traces: traces as never, open: () => undefined }}>
      <NamedCard.Provider value={cardTitle}>{found.content}</NamedCard.Provider>
    </RunContext.Provider>,
  );
}

it("names each section of a two-section slot with a subheading above its paragraph", () => {
  draw(
    [
      section("Key findings", 10, "Cover is thin."),
      section("Contrary evidence", 20, "Refinancing helps."),
    ],
    ["key findings", "contrary evidence"],
  );
  const heading = screen.getByRole("heading", { level: 4, name: "Contrary evidence" });
  const body = screen.getByText("Refinancing helps.");
  expect(heading.compareDocumentPosition(body) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

it("omits a repeated card title and keeps distinct subheadings in a multi-section slot", () => {
  const s = [
    section("Liquidity View", 10, "Cash was available."),
    section("Near-term obligations", 20, "A payment comes due."),
  ];
  draw(s, ["liquidity view", "near-term obligations"], "Liquidity view");
  expect(screen.queryByRole("heading", { name: /liquidity view/i })).toBeNull();
  expect(screen.getByRole("heading", { name: "Near-term obligations" })).toBeVisible();
  expect(screen.getByText("Cash was available.")).toBeVisible();
});

it("keeps a card-title subheading when that section is not the first drawn", () => {
  const s = [
    section("Macro-exposure summary", 10, "Rates."),
    section("Macro and hedging view", 20, "Hedges."),
  ];
  draw(s, ["macro and hedging view", "macro-exposure summary"], "Macro and hedging view");
  expect(screen.getByRole("heading", { level: 4, name: "Macro and hedging view" })).toBeVisible();
});

it("does not repeat the card title for a one-section slot", () => {
  draw([section("Contrary evidence", 20, "Refinancing helps.")], ["contrary evidence"]);
  expect(screen.queryByRole("heading", { name: "Contrary evidence" })).toBeNull();
  expect(screen.getByText("Refinancing helps.")).toBeVisible();
});
