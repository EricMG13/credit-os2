import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import {
  evidenceToken,
  type OutputEntry,
  type PublishedRun,
  type ScriptCheckOutcome,
  type Snapshot,
} from "../publishedReport";
import { ReportEvidence } from "./Evidence";
import { PublishedTraceProvider } from "./PublishedTrace";
import { leadProps } from "./leads/fixtures/load";
import type { ReportView } from "../reportView";
import { sourceCoverage } from "./evidenceCoverage";
import { gapSeverity } from "./EvidenceGaps";
import replay from "./leads/foundation/cp1_replay_tdg.json";

afterEach(cleanup);

const issuer = "retained-tdg";
const markdown = readFileSync(
  resolve(import.meta.dirname, "../../../../../tests/fixtures/live_2026_11_25/CP-1-replay-tdg.md"),
  "utf8",
);
const digest = createHash("sha256").update(markdown).digest("hex");
const entry: OutputEntry = {
  output: {
    id: `${issuer}/CP-1.md`,
    module: "CP-1",
    label: "Financial foundation",
    href: "CP-1.md",
    sha256: digest,
  },
  selected: true,
  sections: replay.sections as OutputEntry["sections"],
};
const emptyEvidence = {
  sources: [],
  unused: [],
  unrecorded: [],
  handoffs: [],
  zip: null,
  downloads: [],
  noSourcesModules: [],
  record: { calls: [], instructions: [], hashes: [], cap: null },
};
const run = { folder: issuer, evidence: emptyEvidence } as unknown as PublishedRun;
const emptySnapshot = { chips: {} } as Snapshot;

function draw({
  target,
  entries = [entry],
  picked = run,
  snapshot = emptySnapshot,
  view,
}: {
  target?: string;
  entries?: OutputEntry[];
  picked?: PublishedRun;
  snapshot?: Snapshot;
  view?: ReportView;
} = {}) {
  return render(
    <PublishedTraceProvider
      entries={entries}
      folder={picked.folder}
      snapshot={snapshot}
      route={target ?? ""}
    >
      <ReportEvidence
        entries={entries}
        run={picked}
        snapshot={snapshot}
        target={target}
        view={view}
        mode="synthetic"
      />
    </PublishedTraceProvider>,
  );
}

it("opens the retained TransDigm row at its exact written value and period, and restores search focus", async () => {
  expect(markdown.split("\n")[378]).toMatch(
    /^\| FY2024 \/ 2024-09-30 \| 6\.53 \| 4\.88 \| x \| Carrying-value debt/,
  );
  const search = draw({ target: "find" });
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "4.88x 2024-09-30" } });
  const result = screen.getByText("FY2024 / 2024-09-30 · Handoff line 379").closest("li");
  if (!result) throw new Error("Expected the exact retained row in search results");
  const source = within(result).getByRole("button", {
    name: /Show sources for Chart data: leverage/,
  });
  act(() => {
    source.focus();
  });
  fireEvent.click(source);
  const pane = within(await screen.findByRole("dialog"));
  expect(pane.getByRole("region", { name: "Findings" })).toHaveTextContent("FY2024 / 2024-09-30");
  expect(pane.getByRole("region", { name: "Findings" })).toHaveTextContent("4.88");
  expect(pane.getByRole("region", { name: "Findings" })).toHaveTextContent(/Reporting unit\s*x/);
  expect(pane.queryByText(/Cited page/)).toBeNull();
  fireEvent.click(pane.getByRole("button", { name: /close/i }));
  await waitFor(() => expect(source).toHaveFocus());
  search.unmount();

  draw({ target: evidenceToken(entry, 379) });
  const saved = screen.getByRole("region", { name: "Financial foundation handoff" });
  expect(within(saved).getByRole("cell", { name: "4.88" })).toBeVisible();
  expect(within(saved).getByText("FY2024 / 2024-09-30")).toBeVisible();
  expect(within(saved).queryByText("FY2023 / 2023-09-30")).toBeNull();
});

