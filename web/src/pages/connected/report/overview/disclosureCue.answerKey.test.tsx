import { cleanup, render } from "@testing-library/react";
import { securityPage } from "../leads/security.fixture";
import { proofHandoff } from "../leads/proof.fixture";
import { JudgementRow } from "./JudgementRow";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { CallRow } from "./CallRow";

const mocks = vi.hoisted(() => ({ rows: [] as unknown[] }));
vi.mock("../Calendar", () => ({
  buildCalendar: () => ({ rows: mocks.rows, gaps: [] }),
  upcomingCalendarRows: () => mocks.rows,
}));

afterEach(cleanup);

let line = 0;
const text = (heading: string, ...paragraphs: string[]): Section => ({
  heading,
  level: 3,
  line: (line += 1),
  blocks: paragraphs.map((paragraph) => ({
    type: "text" as const,
    line: (line += 1),
    end: line,
    text: paragraph,
  })),
});
function entry(
  module: string,
  sections: Section[],
  confidence?: { value: number; band: string },
): OutputEntry {
  return {
    output: {
      id: `${module}-1`,
      module,
      label: module,
      href: `${module}.md`,
      sha256: "a".repeat(64),
      ...(confidence && { confidence }),
    },
    sections: [
      { heading: module, level: 1, line: (line += 1), blocks: [] },
      { heading: "Findings", level: 2, line: (line += 1), blocks: [] },
      ...sections,
    ],
    selected: true,
  };
}

const led = "Lead: Interest cover is thin at 3.1x\nCover of 3.1x leaves little room for a miss.";
const base = {
  folder: "run-1",
  issuer: "Northbridge",
  title: "Full credit assessment",
  period: "As of 2025-03-31",
  asOf: "2025-03-31",
  pathway: null,
  modules: {},
  changes: { first_run: true },
} as unknown as PublishedRun;
const snapshot = { workspace: { runs: {} } } as unknown as Snapshot;

function fixture() {
  const lead = entry(
    "CP-2",
    [
      text("Bottom line", led),
      text("Key findings", led),
      text("Contrary evidence and what would change the view", "Cash generation improved."),
    ],
    { value: 53, band: "Low" },
  );
  const selection = entry("CP-3", [text("Bottom line", led)], { value: 56, band: "Low" });
  const validation = entry("CP-5", [text("Bottom line", led)]);
  const block = lead.sections.find((s) => s.heading === "Bottom line")?.blocks[0];
  if (block?.type !== "text") throw new Error("fixture");
  const ran = (id: string) => ({ outputs: [`${id}-1`], default: `${id}-1` });
  const run = {
    ...base,
    modules: { "CP-2": ran("CP-2"), "CP-3": ran("CP-3"), "CP-5": ran("CP-5") },
    publicationVerified: true,
    lead: {
      module: "CP-2",
      output: "CP-2-1",
      sha256: lead.output.sha256,
      line: block.line,
      text: block.text,
    },
  } as unknown as PublishedRun;
  const entries = [lead, selection, validation];
  const view = {
    folder: run.folder,
    entries,
    lead,
    modules: entries.map(({ output }) => ({
      id: output.module,
      name: output.module,
      state: "Delivered",
      outputs: [],
    })),
    models: [],
    catalogue: undefined,
  } as unknown as ReportView;
  return { run, view };
}

function judgement() {
  const entry: OutputEntry = {
    output: {
      id: "CP-6-1",
      module: "CP-6",
      label: "CP-6",
      href: "CP-6.md",
      sha256: "c".repeat(64),
    },
    sections: [
      { heading: "CP-6", level: 1, line: 1, blocks: [] },
      { heading: "Findings", level: 2, line: 2, blocks: [] },
      {
        heading: "Key findings",
        level: 3,
        line: 3,
        blocks: [
          {
            type: "table",
            line: 6,
            headers: ["Measure", "FY2024", "Note", "Source"],
            rows: [
              { line: 8, cells: ["Gross leverage", "6.53x", "Per CP-1C.", "annual_report.pdf"] },
            ],
          },
        ],
      },
    ],
    selected: true,
  };
  return render(
    <JudgementRow
      snapshot={{} as Snapshot}
      run={{ folder: "run-1" } as PublishedRun}
      view={{ entries: [entry], lead: entry } as unknown as ReportView}
    />,
  ).container;
}

const classes = (el: Element) => (el.getAttribute("class") ?? "").split(/\s+/);

function expectCue(container: Element, only?: (s: Element) => boolean) {
  const all = Array.from(container.querySelectorAll("summary")).filter(only ?? (() => true));
  expect(all.length).toBeGreaterThan(0);
  for (const s of all) {
    const c = classes(s);
    expect(c, s.textContent).toContain("min-h-8");
    expect(c, s.textContent).toContain("items-center");
    expect(s.querySelector('svg[aria-hidden="true"]'), s.textContent).not.toBeNull();
    expect(classes(s.parentElement as Element), s.textContent).toContain("group");
  }
}

// Ruling 2026-12-08-shaped-credit-narrative.md supersedes 2026-12-01-lead-less-prose.md and
// amends D-34: Overview CallRow and JudgementRow prose are rendered open as claim-first shaped
// narratives (not behind <details><summary>). Remaining <details> disclosures (JudgementRow tables
// and CP-3 security matrix Why summaries) keep their chevron cue.
it("renders Overview call prose open without hiding the lead paragraph behind a summary disclosure", () => {
  const { run, view } = fixture();
  const { container } = render(<CallRow snapshot={snapshot} run={run} view={view} />);
  expect(container.textContent).toContain("Interest cover is thin at 3.1x");
  expect(container.textContent).toContain("Cover of 3.1x leaves little room for a miss.");
  // Structural: the lead is drawn open, never inside <details>, and carries no disclosure chevron.
  const lead = Array.from(container.querySelectorAll("p")).find(
    (p) => p.textContent === "Interest cover is thin at 3.1x",
  );
  expect(lead).toBeDefined();
  expect((lead as Element).closest("details")).toBeNull();
  expect(container.querySelector("summary")).toBeNull();
  expect((lead as Element).querySelector("svg")).toBeNull();
  expect((lead as Element).parentElement?.querySelector("svg")).toBeNull();
  // Where a disclosure remains (a clamped continuation's More/Less toggle) it is a real button.
  for (const toggle of container.querySelectorAll("button[aria-expanded]"))
    expect(classes(toggle), toggle.textContent).toContain("min-h-8");
});

it("draws a chevron cue on the JudgementRow passage table summary", () => {
  expectCue(judgement());
});

it("draws a chevron cue on every security matrix Why summary", () => {
  const { container } = render(securityPage(proofHandoff("CP-3")));
  expectCue(container, (s) => s.textContent.trim().startsWith("Why"));
});
