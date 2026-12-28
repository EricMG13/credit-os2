import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { CallRow } from "./CallRow";
import { DatesRow } from "./DatesRow";

const mocks = vi.hoisted(() => ({ rows: [] as unknown[] }));
vi.mock("../calendarData", () => ({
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

function renderCall() {
  const { run, view } = fixture();
  return render(<CallRow snapshot={snapshot} run={run} view={view} />).container;
}

const classes = (el: Element) => (el.getAttribute("class") ?? "").split(/\s+/);

// Re-keyed under docs/rulings/2026-12-08-shaped-credit-narrative.md: CallRow prose renders open
// without <details><summary>; any disclosure or summary control still keeps the 32 px min-h-8 target.
it("renders CallRow lead open without hiding behind summary, and keeps any summary/disclosure at 32 px (min-h-8)", () => {
  const root = renderCall();
  expect(root.textContent).toContain("Interest cover is thin at 3.1x");
  expect(root.textContent).toContain("Cover of 3.1x leaves little room for a miss.");
  expect(root.querySelector("details")).toBeNull();
  // Non-vacuity: the lead no longer draws a summary, so the 32 px loop also covers the row's
  // in-page links; it must find at least one control to check.
  const controls = root.querySelectorAll("summary, button[aria-expanded], a[href^='#']");
  expect(controls.length).toBeGreaterThan(0);
  for (const control of controls) {
    const c = classes(control);
    expect(c, control.textContent).toContain("min-h-8");
    expect(c, control.textContent).toContain("items-center");
    expect(c.includes("inline-flex") || c.includes("flex"), control.textContent).toBe(true);
  }
});

it("draws no small grey text in the call row", () => {
  const offenders = [...renderCall().querySelectorAll("*")]
    .filter((el) => el.getAttribute("aria-disabled") !== "true")
    .filter((el) => {
      const c = classes(el);
      return (
        (c.includes("text-small") || c.includes("text-caption")) &&
        (c.includes("text-text-secondary") || c.includes("text-text-tertiary"))
      );
    })
    .map((el) => `${el.tagName} ${el.getAttribute("class") ?? ""}`);
  expect(offenders).toEqual([]);
});

it("fills no Overview dot with a surface or border token", () => {
  mocks.rows = [
    {
      cells: ["2027-06-30", "", "", "Revolver", "Scheduled", "", "Maturity wall"],
      from: Date.parse("2027-06-30T00:00:00Z"),
      to: Date.parse("2027-06-30T00:00:00Z"),
      href: "/report/run#evidence/10",
      owner: "Liquidity",
      timingWithinRecordedPeriod: false,
    },
  ];
  const dates = render(
    <DatesRow
      snapshot={{} as Snapshot}
      run={{ folder: "run", asOf: "2025-03-31" } as PublishedRun}
      view={{ entries: [] } as unknown as ReportView}
    />,
  ).container;
  const roots = [renderCall(), dates];
  const dots = roots
    .flatMap((root) => [...root.querySelectorAll("*")])
    .filter((el) => {
      const c = classes(el);
      if (!c.includes("rounded-ds-full") && !c.includes("rounded-full")) return false;
      const small = c.some((x) => /^size-(\d+(\.\d+)?)$/.test(x) && Number(x.slice(5)) <= 3);
      return small || el.getAttribute("aria-hidden") === "true";
    })
    .filter((el) => classes(el).some((x) => /^bg-(surface|border)-/.test(x)))
    .map((el) => el.getAttribute("class"));
  expect(dots).toEqual([]);
});