function output(id: string, module: string, gaps: string[][]): OutputEntry {
  return {
    output: {
      id: `northbridge/${id}`,
      module,
      label: "Saved",
      href: "handoff.md",
      sha256: "a".repeat(64),
    },
    selected: true,
    sections: [
      {
        heading: "Gaps",
        level: 2,
        line: 15,
        blocks: [
          {
            type: "table",
            line: 16,
            headers: ["Severity", "Gap", "Area", "Reason", "Reporting period"],
            rows: gaps.map((cells, index) => ({ cells, line: index + 17 })),
          },
        ],
      },
      { heading: "Findings", level: 2, line: 30, blocks: [] },
      {
        heading: "Limitations",
        level: 3,
        line: 31,
        blocks: [
          {
            type: "text",
            line: 32,
            end: 33,
            text: "Only consolidated accounts were reviewed.\nBasis: accounts.pdf, page 11",
          },
        ],
      },
    ],
  };
}

const foundation = output("foundation", "CP-1", [
  ["Critical", "Liquidity could not be established", "Cash", "Facility statement absent"],
  ["High", "Legal perimeter is incomplete", "Debt", "Borrower not identified", "FY2024"],
  ["Material", "", "Debt", "The row is missing its written title"],
  ["Low", "Footnote unavailable", "Cash", ""],
  ["Unrecognized", "No severity mapping", "Cash", ""],
  ["", "Severity was omitted", "Cash", ""],
  ["None", "Reporting dates missing", "Cash", ""],
  ["Medium", "Earlier reporting period unavailable", "Cash", ""],
]);
const other = output("legal", "CP-4", [
  ["Material", "Legal perimeter is incomplete", "Debt", ""],
  ["Scope limit", "No recovery estimate", "Valuation", ""],
]);
// The run's module table orders the reader's limitation rows, which What's missing lists (G-8).
const northbridge = {
  ...run,
  folder: "northbridge",
  modules: { "CP-1": { outputs: [], default: "" }, "CP-4": { outputs: [], default: "" } },
} as unknown as PublishedRun;

it("opens Trust with four fixed totals and shows at most five distinct gaps in rank order", () => {
  draw({ entries: [foundation, other], picked: northbridge });
  const tabs = within(screen.getByRole("navigation", { name: "Evidence sections" }));
  expect(tabs.getAllByRole("link").map((link) => link.textContent)).toEqual([
    "Trust",
    "Find a figure",
    "What's missing",
    "Audit",
  ]);
  expect(tabs.getByRole("link", { name: "Trust" })).toHaveAttribute("aria-current", "page");
  const counts = within(screen.getByLabelText("Gaps by severity"));
  for (const [label, count] of [
    ["Critical", 1],
    ["Material", 2],
    ["Minor", 5],
    ["Scope limit", 1],
  ] as const) {
    expect(counts.getByText(label).closest("div")?.querySelector("dd")).toHaveTextContent(
      String(count),
    );
  }
  const list = within(screen.getByRole("region", { name: "Gaps summary" }));
  expect(list.getAllByRole("listitem")).toHaveLength(5);
  // Spec 3.2(2): a word no rule matches, and no word at all, are Minor, in the handoff's order.
  expect(list.queryByText(/unclassified/i)).toBeNull();
  expect(list.getAllByRole("listitem")[3]).toHaveTextContent("No severity mapping");
  expect(list.getAllByRole("listitem")[4]).toHaveTextContent("Severity was omitted");
  expect(list.getAllByRole("listitem")[0]).toHaveTextContent("Liquidity could not be established");
  expect(list.getAllByRole("listitem")[1]).toHaveTextContent("Legal perimeter is incomplete");
  expect(list.getAllByText("Legal perimeter is incomplete")).toHaveLength(1);
  expect(screen.queryByRole("heading", { name: "Script checks" })).toBeNull();
});

