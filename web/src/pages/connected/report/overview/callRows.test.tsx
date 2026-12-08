import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { CallRow } from "./CallRow";
import { JudgementRow } from "./JudgementRow";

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

const run = {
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

function view(entries: OutputEntry[], lead?: OutputEntry): ReportView {
  return {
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
}

/** The run as a verified publication whose published lead is the entry's first bottom-line paragraph. */
function published(base: PublishedRun, lead: OutputEntry, heading = "Bottom line"): PublishedRun {
  const block = lead.sections
    .find((section) => section.heading === heading)
    ?.blocks.find((item) => item.type === "text");
  if (block?.type !== "text") throw new Error("fixture");
  return {
    ...base,
    publicationVerified: true,
    lead: {
      module: lead.output.module,
      output: lead.output.id,
      sha256: lead.output.sha256,
      line: block.line,
      text: block.text,
    },
  };
}

const credit = () =>
  entry(
    "CP-2",
    [
      text("Bottom line", "Gross leverage rose to 6.53x despite stronger earnings."),
      text(
        "Key findings",
        "Distributions exceed free cash flow.",
        "The view follows annual_report.pdf.",
      ),
      text("Contrary evidence and what would change the view", "Cash generation improved."),
    ],
    { value: 53, band: "Low" },
  );

const committee = () =>
  entry(
    "CP-6",
    [
      text("Bottom line", "Gross leverage rose to 6.53x despite stronger earnings."),
      text(
        "Key findings",
        "Distributions exceed free cash flow.",
        "The view follows annual_report.pdf.",
      ),
      text("Contrary evidence and what would change the view", "Cash generation improved."),
      text("Decision", "Final Action Bias: Watchlist. The secured layer is watched."),
    ],
    { value: 53, band: "Low" },
  );

it("draws the call: the published credit view, the decisions not shown, confidence, clearance and the changes sentence", () => {
  const lead = credit();
  const decision = committee();
  const validation = entry("CP-5", [text("Bottom line", "Pass with Remediation.")]);
  const selection = entry("CP-3", [text("Bottom line", "Requires more work.")], {
    value: 56,
    band: "Low",
  });
  const ran = (id: string) => ({ outputs: [`${id}-1`], default: `${id}-1` });
  const ranAll = published(
    {
      ...run,
      modules: {
        "CP-2": ran("CP-2"),
        "CP-3": ran("CP-3"),
        "CP-5": ran("CP-5"),
        "CP-6": ran("CP-6"),
      },
    },
    lead,
  );
  render(
    <CallRow
      snapshot={snapshot}
      run={ranAll}
      view={view([lead, decision, validation, selection], lead)}
    />,
  );
  const call = screen.getByRole("region", { name: "The call" });
  expect(
    within(call).getByRole("heading", { name: "The call · Fundamental credit" }),
  ).toBeVisible();
  // docs/rulings/2026-12-01-lead-less-prose.md: the call is always open.
  expect(
    within(call).getByText("Gross leverage rose to 6.53x despite stronger earnings."),
  ).toBeVisible();
  // No decision is drawn: no run records a clearance for one, so each says why.
  expect(screen.queryByText(/Watchlist|Requires more work|Pass with Remediation/)).toBeNull();
  const decisions = within(call).getByLabelText("Decisions");
  expect(within(decisions).getByText("Committee action and size")).toBeVisible();
  expect(within(decisions).getByText("Instrument preference")).toBeVisible();
  expect(
    within(decisions).getAllByText("Bottom line not shown on Overview — no clearance recorded."),
  ).toHaveLength(2);
  expect(within(decisions).getByRole("link", { name: "Open Committee decision" })).toHaveAttribute(
    "href",
    "#modules/CP-6",
  );
  expect(within(decisions).getByRole("link", { name: "Open Security selection" })).toHaveAttribute(
    "href",
    "#modules/CP-3",
  );
  expect(within(call).getByText("4 · all delivered")).toBeVisible();
  const confidence = screen.getByRole("region", { name: "Confidence" });
  // G-9: the score is the ring's figure (role meter), the module name its caption.
  expect(within(confidence).getByRole("meter")).toHaveAttribute("aria-valuenow", "53");
  expect(within(confidence).getByText("53")).toBeVisible();
  expect(within(confidence).getByText("Low").className).not.toMatch(
    /warning|success|error|better-mark|worse-mark|scale-better|scale-worse/,
  );
  expect(within(confidence).getByText("Fundamental credit")).toBeInTheDocument();
  expect(within(confidence).getByText("Security selection 56 · Low")).toBeInTheDocument();
  expect(screen.getByText("Scope & history")).toBeVisible();
  const clearance = screen.getByRole("region", { name: "Evidence clearance" });
  expect(
    within(clearance).getByText("Bottom line held on module page — no clearance recorded."),
  ).toBeVisible();
  expect(within(clearance).getByRole("link", { name: "Open Evidence validation" })).toHaveAttribute(
    "href",
    "#modules/CP-5",
  );
  expect(
    within(screen.getByRole("region", { name: "Since the earlier run" })).getByText(
      "No earlier run to compare.",
    ),
  ).toBeVisible();
});

it("draws each missing part of the call as a gap, with no score or stance invented", () => {
  render(<CallRow snapshot={snapshot} run={{ ...run, changes: null }} view={view([])} />);
  expect(
    screen.getByText(
      "A verified credit view is unavailable for this run. Each module's findings are under Modules.",
    ),
  ).toBeVisible();
  expect(screen.getByText("No confidence score was recorded for this credit view.")).toBeVisible();
  expect(screen.getByText("Evidence validation is not part of this run.")).toBeVisible();
  expect(
    screen.getByText("No comparison with an earlier run is shown for this run."),
  ).toBeVisible();
  expect(screen.queryByText("Watchlist")).toBeNull();
  expect(screen.queryByText(/^\d+$/)).toBeNull();
});

it("draws the published credit view and no stance", () => {
  const lead = entry("CP-2", [text("Bottom line", "Credit is stable.")]);
  render(<CallRow snapshot={snapshot} run={published(run, lead)} view={view([lead], lead)} />);
  expect(screen.getByText("Credit is stable.")).toBeVisible();
  expect(screen.queryByText(/Watchlist|Avoid|Starter Position|Requires More Work/)).toBeNull();
});

it("draws no credit view the publication does not name, even from the lead module", () => {
  const lead = entry("CP-2", [text("Bottom line", "Credit is stable.")]);
  render(<CallRow snapshot={snapshot} run={run} view={view([lead], lead)} />);
  expect(screen.queryByText("Credit is stable.")).toBeNull();
  expect(screen.getByText(/A verified credit view is unavailable for this run/)).toBeVisible();
});

it("starts the call at the published paragraph and names the passage it is from", () => {
  const lead = entry("CP-2", [text("Credit view", "Leverage is the risk.", "Cover holds.")]);
  render(
    <CallRow
      snapshot={snapshot}
      run={published(run, lead, "Credit view")}
      view={view([lead], lead)}
    />,
  );
  const call = screen.getByRole("region", { name: "The call" });
  expect(within(call).getByText("Credit view")).toBeVisible();
  expect(within(call).getByText("Leverage is the risk.")).toBeVisible();
});

it("keeps one source per finding and links paragraphs that cite a source", () => {
  const lead = committee();
  render(<JudgementRow snapshot={snapshot} run={run} view={view([lead], lead)} />);
  const findings = within(screen.getByRole("region", { name: "Key findings" }));
  expect(findings.getAllByRole("listitem")).toHaveLength(2);
  expect(findings.getByText("Distributions exceed free cash flow.")).toBeVisible();
  expect(findings.queryByText(/annual_report\.pdf/)).toBeNull();
  expect(findings.getByRole("link", { name: "Read this passage in Evidence" })).toBeVisible();
});

it("keeps all three reading slots when the run has no verified credit view", () => {
  render(<JudgementRow snapshot={snapshot} run={run} view={view([])} />);
  for (const name of ["Key findings", "Against the view", "What would change it"]) {
    const slot = within(screen.getByRole("region", { name }));
    expect(slot.getByText("A verified credit view is unavailable for this run.")).toBeVisible();
  }
});

it("keeps a combined legacy passage intact and assigns explicitly labelled triggers to their own slot", () => {
  const lead = entry("CP-2", [
    text(
      "Contrary evidence and what would change the view",
      "Cash generation improved.",
      "A refinancing of the 2028 notes would soften the view.",
      "Lead: Lower leverage would support an upgrade\n**Upgrade triggers:** debt repayment in the coming year.",
    ),
  ]);
  render(<JudgementRow snapshot={snapshot} run={run} view={view([lead], lead)} />);
  const against = within(screen.getByRole("region", { name: "Against the view" }));
  expect(against.getByText("Cash generation improved.")).toBeVisible();
  expect(against.getByText("A refinancing of the 2028 notes would soften the view.")).toBeVisible();
  expect(against.getAllByRole("link", { name: /^Source for / })).toHaveLength(2);
  const triggers = within(screen.getByRole("region", { name: "What would change it" }));
  expect(triggers.getByText("Lower leverage would support an upgrade")).toBeVisible();
  expect(triggers.getByText("Upgrade triggers:")).toBeVisible();
  expect(triggers.getByText("debt repayment in the coming year.")).toBeVisible();
  expect(triggers.getByRole("link", { name: "Source for What would change it 1" })).toBeVisible();
});

it("opens the authored bottom line openly with its original paragraph under the lead without clamping", () => {
  const longBody =
    "Operating cash flow covers cash interest across every quarter, supported by stable working capital discipline and recurring aftermarket services revenue across North America and Europe throughout the cycle.";
  const lead = entry("CP-2", [
    text("Bottom line", `Lead: Debt service remains covered\n${longBody}`),
  ]);
  render(<CallRow snapshot={snapshot} run={published(run, lead)} view={view([lead], lead)} />);
  const call = within(screen.getByRole("region", { name: "The call" }));
  const headline = call.getByText("Debt service remains covered");
  const body = call.getByText(longBody);
  expect(headline).toBeVisible();
  expect(body).toBeVisible();
  expect(headline.closest("details")).toBeNull();
  expect(body.closest("details")).toBeNull();
  expect(call.queryByRole("button", { name: "More" })).toBeNull();
});

it("splits opening bold claims in the call and clamps long continuation paragraphs at 3 lines", () => {
  const longContinuation =
    "Capital spending moderated materially relative to the prior peak while working capital inflows offset seasonal inventory builds across industrial divisions, regional distribution hubs, and aftermarket service centers worldwide.";
  const lead = entry("CP-2", [
    text(
      "Bottom line",
      "**Leverage declined:** Net leverage eased to 2.90x on cash generation.",
      longContinuation,
    ),
  ]);
  render(<CallRow snapshot={snapshot} run={published(run, lead)} view={view([lead], lead)} />);
  const call = within(screen.getByRole("region", { name: "The call" }));
  expect(call.getByText("Leverage declined:")).toBeVisible();
  expect(call.getByText("Net leverage eased to 2.90x on cash generation.")).toBeVisible();
  expect(call.getByText(longContinuation)).toHaveClass("line-clamp-3");
  expect(call.getByRole("button", { name: "More" })).toHaveAttribute("aria-expanded", "false");
});

function compared(currentBias: string | null, priorBias: string | null, bottom: string) {
  const prior = { ...run, folder: "run-0", asOf: "2024-03-31", issuerKey: "nb" } as PublishedRun;
  const current = {
    ...run,
    issuerKey: "nb",
    pathway: "full",
    changes: {
      pack: {
        prior: { run: "run-0", as_of: "2024-03-31", pathway: "full" },
        current: { as_of: "2025-03-31", pathway: "full" },
      },
    },
  } as unknown as PublishedRun;
  prior.pathway = "full";
  prior.modules = priorBias ? { "CP-6": { outputs: ["run-0/cp6"], default: "run-0/cp6" } } : {};
  const snap = {
    catalogue: { real: [] },
    workspace: {
      runs: { k0: prior, k1: current },
      outputs: {
        "run-0/cp6": {
          id: "run-0/cp6",
          run: "k0",
          module: "CP-6",
          sha256: "p".repeat(64),
          label: "CP-6",
          href: "",
        },
      },
      handoffs: {
        ["p".repeat(64)]: [
          {
            heading: "Decision",
            level: 3,
            line: 2,
            blocks: [
              {
                type: "text",
                line: 3,
                end: 3,
                text: `Final Action Bias: ${String(priorBias)}. R.`,
              },
            ],
          },
        ],
      },
      models: [],
    },
    chips: {},
  } as unknown as Snapshot;
  const lead = entry(
    "CP-6",
    currentBias ? [text("Decision", `Final Action Bias: ${currentBias}. Watched.`)] : [],
  );
  const changes = entry("CP-8", [text("Bottom line", bottom)]);
  return { snap, current, lead, changes };
}

it("draws no changes sentence and no stance move, only the way to Changes", () => {
  const { snap, current, lead, changes } = compared(
    "Watchlist",
    "Requires More Work",
    "About the same: the credit picture has not changed.",
  );
  render(<CallRow snapshot={snap} run={current} view={view([lead, changes], lead)} />);
  const tile = screen.getByRole("region", { name: "Since the earlier run" });
  expect(within(tile).queryByText(/Watchlist|Requires More Work|stance/i)).toBeNull();
  expect(within(tile).queryByText(/About the same/)).toBeNull();
  expect(
    within(tile).getByText("A comparison with the earlier run is on the Changes page."),
  ).toBeVisible();
});

it("gives the reason in place when the comparison does not stand", () => {
  const mismatched = {
    ...run,
    changes: {
      pack: null,
      problem: "The comparison does not match the listed issuer, dates and pathway.",
    },
  } as unknown as PublishedRun;
  render(<CallRow snapshot={snapshot} run={mismatched} view={view([])} />);
  const tile = screen.getByRole("region", { name: "Since the earlier run" });
  expect(
    within(tile).getByText("The comparison does not match the listed issuer, dates and pathway."),
  ).toBeVisible();
});

it("heads the confidence, clearance and since-earlier tiles with real headings", () => {
  const lead = committee();
  render(<CallRow snapshot={snapshot} run={run} view={view([lead], lead)} />);
  for (const name of ["Confidence", "Evidence clearance", "Since the earlier run"])
    expect(
      within(screen.getByRole("region", { name })).getByRole("heading", { level: 3, name }),
    ).toBeVisible();
});
