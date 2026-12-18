import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { Modules } from "../Modules";
import { PortfolioBasisProvider } from "../PortfolioBasis";
import { PublishedTraceProvider } from "../PublishedTrace";
import { fixtureEntry, sectionsOf } from "./markdown.fixture";
import { regionNamed } from "../regionQueries";

const FIXTURE = (name: string) => path.resolve(import.meta.dirname, "fixtures", name);
const REPLAY = "cp6_tdg_replay.md";
const REPLAY_HASH = "b65c44d777826bcc5384729986c7f13fdf4107b453ae3d721c4fc87ce275f22d";
const SYNTHETIC = "cp6_northbridge_saved.md";
const SYNTHETIC_HASH = "93be9ec7a6d8c6d00364da2849331f166ac5883a7607dcdd6b1a22d02c1a71e2";

function replay() {
  const entry = fixtureEntry("CP-6", FIXTURE(REPLAY), {
    sha256: REPLAY_HASH,
    chartGaps: [
      {
        title: "Portfolio limits",
        table: 120,
        gap: "fund mandate and limits absent; holdings absent; no proposal evaluated; fund limits absent",
      },
    ],
    events: [
      {
        lane: "Decision and watch",
        table: 128,
        gap: "no sourced decision or assigned review date; no dated decision publication; no unique dated decision event; no dated decision event; no dated decision source; no dated decision event; issuer financing and maturity events remain in their originating analyses",
      },
    ],
  });
  // The production parser starts a new block at each list item, even without a blank line.
  for (const section of entry.sections) {
    section.blocks = section.blocks.flatMap((block): typeof section.blocks => {
      if (block.type !== "text" || !block.text.startsWith("- ")) return [block];
      let line = block.line;
      return block.text.split(/\n(?=- )/).map((text) => {
        const end = line + text.split("\n").length - 1;
        const item = { ...block, text, line, end };
        line = end + 1;
        return item;
      });
    });
  }
  return entry;
}
const synthetic = () =>
  fixtureEntry("CP-6", FIXTURE(SYNTHETIC), {
    sha256: SYNTHETIC_HASH,
    charts: [
      {
        title: "Portfolio limits",
        table: 51,
        kind: "limits",
        label: 0,
        current: 1,
        proposed: 2,
        limit: 3,
        unit: "% NAV",
        columns: [1, 2, 3],
      },
    ],
    events: [{ lane: "Decision and watch", table: 58 }],
  });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderPage(entry: OutputEntry, asOf = "2024-09-30", enablePortfolioBasis = false) {
  const snapshot = { chips: {} } as Snapshot;
  const run = { folder: "run", asOf } as PublishedRun;
  const view: ReportView = {
    entries: [entry],
    modules: [{ id: "CP-6", name: "Committee decision", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  };
  const page = (
    <PublishedTraceProvider
      snapshot={snapshot}
      folder={run.folder}
      entries={view.entries}
      route="modules"
    >
      <Modules snapshot={snapshot} view={view} run={run} module="CP-6" />
    </PublishedTraceProvider>
  );
  return render(
    enablePortfolioBasis ? (
      <PortfolioBasisProvider folder={run.folder} enabled>
        {page}
      </PortfolioBasisProvider>
    ) : (
      page
    ),
  );
}

const region = (name: string) => within(regionNamed(name)); // G-6
const navLabels = () =>
  within(screen.getByRole("list", { name: "On this page" }))
    .getAllByRole("button")
    .map((button) => button.textContent.trim());

const ORDER = [
  "Bottom line",
  "Key findings",
  "Counter-case",
  "Committee stance",
  "Challenged points",
  "Portfolio limits",
  "Decision and watch",
  "Commentary",
  "Records",
];

const evidenceLink = (hash: string, line: number) =>
  `/report/run#evidence/fixture%2FCP-6~${hash}-${String(line)}`;

function inspect(button: HTMLElement) {
  act(() => {
    button.focus();
  });
  expect(button).toHaveFocus();
  fireEvent.click(button);
  return within(screen.getByRole("dialog"));
}

async function closePane() {
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }));
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
}