it("cross-filters severity and module, puts untitled rows on Audit, and keeps the legacy wording in the pane", async () => {
  const missing = draw({ target: "missing", entries: [foundation, other], picked: northbridge });
  const initialLedger = within(screen.getByRole("table", { name: "Recorded gaps" }));
  expect(initialLedger.getByRole("row", { name: /Severity was omitted/ })).toHaveTextContent(
    "Minor",
  );
  const grid = within(screen.getByRole("table", { name: "Gap counts by severity and module" }));
  const cell = grid.getByRole("button", { name: "Financial foundation, Material: 1" });
  fireEvent.click(cell);
  expect(cell).toHaveAttribute("aria-pressed", "true");
  const ledger = within(screen.getByRole("table", { name: "Recorded gaps" }));
  expect(ledger.getAllByRole("row")).toHaveLength(2);
  expect(ledger.getByRole("row", { name: /Legal perimeter is incomplete/ })).toHaveTextContent(
    "Material",
  );
  expect(screen.getByText("Only consolidated accounts were reviewed.")).toBeVisible();
  fireEvent.click(
    ledger.getByRole("button", { name: "Show sources for Legal perimeter is incomplete" }),
  );
  const pane = await screen.findByRole("dialog");
  expect(pane).toHaveTextContent("High");
  expect(pane).toHaveTextContent("Borrower not identified");
  missing.unmount();

  draw({ target: "audit", entries: [foundation, other], picked: northbridge });
  const summary = screen.getByRole("button", { name: "Audit records", exact: true });
  expect(summary).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("heading", { name: "Script checks" })).toBeNull();
  fireEvent.click(summary);
  const issue = await screen.findByText(/Gap title missing/);
  expect(issue).toHaveTextContent("Financial foundation");
  expect(within(issue).getByRole("link", { name: "Handoff line 19" })).toHaveAttribute(
    "href",
    `/report/northbridge#evidence/${evidenceToken(foundation, 19)}`,
  );
  expect(screen.getByRole("heading", { name: "Unused handoff sections" })).toBeVisible();
});

it("keeps a word no rule names in the pane of the gap it counts as Minor", async () => {
  draw({ target: "missing", entries: [foundation], picked: northbridge });
  const ledger = within(screen.getByRole("table", { name: "Recorded gaps" }));
  const row = ledger.getByRole("row", { name: /No severity mapping/ });
  expect(row.firstElementChild).toHaveTextContent("Minor");
  fireEvent.click(
    within(row).getByRole("button", { name: "Show sources for No severity mapping" }),
  );
  expect(await screen.findByRole("dialog")).toHaveTextContent("Unrecognized");
});

it("counts only completed checks and excludes not checked outcomes", () => {
  const statuses = ["agreed", "not checked", "disagreed"];
  const scriptChecks: NonNullable<PublishedRun["evidence"]["scriptChecks"]> = [
    {
      module: "CP-1",
      attempt: 1,
      response: null,
      counts: [],
      scripts: [],
      outcomes: statuses.map((status): ScriptCheckOutcome => ({
        figure: null,
        register: null,
        row: null,
        status,
        reason: null,
        script: null,
        stated: null,
        recomputed: null,
        recomputedLabel: null,
        tolerance: null,
        unit: null,
      })),
    },
  ];
  const picked: PublishedRun = { ...northbridge, evidence: { ...emptyEvidence, scriptChecks } };
  draw({ entries: [foundation], picked });
  const checks = screen.getByRole("region", { name: "Checks" });
  expect(checks).toHaveTextContent("1 of 2");
});

it.each([
  ["High (blocking)", "Material"],
  ["Medium / High", "Material"],
  ["Temporal fit / MATERIAL", "Material"],
  ["Use restriction", "Scope limit"],
  ["boundary / minor", "Scope limit"],
  ["critical boundary", "Critical"],
  ["Low", "Minor"],
  [null, "Minor"],
  ["unranked", "Minor"],
  ["Moderate", "Minor"],
  ["None", "Minor"],
] as const)("maps legacy severity %s to %s", (written, mapped) => {
  expect(gapSeverity(written)).toBe(mapped);
});

const sourceFile = (name: string, readBy = ["CP-0", "CP-1"]) => ({
  name,
  type: name.split(".").at(-1) ?? null,
  readBy,
  sha256: null,
  documentDate: null,
});

const coverageTable = () =>
  screen.getByRole("table", { name: "Document coverage by period and type" });

function periodHeaders() {
  return Array.from(coverageTable().querySelectorAll('th[scope="rowgroup"]')).map(
    (heading) => heading.textContent,
  );
}

