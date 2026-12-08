import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Block, NewsPackEvidence, PublishedRun, Section, Snapshot } from "../publishedReport";
import { buildReportView } from "../reportView";
import { EVENT_HEADERS } from "../visuals/EventLane";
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
}: {
  newsPack?: NewsPackEvidence | null;
  coverageRows?: string[][];
  catalystRows?: string[][];
  keyFindings?: string[];
  limitations?: string[];
  requestText?: string;
} = {}) {
  const sections: Section[] = [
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

  it("N-02: distinguishes unconfigured search API key runs from active policy refusals without leaking backend names", () => {
    const { run, view } = buildNewsFixture({
      coverageRows: [
        [
          "Public web news",
          "Refused",
          "0",
          "search_api_unconfigured: CREDIT_OS_SEARCH_API_KEY is not set; every query was refused",
        ],
        ["Vendor wire", "Refused", "0", "Blocked by run compliance policy: domain restricted"],
      ],
      limitations: [
        "Filing scope covers SEC filings through 2026-09-30. Public web search unavailable: every query was refused (CREDIT_OS_SEARCH_API_KEY is not set).",
        "Vendor wire access refused under licensing policy.",
      ],
    });

    const { container } = render(<ReportNews run={run} view={view} />);
    expect(container.textContent).toContain("Not configured");
    expect(container.textContent).toContain("Live news search was not configured for this run");
    expect(container.textContent).toContain("Filing scope covers SEC filings through 30 Sep 2026.");
    expect(container.textContent).not.toContain("CREDIT_OS_SEARCH_API_KEY");
    expect(container.textContent).not.toContain("search_api_unconfigured");
    expect(container.textContent).not.toContain("every query was refused");

    expect(container.textContent).toContain("Policy refusal");
    expect(container.textContent).toContain("Blocked by run compliance policy: domain restricted");
    expect(container.textContent).toContain("Vendor wire access refused under licensing policy.");
  });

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