it.each([
  [REPLAY, REPLAY_HASH, "TransDigm Group Incorporated as of 2024-09-30."],
  [SYNTHETIC, SYNTHETIC_HASH, "Northbridge Synthetic Group as of 2025-03-31."],
])("retains the exact independently identified handoff %s", (fixture, expected, scope) => {
  const bytes = readFileSync(FIXTURE(fixture));
  expect(createHash("sha256").update(bytes).digest("hex")).toBe(expected);
  expect(bytes.toString("utf8")).toContain(scope);
});

it("labels each narrative section after Key findings with a visible subheading in written order", () => {
  renderPage(replay());
  const findings = region("Findings");
  const commentary = region("Analytical commentary");
  const drawn = [
    findings.getByRole("heading", { name: "Contrary evidence and what would change the view" }),
    ...["Portfolio posture", "Committee challenge", "Decision and greatest uncertainty"].map(
      (name) => commentary.getByRole("heading", { level: 4, name }),
    ),
  ];
  for (const [at, heading] of drawn.entries()) {
    expect(heading).toBeVisible();
    expect(heading.closest("summary")).toBeNull();
    const next = drawn[at + 1];
    if (next) {
      expect(heading.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
  }
});

it("keeps action, sizing and the evidence-validation objection distinct in the TransDigm retrospective replay", async () => {
  renderPage(replay());
  expect(navLabels()).toEqual(ORDER);
  expect(screen.getByText(/TransDigm merits continued credit monitoring/)).toBeVisible();
  const stance = region("Committee stance");
  expect(stance.getByText("Requires More Work", { selector: "[data-action-bias]" })).toBeVisible();
  const stanceButton = stance.getByRole("button", { name: /sources.*gap/i });
  const pane = inspect(stanceButton);
  expect(
    pane.getByText(/Final Action Bias: Requires More Work.*implies no investment approval/),
  ).toBeVisible();
  expect(pane.getByText("The module states no confidence.")).toBeVisible();
  expect(pane.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    evidenceLink(REPLAY_HASH, 94),
  );
  await closePane();
  await waitFor(() => {
    expect(stanceButton).toHaveFocus();
  });
  // G-8: the limitations are read in the header's source icon, not in a button on the page.
  const limitations = inspect(
    within(screen.getByRole("region", { name: "Committee decision" })) // G-6
      .getByRole("button", { name: /^Sources · \d+ gaps?$/ }),
  );
  // G-8: the four limitations are listed in the pane, each word for word.
  for (const text of [
    "This debate can challenge the thesis but cannot authorize investment approval while Evidence validation's legal objection remains open. Omitting the challenged conclusions from this assessment contains their influence; it does not reverse the outstanding committee-use restriction.",
    "The Chair cannot promote the Bull's demonstrated payment capacity into a higher-conviction investment action without matched compensation and loss protection. Consequently, the debate winner remains Neither wins overall despite the stronger narrow cash-service case.",
    "The portfolio debate cannot distinguish initiation, maintaining an existing position or resizing because fund-specific eligibility, holdings and risk capacity were not supplied. Requires More Work therefore expresses an implementation barrier, not a numerical allocation or a proven mandate breach.",
    "The Bear's operating shock and the Bull's annual liquidity bridge are different analytical cases. Their cash results are not combined into a newly asserted stressed runway, so the debate establishes a causal refinancing vulnerability rather than a dated liquidity-failure forecast.",
  ])
    expect(limitations.getByText(text)).toBeVisible();
  await closePane();

  const findings = region("Findings");
  const commentary = region("Analytical commentary");
  // C-S2-I3: lead-less sections are drawn openly; no summary to open and no <details> around their headings.
  expect(
    findings.queryByText("Contrary evidence and what would change the view", {
      selector: "summary",
    }),
  ).toBeNull(); // C-S2-I3
  expect(
    findings.getByText("Contrary evidence and what would change the view").closest("details"),
  ).toBeNull(); // C-S2-I3
  for (const heading of ["Portfolio posture", "Decision and greatest uncertainty"]) {
    expect(commentary.queryByText(heading, { selector: "summary" })).toBeNull(); // C-S2-I3
    expect(commentary.getByText(heading).closest("details")).toBeNull(); // C-S2-I3
  }
  const posture = within(commentary.getByRole("region", { name: "Portfolio posture" }));
  expect(posture.getByText("Final Sizing Posture: Requires More Work.")).toBeVisible();
  expect(
    posture.getByText(/no supported inclusion, resizing or maintenance instruction/),
  ).toBeVisible();
  expect(
    posture.getByText("Final Sizing Posture: Requires More Work.").closest("details"),
  ).toBeNull(); // C-S2-I3
  expect(
    commentary.getByText(
      /neither Starter Position nor Core Hold survives challenge.*No existing holding is presumed/,
    ),
  ).toBeVisible();
  const decision = within(
    commentary.getByRole("region", { name: "Decision and greatest uncertainty" }),
  );
  fireEvent.click(decision.getByRole("button", { name: "Read all 3 paragraphs" }));
  expect(
    decision.getByText(
      /A positive answer could support reconsidering Starter Position, subject to approval and portfolio conditions/,
    ),
  ).toBeVisible();
  expect(findings.getAllByText(/outstanding approval objection/)[0]).toBeVisible();
  expect(findings.queryByText(/Resolution matrix|T6A\.7|CP-6-GAP/)).toBeNull();
  expect(commentary.queryByText(/Resolution matrix|T6A\.7|CP-6-GAP/)).toBeNull();

  const limits = inspect(region("Portfolio limits").getByRole("button", { name: /sources.*gap/i }));
  expect(limits.getByText("Not supplied: fund mandate and limits absent")).toBeVisible();
  expect(limits.getByText("Not supplied: holdings absent")).toBeVisible();
  expect(limits.getByText("Not supplied: no proposal evaluated")).toBeVisible();
  expect(limits.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    evidenceLink(REPLAY_HASH, 122),
  );
  await closePane();
  expect(screen.queryByRole("img", { name: /current exposure .* against a limit/ })).toBeNull();
});

it("traces the retrospective replay's challenge and watch rows, with other registers in Records", async () => {
  renderPage(replay());
  const challenged = region("Challenged points");
  expect(challenged.queryByRole("table")).toBeNull();
  const bearRow = challenged.getByRole("heading", { name: "B1 Cash conversion" }).closest("li");
  if (!bearRow) throw new Error("Expected a readable card for the B1 challenged point");
  expect(within(bearRow).getByText("What Would Prove Bear Wrong")).toBeVisible();
  const pane = inspect(
    within(bearRow).getByRole("button", { name: "Show sources for B1 Cash conversion" }),
  );
  expect(
    pane.getByText(
      /scheduled interest USD 1,524 million exceeds historical paid USD 1,158 million/,
    ),
  ).toBeVisible();
  expect(pane.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    evidenceLink(REPLAY_HASH, 174),
  );
  await closePane();

  const watch = region("Decision and watch");
  expect(watch.getByText(/no sourced decision or assigned review date/i)).toBeVisible();
  expect(watch.queryByText("2027")).toBeNull();
  const watchGap = inspect(
    watch.getByRole("button", { name: "Show sources for Decision and watch" }),
  );
  expect(watchGap.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    evidenceLink(REPLAY_HASH, 130),
  );
  expect(watchGap.getByText("Not supplied: no unique dated decision event")).toBeVisible();
  await closePane();
  const undated = region("Undated decision watchlist");
  expect(undated.getAllByText("Ordinary financing weakens")[0]).toBeVisible();

  const records = region("Statements and records");
  fireEvent.click(records.getByRole("button", { name: "Show records" }));
  expect(records.getByRole("heading", { name: "Decision metrics" })).toBeVisible();
  for (const [title, line] of [
    ["Resolution matrix", 203],
    ["Portfolio gaps ledger", 291],
    ["Gaps", 377],
  ] as const) {
    expect(records.getByRole("link", { name: title })).toHaveAttribute(
      "href",
      evidenceLink(REPLAY_HASH, line),
    );
  }
  fireEvent.click(records.getByRole("button", { name: /Registers/ }));
  for (const register of [
    "Compliance cross-examination",
    "CIO evidence weighting",
    "Allocation resolution",
  ]) {
    expect(records.getByRole("button", { name: new RegExp(register, "i") })).toBeVisible();
  }
});

it("keeps the Northbridge synthetic handoff thin despite its sizing posture and dated events", async () => {
  renderPage(synthetic(), "2025-03-31");
  // G-5: an unfilled slot has no navigator entry (its gap is counted on the source icon).
  expect(navLabels()).toEqual([
    "Bottom line",
    "Key findings",
    "Counter-case",
    "Challenged points",
    "Portfolio limits",
    "Decision and watch",
    "Commentary",
    "Records",
  ]); // G-5
  expect(screen.getByText("The synthetic issuer shows one observed item.")).toBeVisible();
  // G-6: the thin handoff fills no stance, so no stance card is drawn.
  expect(screen.queryByRole("region", { name: "Committee stance" })).toBeNull(); // G-6
  const challenge = inspect(
    region("Challenged points").getByRole("button", { name: /sources.*gap/i }),
  );
  expect(challenge.getByText("Not supplied: nothing to report")).toBeVisible();
  expect(challenge.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    evidenceLink(SYNTHETIC_HASH, 93),
  );
  await closePane();
  expect(
    region("Portfolio limits").getByText(/could not be checked against the mandate/),
  ).toBeVisible();
  expect(
    region("Decision and watch").getByText("Synthetic note", { selector: "li span" }),
  ).toBeVisible();
  expect(screen.queryByRole("img", { name: /current exposure .* against a limit/ })).toBeNull();
});

it("draws attested synthetic portfolio limits on Modules with the chart's own source table", async () => {
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      Response.json({
        basis: {
          folder: "run",
          output: "fixture/CP-6",
          sha256: SYNTHETIC_HASH,
          asOf: "2025-03-31",
          tableLines: [51],
        },
      }),
    ),
  );
  renderPage(synthetic(), "2025-03-31", true);
  const limits = region("Portfolio limits");
  expect(
    await limits.findByRole("img", {
      name: "Max single issuer exposure: current exposure 2.37% against a limit of 2.50%.",
    }),
  ).toBeVisible();
  const pane = inspect(limits.getByRole("button", { name: "Show sources for Portfolio limits" }));
  expect(pane.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    evidenceLink(SYNTHETIC_HASH, 51),
  );
  expect(pane.getByText("2.40")).toBeInTheDocument();
});