it("orders the retained TransDigm source register and preserves the original coverage labels", () => {
  const sources = [
    "TDG_2024-12-28_10-Q_0001260221-25-000014_tdg-20241228.htm.jsonl",
    "TDG_FY2024_annual-report_SEC-PDF_0001260221-25-000008_a841225transd-9b8b215f.pdf",
    "TDG market quotes 2024-09-30.md",
    "TDG_2024-03-30_10-Q_0001260221-24-000046_tdg-20240330.htm.jsonl",
    "TDG_2024-06-29_10-Q_0001260221-24-000069_tdg-20240629.htm.jsonl",
    "TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm.jsonl",
    "d496141dex101.htm.jsonl",
    "d739389dex101.htm.jsonl",
    "d826058dex41.htm.jsonl",
    "d833756dex101.htm.jsonl",
    "d887611dex101.htm.jsonl",
    "d887611dex41.htm.jsonl",
  ].map((name) => sourceFile(name));
  draw({ picked: { ...run, evidence: { ...emptyEvidence, sources } } });
  expect(periodHeaders().slice(0, 4)).toEqual([
    "Q2 FY2024 and H1 to 2024-03-30",
    "Q3 FY2024 and 9M to 2024-06-29",
    "FY2024",
    "Q1 FY2025 to 2024-12-28",
  ]);
  const coverage = within(coverageTable());
  const outside = coverage.getByText("Periods outside the timeline");
  for (const period of [
    "FY2024 and FY2023 (income and cash flow also FY2022)",
    "Period not recorded",
  ]) {
    expect(outside.compareDocumentPosition(coverage.getByText(period))).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  }
  expect(coverage.getAllByRole("cell", { name: "1" })).toHaveLength(5);
  expect(coverage.getByRole("cell", { name: "7" })).toBeVisible();
  expect(coverage.getAllByText("Requirement not recorded")).toHaveLength(6);
  expect(
    coverage.getByText(
      "Annual report on Form 10-K, audited (Ernst & Young, opinion dated 2024-11-07)",
    ),
  ).toBeVisible();
  expect(screen.getByRole("link", { name: "View supplied files" })).toHaveAttribute(
    "href",
    "#evidence/sources",
  );
});

it("keeps the three Northbridge files together without recorded periods or types", () => {
  const sources = [
    "northbridge-credit-agreement.txt",
    "northbridge-filing.txt",
    "northbridge-portfolio.xlsx",
  ].map((name) => ({ ...sourceFile(name), documentDate: "2025-06-30" }));
  draw({
    entries: [foundation, other],
    picked: { ...northbridge, evidence: { ...emptyEvidence, sources } },
  });
  expect(periodHeaders()).toEqual(["Period not recorded"]);
  const coverage = within(coverageTable());
  const row = within(coverage.getByRole("row", { name: /Type not recorded/ }));
  expect(row.getAllByRole("cell").map((cell) => cell.textContent)).toEqual([
    "3",
    "Requirement not recorded",
  ]);
  expect(coverage.queryByText("2025-06-30")).toBeNull();
});

it("shows the verified document and page for exactly the result's line", async () => {
  const file = "accounts.pdf";
  const sha256 = "c".repeat(64);
  const href = `/connected/sources/northbridge/${sha256}/${file}`;
  const chips: Snapshot["chips"] = {
    [`${foundation.output.id}:32`]: [
      {
        file,
        sha256,
        href,
        pageHref: `${href}?page=11`,
        label: null,
        quote: null,
        excerpt: null,
        source: file,
        reason: null,
      },
    ],
  };
  draw({
    target: "find",
    entries: [foundation],
    picked: northbridge,
    snapshot: { ...emptySnapshot, chips },
  });
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "consolidated accounts" } });
  expect(screen.getByText("accounts.pdf · Cited page 11")).toBeVisible();
  const result = screen.getByText("Handoff line 32").closest("li");
  if (!result) throw new Error("Expected the cited result");
  fireEvent.click(within(result).getByRole("button", { name: "Show sources for Limitations" }));
  const references = within(await screen.findByRole("dialog")).getByRole("region", {
    name: "Source references",
  });
  expect(references).toHaveTextContent(file);
  expect(references).toHaveTextContent("Cited page 11");
  expect(within(references).queryByRole("link", { name: /open source/i })).toBeNull();
});

