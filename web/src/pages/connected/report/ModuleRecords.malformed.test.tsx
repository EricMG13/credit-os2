/**
 * A malformed table beside a paragraph on the module page. Scope: synthetic sections in the
 * shape the issuer library's parser gives a handoff; no model wrote them. The expected words
 * are written here, not read from production code.
 */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RunContext } from "@/pages/library/parts/RunContext";
import type { OutputEntry, Section } from "../publishedReport";
import { ModuleRecords } from "./ModuleRecords";
import { moduleRecords } from "./moduleRecordsModel";

afterEach(cleanup);

const DIAGNOSTIC = "Malformed table at line 44";
const sections: Section[] = [
  { heading: "Findings", level: 2, line: 5, blocks: [] },
  {
    heading: "Debt schedule",
    level: 3,
    line: 40,
    blocks: [
      { type: "text", line: 41, end: 41, text: "The debt schedule follows." },
      {
        type: "tableError",
        line: 42,
        message: DIAGNOSTIC,
        raw: "| Facility |\n| --- |\n| a | b |",
      },
    ],
  },
] as unknown as Section[];
const entry = {
  selected: true,
  output: { id: "a", module: "CP-1", label: "a", href: "", sha256: "a".repeat(64) },
  sections,
} as unknown as OutputEntry;
// The paragraph drew the section, so it is a used section.
const used = new Set([40]);

it("holds a section with a malformed table in Evidence even when a paragraph drew it", () => {
  expect(moduleRecords(entry, null, used).evidence).toEqual([{ title: "Debt schedule", line: 40 }]);
});

it("says the record is held in Evidence, never that the run has no records, and hides the diagnostic", () => {
  render(
    <RunContext.Provider value={{ traces: {}, open: vi.fn() }}>
      <ModuleRecords run={{ folder: "synthetic-2025" }} entry={entry} usedSections={used} />
    </RunContext.Provider>,
  );
  expect(screen.queryByText("No records in this run")).toBeNull();
  expect(screen.getByText("1 held in Evidence")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Show records" }));
  expect(screen.queryByText(DIAGNOSTIC)).toBeNull();
});