it("withholds the portfolio chart if the attestation is for a different handoff revision", async () => {
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      Response.json({
        basis: {
          folder: "run",
          output: "fixture/CP-6",
          sha256: REPLAY_HASH,
          asOf: "2025-03-31",
          tableLines: [51],
        },
      }),
    ),
  );
  renderPage(synthetic(), "2025-03-31", true);
  const limits = region("Portfolio limits");
  expect(await limits.findByText(/could not be checked against the mandate/)).toBeVisible();
  expect(limits.queryByRole("img", { name: /current exposure .* against a limit/ })).toBeNull();
});
it("keeps section order and withholds ambiguous cross-examination registers", () => {
  const entry = synthetic();
  entry.sections = sectionsOf(`## Findings
### Bottom line
The conclusion is limited.

### First register
| CP-2 row | Counter-case | Evidence for | Evidence against | What would change the view |
| --- | --- | --- | --- | --- |
| First | First response | First basis | First contrary evidence | First condition |

### Second register
| CP-2 row | Counter-case | Evidence for | Evidence against | What would change the view |
| --- | --- | --- | --- | --- |
| Second | Second response | Second basis | Second contrary evidence | Second condition |
`);
  renderPage(entry);
  expect(navLabels()).toEqual(["Bottom line", "Challenged points", "Records"]); // G-5
  expect(region("Challenged points").queryByText(/First response|Second response/)).toBeNull();
});