function readinessCoverage(rows: string[][]): OutputEntry {
  return {
    ...output("readiness", "CP-0", []),
    sections: [
      {
        heading: "Source inventory",
        level: 2,
        line: 1,
        blocks: [
          {
            type: "table",
            line: 2,
            headers: ["Document", "Document Type", "Period Coverage", "Required documents"],
            rows: rows.map((cells, index) => ({ line: index + 3, cells })),
          },
        ],
      },
    ],
  };
}

it("groups multiple types under each period and compares only explicitly matching requirements", () => {
  const readiness = readinessCoverage([
    ["current.pdf", "Annual filing", "FY2024", "2"],
    ["release.pdf", "Earnings release", "FY2024", "1"],
    ["", "Annual filing", "FY2023", "1"],
    ["", "Quarterly filing", "Q1 FY2025", "1"],
    ["", "Quarterly filing", "Q1 FY2025", "2"],
  ]);
  const sources = [sourceFile("current.pdf"), sourceFile("release.pdf", ["CP-0"])];
  const groups = [{ label: "Used by a module", rows: sources }];
  const all = sourceCoverage(groups, [readiness]);
  expect(sourceCoverage(groups, [readiness], "CP-0")).toEqual(all);
  expect(sourceCoverage(groups, [readiness, entry], "CP-1").timeline).toEqual([
    { period: "FY2024", documents: [{ type: "Annual filing", supplied: 1, required: null }] },
  ]);
  draw({
    entries: [readiness],
    picked: { ...run, evidence: { ...emptyEvidence, sources } },
    target: "summary/CP-0",
  });
  expect(periodHeaders()).toEqual(["FY2023", "FY2024", "Q1 FY2025"]);
  const coverage = within(coverageTable());
  const annual = coverage.getByText("FY2024").closest("tbody");
  if (!annual) throw new Error("Expected a group for FY2024");
  expect(within(annual).getByRole("row", { name: "Annual filing 1 2" })).toBeVisible();
  expect(within(annual).getByRole("row", { name: "Earnings release 1 1" })).toBeVisible();
  expect(coverage.getByRole("row", { name: "Annual filing Supply not recorded 1" })).toBeVisible();
  expect(
    coverage.getByRole("row", {
      name: "Quarterly filing Supply not recorded Requirement not recorded",
    }),
  ).toBeVisible();
  expect(screen.getByRole("link", { name: "View supplied files" })).toHaveAttribute(
    "href",
    "#evidence/sources/CP-0",
  );
});

it("orders every written end and leaves incompatible labels outside the timeline", () => {
  const rows = [
    ["", "Quarterly filing", "Q1 FY2025 to 2024-12-28", "1"],
    ["", "Loan statement", "2024-10-15", "1"],
    ["", "Annual filing", "FY2023 (2023-09-30)", "1"],
    ["", "Accounts", "LTM / 2024-10-20", "1"],
    ["", "Annual filing", "FY2024 / 2024-09-30", "1"],
    ["", "Quarterly filing", "Q3 FY2024 and H1 to 2024-06-29", "1"],
    ["", "Quarterly filing", "Q2 FY2024 to 2024-02-30", "1"],
    ["", "Accounts", "LTM", "1"],
  ];
  function order(records: string[][]) {
    const coverage = sourceCoverage([], [readinessCoverage(records)]);
    return Object.values(coverage).map((group) => group.map(({ period }) => period));
  }
  const unplaced = ["Q3 FY2024 and H1 to 2024-06-29", "Q2 FY2024 to 2024-02-30", "LTM"];
  expect(order(rows)).toEqual([
    [
      "FY2023 (2023-09-30)",
      "FY2024 / 2024-09-30",
      "2024-10-15",
      "LTM / 2024-10-20",
      "Q1 FY2025 to 2024-12-28",
    ],
    [],
    unplaced,
  ]);
  expect(order([...rows, ["", "Quarterly filing", "Q3 FY2024", "1"]])).toEqual([
    [
      "FY2023 (2023-09-30)",
      "Q3 FY2024",
      "FY2024 / 2024-09-30",
      "2024-10-15",
      "LTM / 2024-10-20",
      "Q1 FY2025 to 2024-12-28",
    ],
    [],
    unplaced,
  ]);
});

