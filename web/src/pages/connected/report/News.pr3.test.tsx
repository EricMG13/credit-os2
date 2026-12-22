import { cleanup, render, screen, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import type { Block, NewsPackEvidence, PublishedRun, Section, Snapshot } from "../publishedReport";
import { buildReportView } from "../reportView";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { sectionsOf } from "./leads/markdown.fixture";
import { ReportNews } from "./News";
import { PublishedTraceProvider } from "./PublishedTrace";

const textBlock = (line: number, text: string): Block => ({ type: "text", line, end: line, text });
const tableBlock = (line: number, headers: string[], rows: string[][]): Block => ({
  type: "table",
  line,
  headers,
  rows: rows.map((cells, idx) => ({ line: line + 1 + idx, cells })),
});
const sec = (heading: string, level: number, line: number, blocks: Block[] = []): Section => ({
  heading,
  level,
  line,
  blocks,
});

function buildNewsFixture({
  newsPack = {
    windowLabel: "Trailing 1Y",
    windowFrom: "2025-12-08",
    windowTo: "2026-12-08",
    asOf: "2026-12-08",
    lookbackPreset: "1Y",
    links: {},
  },
  coverageRows = [["Public web news", "Searched", "2", "Covered (2025-12-08 to 2026-12-08)"]],
  catalystRows = [
    ["2026-12-20", "day", "2026-12-08", "Refinancing milestone", "Scheduled", "Source A", ""],
  ],
  keyFindings = ["1. Refinancing eased near-term liquidity."],
  limitations = ["Coverage was limited to disclosed filings."],
  requestText,
  sectionsOverride,
}: {
  newsPack?: NewsPackEvidence | null;
  coverageRows?: string[][];
  catalystRows?: string[][];
  keyFindings?: string[];
  limitations?: string[];
  requestText?: string;
  sectionsOverride?: Section[];
} = {}) {
  const sections: Section[] = sectionsOverride ?? [
    ...(requestText ? [sec("Request", 2, 1, [textBlock(2, requestText)])] : []),
    sec("Findings", 2, 5),
    sec("Bottom line", 3, 6, [textBlock(7, "Liquidity improved after refinancing.")]),
    sec(
      "Key findings",
      3,
      9,
      keyFindings.map((text, idx) => textBlock(10 + idx, text)),
    ),
    sec("Contrary evidence and what would change the view", 3, 20, [
      textBlock(21, "Higher rates would raise interest expense."),
    ]),
    sec(
      "Limitations",
      3,
      23,
      limitations.map((text, idx) => textBlock(24 + idx, text)),
    ),
    sec("Credit event timeline", 3, 30, [
      tableBlock(
        31,
        ["Date", "Pillar", "Event", "Direction", "Corroboration", "Source", "Notes"],
        [
          [
            "2026-12-01",
            "Financing",
            "Closed revolver extension",
            "Positive",
            "Filing",
            "10-Q",
            "",
          ],
        ],
      ),
    ]),
    sec("Events: Issuer news catalysts", 3, 40, [tableBlock(41, EVENT_HEADERS, catalystRows)]),
    sec("Source coverage and gaps", 3, 50, [
      tableBlock(51, ["Lane", "Status", "Admitted", "Notes"], coverageRows),
    ]),
  ];

  const outputId = "allison/CP-NEWS.md";
  const output = {
    id: outputId,
    module: "CP-NEWS",
    label: "Issuer news",
    href: "handoffs/CP-NEWS.md",
    sha256: "9".repeat(64),
  };
  const run: PublishedRun = {
    folder: "alsn-2026",
    issuer: "Allison Transmission",
    title: "Credit assessment",
    period: "FY2026",
    asOf: "2026-12-08",
    pathway: "full",
    modules: { "CP-NEWS": { outputs: [outputId], default: outputId } },
    evidence: {
      newsPack,
      sources: [],
      unused: [],
      unrecorded: [],
      noSourcesModules: [],
      handoffs: [{ module: "CP-NEWS", name: "CP-NEWS.md", href: "handoffs/CP-NEWS.md" }],
      zip: null,
      downloads: [],
      record: { hashes: [], instructions: [], calls: [], cap: null },
    },
  };
  const snapshot: Snapshot = {
    catalogue: { real: [] },
    workspace: {
      runs: { [run.folder]: run },
      outputs: { [outputId]: output },
      handoffs: { [output.sha256]: sections },
      models: [],
    },
    chips: {},
  };
  const view = buildReportView(snapshot, run.folder, run);
  return { snapshot, run, view };
}

afterEach(() => {
  cleanup();
});

describe("News PR 3 fixes (P0, W-02, N-02, D-03)", () => {
  it("P0: enforces min-w-0 and wrap-anywhere inside Forward catalysts and StatedGaps so long tokens cannot spill into Limitations", () => {
    const longEvent = "RefinancingConsentSolicitationAndTermLoanExtension_WithoutSpaces_2026_2031";
    const longGap = "GapForUnbrokenObligorSubsidiaryIdentifier_2026_CheckInEvidence";
    const { run, view } = buildNewsFixture({
      catalystRows: [
        ["2026-12-20", "day", "2026-12-08", longEvent, "Scheduled", "Filing", ""],
        ["", "", "", `Not supplied: ${longGap}`, "", "", ""],
      ],
    });

    render(<ReportNews run={run} view={view} />);

    const catalystsRegion = document.body.querySelector<HTMLElement>(
      '[aria-label="Forward catalysts"]',
    );
    expect(catalystsRegion).not.toBeNull();
    const gridWrapper = catalystsRegion?.querySelector<HTMLElement>(".grid.gap-3");
    expect(gridWrapper).not.toBeNull();
    expect(gridWrapper).toHaveClass("min-w-0");

    const eventNode = within(catalystsRegion as HTMLElement).getByText(longEvent);
    expect(eventNode).toHaveClass("min-w-0", "wrap-anywhere");

    const gapNode = within(catalystsRegion as HTMLElement).getByText(`Not supplied: ${longGap}`);
    expect(gapNode).toHaveClass("min-w-0", "wrap-anywhere");
    expect(gapNode.parentElement).toHaveClass("min-w-0");
    expect(gapNode.parentElement).not.toHaveClass("inline-flex");
  });

  it("W-02 (D-1): formats raw ISO date spans and dates through periodLabel across headings, coverage, and prose", () => {
    const { run, view } = buildNewsFixture({
      newsPack: {
        windowLabel: "2025-12-08 to 2026-12-08",
        windowFrom: "2025-12-08",
        windowTo: "2026-12-08",
        asOf: "2026-12-08",
        lookbackPreset: "custom",
        links: {},
      },
      coverageRows: [
        [
          "Public web news",
          "Searched",
          "2",
          "Covered (2025-12-08 to 2026-12-08); since 2026-09-30",
        ],
      ],
      keyFindings: [
        "1. Working capital held flat from 2025-12-08 to 2026-12-08 through 2026-09-30.",
      ],
    });

    const { container } = render(<ReportNews run={run} view={view} />);
    expect(container.textContent).toContain("8 Dec 2025 to 8 Dec 2026");
    expect(container.textContent).toContain("since 30 Sep 2026");
    expect(container.textContent).toContain("through 30 Sep 2026");
    expect(container.textContent).not.toMatch(/\b\d{4}-\d{2}-\d{2}\b/);
  });

  it("W-02 (D-1): resolves ISO date ranges from Request/Coverage when newsPack is absent", () => {
    const { run, view } = buildNewsFixture({
      newsPack: null,
      requestText: "Window: 2025-11-13 to 2026-11-13",
    });

    const { container } = render(<ReportNews run={run} view={view} />);
    expect(container.textContent).toContain("13 Nov 2025 to 13 Nov 2026");
    expect(container.textContent).not.toMatch(/\b\d{4}-\d{2}-\d{2}\b/);
  });

  it.each([
    "TAVILY_API_KEY is not set",
    "search_api_unconfigured: search disabled",
    "unsupported CREDIT_OS_SEARCH_PROVIDER; supported providers: tavily",
    "unsupported CREDIT_OS_TAVILY_SEARCH_DEPTH; supported depths: advanced, basic",
  ])(
    "N-02: distinguishes unconfigured search (%s) from active policy refusals without leaking backend names",
    (unconfiguredNote) => {
      const { run, view } = buildNewsFixture({
        coverageRows: [
          ["Public web news", "Refused", "0", unconfiguredNote],
          ["Vendor wire", "Refused", "0", "Blocked by run compliance policy: domain restricted"],
        ],
        limitations: [
          "Filing scope covers SEC filings through 2026-09-30. Public web search unavailable: every query was refused (CREDIT_OS_SEARCH_API_KEY is not set).",
          "Vendor wire access refused under licensing policy.",
        ],
      });

      const { container } = render(<ReportNews run={run} view={view} />);
      const text = container.textContent;
      expect(text).toContain("Not configured");
      expect(text).toContain("Live news search was not configured for this run");
      expect(text).toContain("Filing scope covers SEC filings through 30 Sep 2026.");
      expect(text).not.toContain("CREDIT_OS_SEARCH_API_KEY");
      expect(text).not.toContain("CREDIT_OS_SEARCH_PROVIDER");
      expect(text).not.toContain("CREDIT_OS_TAVILY_SEARCH_DEPTH");
      expect(text).not.toContain("TAVILY_API_KEY");
      expect(text).not.toContain("search_api_unconfigured");
      expect(text).not.toContain("every query was refused");

      expect(text).toContain("Policy refusal");
      expect(text).toContain("Blocked by run compliance policy: domain restricted");
      expect(text).toContain("Vendor wire access refused under licensing policy.");
    },
  );

  it("D-03: shows a quiet canonical cross-link to #modules/issuer-news without literal CP-NEWS in text or HTML", () => {
    const { snapshot, run, view } = buildNewsFixture();
    const { container } = render(
      <PublishedTraceProvider
        route="news"
        snapshot={snapshot}
        folder={run.folder}
        pathway={run.pathway}
        entries={view.entries}
      >
        <ReportNews run={run} view={view} />
      </PublishedTraceProvider>,
    );
    const link = within(container).getByRole("link", { name: "Open Issuer news module" });
    expect(link).toHaveAttribute("href", "#modules/issuer-news");
    expect(container.textContent).not.toContain("CP-NEWS");
    expect(container.innerHTML).not.toContain("CP-NEWS");
  });

  it("renders Key findings headline and supporting body openly with zero Read more collapse buttons", () => {
    const { run, view } = buildNewsFixture({
      keyFindings: [
        "1. Lead: Refinancing reduced near-term maturity risk.\nLiquidity improved after the senior secured notes closed cleanly.",
      ],
    });
    render(<ReportNews run={run} view={view} />);
    const findings = within(screen.getByRole("list", { name: "Key findings" }));
    expect(findings.getByText("Refinancing reduced near-term maturity risk.")).toBeVisible();
    expect(
      findings.getByText("Liquidity improved after the senior secured notes closed cleanly."),
    ).toBeVisible();
    expect(findings.queryByRole("button", { name: /Read more|Show less/i })).toBeNull();
  });
});

// U17-05 answer key (frozen; the fixer may not edit these cases). The synthetic proof handoff
// proof/handoffs/CP-NEWS.md is the news-pack-omitted publication; buildNewsFixture() is the
// populated one.
const OMITTED_PROOF = resolve(__dirname, "../../../../../proof/handoffs/CP-NEWS.md");

function renderNews(fixture: ReturnType<typeof buildNewsFixture>) {
  return render(
    <PublishedTraceProvider
      route="news"
      snapshot={fixture.snapshot}
      folder={fixture.run.folder}
      pathway={fixture.run.pathway}
      entries={fixture.view.entries}
    >
      <ReportNews run={fixture.run} view={fixture.view} />
    </PublishedTraceProvider>,
  );
}

function omittedPack() {
  return buildNewsFixture({
    newsPack: null,
    sectionsOverride: sectionsOf(readFileSync(OMITTED_PROOF, "utf8")),
  });
}

describe("U17-05 News page", () => {
  it("U17-05 states the freeze date once in the populated header, not again as a timeline kicker", () => {
    const { container } = renderNews(buildNewsFixture());
    expect(within(container).queryAllByText(/(?:Frozen as of|through) 8 Dec 2026/)).toHaveLength(1);
    expect(within(container).getAllByText("Trailing 1Y")).toHaveLength(1);
  });

  it("U17-05 offers one canonical calendar link on a populated page", () => {
    const { container } = renderNews(buildNewsFixture());
    expect(within(container).getAllByRole("link", { name: /calendar/i })).toHaveLength(1);
  });

  it("U17-05 keeps past dated events and forward catalysts in separate places on a populated page", () => {
    const { container } = renderNews(buildNewsFixture());
    const past = within(container).getByRole("grid", { name: "Credit event timeline" });
    const forward = within(container).getByRole("list", { name: "Forward news catalysts" });
    expect(within(past).getByText("Closed revolver extension")).toBeVisible();
    expect(within(past).queryByText("Refinancing milestone")).toBeNull();
    expect(within(forward).getByText("Refinancing milestone")).toBeVisible();
    expect(within(forward).queryByText("Closed revolver extension")).toBeNull();
  });

  it("U17-05 does not draw separate timeline and catalyst boxes for a news-pack-omitted run", () => {
    const { container } = renderNews(omittedPack());
    expect(within(container).queryAllByText(/Not supplied: no dated/)).toHaveLength(0);
    const empty =
      within(container).queryAllByText("Credit event timeline").length +
      within(container).queryAllByText("Forward catalysts").length;
    expect(empty).toBeLessThanOrEqual(1);
  });

  it("U17-05 offers one calendar link on a news-pack-omitted run and keeps the authored bottom line once", () => {
    const { container } = renderNews(omittedPack());
    expect(within(container).getAllByRole("link", { name: /calendar/i })).toHaveLength(1);
    expect(
      within(container).getAllByText(
        "No news pack or public web items were supplied for this synthetic run.",
      ),
    ).toHaveLength(1);
  });

  it("U17-05 explains a missing news module once, not in both a description and a limitation", () => {
    const { run, view } = buildNewsFixture();
    const { container } = render(
      <ReportNews run={{ ...run, pathway: "custom" }} view={{ ...view, entries: [] }} />,
    );
    expect(within(container).getByText("Issuer news was not included in this run")).toBeVisible();
    expect(within(container).queryAllByText(/news pack/i).length).toBeLessThanOrEqual(1);
  });

  it("U17-05 keeps an unreadable supplied pack distinct from an omitted one, with its Evidence link", () => {
    const { run, view } = buildNewsFixture();
    const entries = view.entries.map((entry) => ({
      ...entry,
      output: { ...entry.output, parseError: "unreadable" },
    }));
    const { container } = render(<ReportNews run={run} view={{ ...view, entries }} />);
    expect(within(container).getByText(/could not be read into sections/)).toBeVisible();
    expect(within(container).queryByText("Issuer news was not included in this run")).toBeNull();
    expect(within(container).getByRole("link", { name: "Open Evidence" })).toBeVisible();
  });
});

it("U17-05 keeps an authored qualification that follows 'Not supplied: no dated'", () => {
  const reason = "the approved pack was withheld under the vendor licence";
  const md = readFileSync(OMITTED_PROOF, "utf8").replace(
    /\| Not supplied: no dated events (?=\|)/gu,
    `| Not supplied: no dated events; ${reason} `,
  );
  const { container } = renderNews(
    buildNewsFixture({ newsPack: null, sectionsOverride: sectionsOf(md) }),
  );
  expect(within(container).getAllByText(new RegExp(reason, "u")).length).toBeGreaterThanOrEqual(1);
});