it("uses the authored gap and row trace for a lowercase challenge placeholder header", () => {
  const entry = synthetic();
  const register = entry.sections.find(({ line }) => line === 89);
  const placeholder = register?.blocks.find((block) => block.type === "table");
  if (!placeholder) throw new Error("Expected the Northbridge challenge placeholder");
  placeholder.headers[1] = "value";
  renderPage(entry, "2025-03-31");

  const challenge = inspect(
    region("Challenged points").getByRole("button", { name: /sources.*gap/i }),
  );
  expect(challenge.getByText("Not supplied: nothing to report")).toBeVisible();
  expect(challenge.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    evidenceLink(SYNTHETIC_HASH, 93),
  );
});

it.each([
  ["Chart data: Portfolio limits", "Portfolio limits", "no fund mandate was supplied"],
  ["Events: Decision and watch", "Decision and watch", "no sourced review date was assigned"],
])(
  "displays an authored prose-only gap under %s and traces the exact paragraph",
  (heading, title, reason) => {
    const entry = synthetic();
    entry.output.charts = [];
    entry.output.events = [];
    entry.sections = sectionsOf(`## Findings
### Bottom line
The conclusion is limited.

### ${heading}
Not supplied: ${reason}
Basis: annual.txt, page 2
`);
    renderPage(entry);
    const slot = region(title);
    expect(slot.getByText(`Not supplied: ${reason}`)).toBeVisible();
    const pane = inspect(slot.getByRole("button", { name: `Show sources for ${title}` }));
    expect(pane.getByText(`Not supplied: ${reason}`)).toBeVisible();
    expect(pane.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
      "href",
      evidenceLink(SYNTHETIC_HASH, 6),
    );
  },
);