it("keeps written dates chronological across fiscal period classes when a year has no exact date", () => {
  const readiness = readinessCoverage([
    ["", "Quarterly filing", "Q1 FY2025 to 2024-12-28", "1"],
    ["", "Annual filing", "FY2024", "1"],
    ["", "Interim accounts", "9M FY2024 to 2024-06-29", "1"],
  ]);
  expect(sourceCoverage([], [readiness]).timeline.map(({ period }) => period)).toEqual([
    "9M FY2024 to 2024-06-29",
    "FY2024",
    "Q1 FY2025 to 2024-12-28",
  ]);
});

it("puts a fiscal label aside when more than one position fits the written dates", () => {
  const readiness = readinessCoverage([
    ["", "Quarterly filing", "Q1 FY2025 to 2024-12-28", "1"],
    ["", "Annual filing", "FY2024", "2"],
    ["", "Loan statement", "2024-10-15", "1"],
    ["", "Interim accounts", "9M FY2024 to 2024-06-29", "1"],
  ]);
  draw({ entries: [readiness] });
  expect(periodHeaders()).toEqual([
    "9M FY2024 to 2024-06-29",
    "2024-10-15",
    "Q1 FY2025 to 2024-12-28",
    "FY2024",
  ]);
  const coverage = within(coverageTable());
  expect(coverage.getByText("Periods without comparable dates")).toBeVisible();
  expect(coverage.getByRole("row", { name: "Annual filing Supply not recorded 2" })).toBeVisible();
});

it("does not position a calendar month by its month number on the fiscal timeline", () => {
  const readiness = readinessCoverage([
    ["", "Quarterly filing", "Q1 FY2025 to 2024-12-28", "1"],
    ["", "Loan statement", "Jul 2024", "1"],
    ["", "Interim accounts", "9M FY2024 to 2024-06-29", "1"],
  ]);
  const coverage = sourceCoverage([], [readiness]);
  expect(coverage.timeline.map(({ period }) => period)).toEqual([
    "9M FY2024 to 2024-06-29",
    "Q1 FY2025 to 2024-12-28",
  ]);
  expect(coverage.namedOnly.map(({ period }) => period)).toEqual(["Jul 2024"]);
});

it.each([
  {
    name: "mixed periods",
    periods: ["FY2024", "Jul 2024", "Q3 FY2024", "Apr 2024"],
    timeline: ["Q3 FY2024", "FY2024"],
    namedOnly: ["Apr 2024", "Jul 2024"],
  },
  {
    name: "fiscal periods alone",
    periods: ["FY2024", "Q3 FY2024"],
    timeline: ["Q3 FY2024", "FY2024"],
    namedOnly: [],
  },
  {
    name: "calendar periods alone",
    periods: ["Jul 2024", "Apr 2024"],
    timeline: ["Apr 2024", "Jul 2024"],
    namedOnly: [],
  },
])(
  "preserves comparable positions without exact dates in $name",
  ({ periods, timeline, namedOnly }) => {
    const readiness = readinessCoverage(periods.map((period) => ["", "Filing", period, "1"]));
    const coverage = sourceCoverage([], [readiness]);
    expect(coverage.timeline.map(({ period }) => period)).toEqual(timeline);
    expect(coverage.namedOnly.map(({ period }) => period)).toEqual(namedOnly);
  },
);

it.each(["2024-06-29", "2024-05-30"])(
  "keeps an undated fiscal label out when dated anchors meet or conflict (%s)",
  (nextEnd) => {
    const next = `Q1 FY2025 to ${nextEnd}`;
    const prior = "9M FY2024 to 2024-06-29";
    const readiness = readinessCoverage([
      ["", "Interim accounts", prior, "1"],
      ["", "Annual filing", "FY2024", "1"],
      ["", "Quarterly filing", next, "1"],
    ]);
    const coverage = sourceCoverage([], [readiness]);
    expect(coverage.timeline.map(({ period }) => period)).toEqual(
      nextEnd === "2024-06-29" ? [prior, next] : [next, prior],
    );
    expect(coverage.namedOnly.map(({ period }) => period)).toEqual(["FY2024"]);
  },
);

it("lists the unused fixed-module prose and excludes prose the module shows or holds for another module", async () => {
  const fixed: OutputEntry = {
    ...entry,
    sections: [
      { level: 2, line: 1, heading: "Findings", blocks: [] },
      {
        level: 3,
        line: 2,
        heading: "Bottom line",
        blocks: [{ type: "text", line: 3, end: 3, text: "The reviewed measures are steady." }],
      },
      {
        level: 3,
        line: 4,
        heading: "Operating stability",
        blocks: [
          { type: "text", line: 5, end: 5, text: "The operating position remained steady." },
        ],
      },
      { level: 3, line: 6, heading: "Analytical appendix", blocks: [] },
      {
        level: 4,
        line: 7,
        heading: "Source register context",
        blocks: [
          {
            type: "text",
            line: 8,
            end: 8,
            text: "A supplementary scope explanation sits in the appendix.",
          },
        ],
      },
      {
        level: 2,
        line: 9,
        heading: "Request",
        blocks: [
          { type: "text", line: 10, end: 10, text: "Hidden instruction to a downstream module." },
        ],
      },
    ],
  };
  const view = { ...leadProps(fixed).view, modules: [] }; // G-31: chart tables moved to Evidence › Audit
  draw({ target: "audit", entries: [fixed], view });
  expect(screen.queryByRole("region", { name: "Unused handoff sections" })).toBeNull();
  fireEvent.click(screen.getByText("Audit records"));
  const unused = within(await screen.findByRole("region", { name: "Unused handoff sections" }));
  expect(unused.getByRole("link", { name: "Source register context" })).toHaveAttribute(
    "href",
    `/report/${issuer}#evidence/${evidenceToken(fixed, 7)}`,
  );
  expect(unused.queryByRole("link", { name: "Bottom line" })).toBeNull();
  expect(unused.queryByRole("link", { name: "Operating stability" })).toBeNull();
  expect(unused.queryByRole("link", { name: "Request" })).toBeNull();
  expect(screen.queryByText("Hidden instruction to a downstream module.")).toBeNull();
});

it("does not call the retained TransDigm module header's limitations or basis unused", async () => {
  expect(markdown.split("\n")[84]).toBe("### Limitations");
  const view = { ...leadProps(entry).view, modules: [] }; // G-31: chart tables moved to Evidence › Audit
  draw({ target: "audit", view });
  fireEvent.click(screen.getByText("Audit records"));
  const unused = within(await screen.findByRole("region", { name: "Unused handoff sections" }));
  expect(unused.queryByRole("link", { name: "Limitations" })).toBeNull();
  expect(unused.queryByRole("link", { name: /Entity period key/i })).toBeNull();
  expect(unused.getByRole("link", { name: /Source register/i })).toHaveAttribute(
    "href",
    `/report/${issuer}#evidence/${evidenceToken(entry, 89)}`,
  );
});

it("finds a titled gap once and opens the exact row with its cited source", async () => {
  const file = "accounts.pdf";
  const sha256 = "c".repeat(64);
  const href = `/connected/sources/northbridge/${sha256}/${file}`;
  const chips: Snapshot["chips"] = {
    [`${foundation.output.id}:18`]: [
      {
        file,
        sha256,
        href,
        pageHref: `${href}?page=11`,
        label: null,
        quote: null,
        excerpt: null,
        source: file,
        reason: null,
      },
    ],
  };
  draw({
    target: "find",
    entries: [foundation],
    picked: northbridge,
    snapshot: { ...emptySnapshot, chips },
  });
  const search = screen.getByRole("searchbox");
  for (const query of ["legal perimeter", "financial foundation legal perimeter"]) {
    fireEvent.change(search, { target: { value: query } });
    expect(screen.getByRole("status")).toHaveTextContent("1 match");
    expect(screen.queryByRole("region", { name: "Handoff lines" })).toBeNull();
    const gaps = within(screen.getByRole("region", { name: "Gaps" }));
    expect(gaps.getAllByRole("listitem")).toHaveLength(1);
    expect(gaps.getByText("FY2024 · Handoff line 18")).toBeVisible();
    expect(gaps.getByText("accounts.pdf · Cited page 11")).toBeVisible();
  }
  fireEvent.click(
    screen.getByRole("button", { name: "Show sources for Legal perimeter is incomplete" }),
  );
  const pane = within(await screen.findByRole("dialog"));
  expect(pane.getByRole("region", { name: "Findings" })).toHaveTextContent(
    "Borrower not identified",
  );
  const references = within(pane.getByRole("region", { name: "Source references" }));
  expect(references.getByText(/Cited page 11/)).toBeVisible();
  expect(references.queryByRole("link", { name: /open source/i })).toBeNull();
});