it("U16-07 expands exact long challenge passages once and keeps the row source", async () => {
  // TransDigm FY2024 replay, B1. The original words exercise the current typed ledger shape.
  const evidenceFor =
    "FY2024 CFO USD 2,045 million less capex USD 165 million supports FCF USD 1,880 million; organic sales growth 16.2%";
  const challenge =
    "FY2024 acquisitions plus dividends paid USD 4,385 million exceeded FCF USD 1,880 million; scheduled interest USD 1,524 million exceeds historical paid USD 1,158 million";
  const markdown = `## Findings

### T6A.4 Bear cross-examination

| Item | CP-2 row | Counter-case | Evidence for | Evidence against | What would change the view | Basis |
| --- | --- | --- | --- | --- | --- | --- |
| r1 | B1 Cash conversion | – | ${evidenceFor} | ${challenge} | Retained cash and lower debt through a period of earnings pressure, without offsetting distribution borrowing | Financial foundation (CP-1) |
`;
  const hash = createHash("sha256").update(markdown).digest("hex");
  renderPage({
    output: { module: "CP-6", id: "fixture/CP-6", sha256: hash, href: "CP-6.md", label: "CP-6" },
    sections: sectionsOf(markdown),
    selected: true,
  });
  const row = region("Challenged points").getByRole("listitem");
  for (const [key, words] of [
    ["for", evidenceFor],
    ["against", challenge],
  ] as const) {
    const cell = row.querySelector(`[data-cell="${key}"]`);
    if (!cell) throw new Error(`Missing evidence ${key} the challenged point`);
    const content = within(cell as HTMLElement);
    const toggle = content.getByRole("button", { name: /^(?:Show )?More$/iu });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(content.getAllByText(words, { exact: true })[0]).toBeVisible();
    act(() => {
      toggle.focus();
    });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(toggle).toHaveFocus();
    expect.soft(content.getAllByText(words, { exact: true })).toHaveLength(1);
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  }
  const pane = inspect(
    within(row).getByRole("button", { name: "Show sources for B1 Cash conversion" }),
  );
  expect(pane.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    evidenceLink(hash, 7),
  );
  expect(screen.getByRole("dialog")).toHaveTextContent(challenge);
  await closePane();
});