it("keeps the retained TransDigm profile register out of Audit only for the selected header", async () => {
  // TransDigm FY2024 retained replay, run 20261125-162721-01, CP-1A lines 152–156.
  const profile: OutputEntry = {
    ...entry,
    output: {
      ...entry.output,
      id: `${issuer}/CP-1A.md`,
      module: "CP-1A",
      label: "Business & governance",
      sha256: "824a503671d272fc54993a79022bfa981e138a74fa41215693c3e1b6e5a3eb11",
    },
    sections: [
      {
        heading: "company_description",
        line: 152,
        level: 3,
        blocks: [
          {
            type: "table",
            line: 154,
            headers: ["Issuer", "Business description", "Country", "Sector", "Source"],
            rows: [
              {
                line: 156,
                cells: [
                  "TransDigm Group Incorporated",
                  "Designs, produces and supplies engineered aircraft components through TransDigm Inc. and controlled subsidiaries; Power & Control, Airframe and Non-aviation reporting segments",
                  "United States",
                  "Aerospace and defense components",
                  "TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm.jsonl, pages 4–6; d887611dex101.htm.jsonl, page 1",
                ],
              },
            ],
          },
        ],
      },
    ],
  };
  const saved = { ...profile, selected: false };
  for (const item of [profile, saved]) {
    const audit = draw({
      target: "audit",
      entries: [item],
      view: { ...leadProps(item).view, modules: [] },
    }); // G-31: chart tables moved to Evidence › Audit
    fireEvent.click(screen.getByText("Audit records"));
    const unused = within(await screen.findByRole("region", { name: "Unused handoff sections" }));
    const register = unused.queryByRole("link", { name: "company_description" });
    if (item.selected) expect(register).toBeNull();
    else
      expect(register).toHaveAttribute(
        "href",
        `/report/${issuer}#evidence/${evidenceToken(saved, 152)}`,
      );
    audit.unmount();
  }
});

it("keeps the retained TransDigm confidence inputs out of Audit only when the header uses them", async () => {
  expect(markdown.split("\n")[446]).toBe("### Confidence inputs");
  const scored: OutputEntry = {
    ...entry,
    output: { ...entry.output, confidence: { value: 56, band: "Low" } },
  };
  const unreadable = { ...scored, output: { ...scored.output, parseError: "Cannot read handoff" } };
  for (const item of [scored, entry, unreadable]) {
    const audit = draw({
      target: "audit",
      entries: [item],
      view: { ...leadProps(item).view, modules: [] },
    }); // G-31: chart tables moved to Evidence › Audit
    fireEvent.click(screen.getByText("Audit records"));
    const unused = within(await screen.findByRole("region", { name: "Unused handoff sections" }));
    const inputs = unused.queryByRole("link", { name: "Confidence inputs" });
    if (item === scored) expect(inputs).toBeNull();
    else
      expect(inputs).toHaveAttribute(
        "href",
        `/report/${issuer}#evidence/${evidenceToken(item, 447)}`,
      );
    audit.unmount();
  }
});

it("W-10: tidies Dated YYYY-MM-DD section headers in Source coverage without altering written values", () => {
  const readiness = readinessCoverage([
    ["press.pdf", "Event notice", "Dated 2025-11-21", "1"],
    ["annual.pdf", "Annual filing", "FY2024", "1"],
  ]);
  draw({
    entries: [readiness],
    picked: { ...run, evidence: { ...emptyEvidence, sources: [sourceFile("annual.pdf")] } },
    target: "summary/CP-0",
  });
  expect(periodHeaders()).toContain("Dated 21 Nov 2025");
  expect(periodHeaders()).not.toContain("Dated 2025-11-21");
});
