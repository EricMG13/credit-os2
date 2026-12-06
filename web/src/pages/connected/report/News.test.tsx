import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReportReader } from "../ReportLibrary";
import type { Block, NewsPackEvidence, NewsPackLink, Section, Snapshot } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";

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

const SHA_CREDIT = "2".repeat(64);
const SHA_NEWS = "9".repeat(64);

function makeNewsPack(overrides: Partial<NewsPackEvidence> = {}): NewsPackEvidence {
  const validLink: NewsPackLink = {
    citationId: "news_pack:np-001",
    displayOnlyUrl: "https://www.bloomberg.com/news/articles/nb-001",
    badge: "Vendor login",
    fetchEligible: false,
    sourceName: "Bloomberg News",
    title: "Northbridge prices $500M senior secured notes due 2031",
    publishedAt: "2026-10-14",
  };
  return {
    windowLabel: "Trailing 3M",
    windowFrom: "2026-07-15",
    windowTo: "2026-10-15",
    asOf: "2026-10-15",
    lookbackPreset: "3M",
    links: { [validLink.citationId]: validLink },
    ...overrides,
  };
}

function defaultNewsSections(): Section[] {
  return [
    sec("Sources", 2, 1, [
      tableBlock(
        2,
        ["ID", "Source"],
        [["news_pack:np-001", "Bloomberg News — Senior secured notes pricing (2026-10-14)"]],
      ),
    ]),
    sec("Findings", 2, 6),
    sec("Bottom line", 3, 7, [
      textBlock(
        8,
        "Refinancing eased near-term liquidity pressure for Northbridge Term Loan B, BL4793859 Corp",
      ),
      textBlock(9, "Basis: Bloomberg News pricing summary [news_pack:np-001]."),
    ]),
    sec("Key findings", 3, 11, [
      textBlock(
        12,
        "1. Senior secured notes push 2027 maturities out to 2031 (`news_pack:np-001`, `web-4b753bc16daf`).",
      ),
      textBlock(13, "2. Working-capital revolver remained undrawn at quarter close."),
    ]),
    sec("Contrary evidence and what would change the view", 3, 15, [
      textBlock(16, "Sustained crude backwardation would tighten interest cover."),
    ]),
    sec("Credit event timeline", 3, 18, [
      tableBlock(
        19,
        ["Date", "Pillar", "Event", "Direction", "Corroboration", "Source", "Notes"],
        [
          [
            "2026-10-20",
            "Earnings",
            "Post-cutoff preliminary earnings flash",
            "Neutral",
            "Reported",
            "news_pack:np-001",
            "Must stay out of frozen Overview strip",
          ],
          [
            "2026-10-14",
            "Financing",
            "Priced $500M senior secured notes due 2031 / BL4793859",
            "Positive",
            "Official release [`news_pack:np-001`, `web-4b753bc16daf`]",
            "news_pack:np-001",
            "Settlement confirmed [`news_pack:np-001`, `web-4b753bc16daf`]",
          ],
          [
            "2026-10-10",
            "Rating",
            "Moody's affirmed B1 rating and stable outlook",
            "Positive",
            "Agency notice",
            "news_pack:np-001",
            "No covenant changes",
          ],
          [
            "2026-09-25",
            "Asset sale",
            "Completed Gulf gathering divestiture",
            "Positive",
            "Verified",
            "news_pack:np-001",
            "Proceeds earmarked for debt paydown",
          ],
          [
            "2026-08-01",
            "Liquidity",
            "Extended revolving credit facility by two years",
            "Neutral",
            "Company filing",
            "news_pack:np-001",
            "Earliest item outside top 3 Overview strip",
          ],
        ],
      ),
    ]),
    sec("Events: Issuer news catalysts", 3, 28, [
      tableBlock(29, EVENT_HEADERS, [
        [
          "2026-12-01",
          "day",
          "2026-10-14",
          "Quarterly leverage covenant compliance test",
          "Scheduled",
          "news_pack:np-001",
          "Wall",
        ],
      ]),
    ]),
    sec("Source coverage and gaps", 3, 33, [
      tableBlock(
        34,
        ["Lane", "Coverage", "Count", "Notes"],
        [
          [
            "Issuer press releases",
            "Covered (2026-07-15 to 2026-10-15)",
            "6",
            "Verified across approved pack [`news_pack:np-001`, `web-4b753bc16daf`]",
          ],
        ],
      ),
    ]),
    sec("Limitations", 3, 39, [
      textBlock(
        40,
        "Vendor paywalled full text is opened under analyst login (`news_pack:np-001`).",
      ),
    ]),
  ];
}

function buildSnapshot({
  newsSections = defaultNewsSections(),
  includeNews = true,
  newsPack = makeNewsPack(),
  asOf = "2026-10-15",
}: {
  newsSections?: Section[];
  includeNews?: boolean;
  newsPack?: NewsPackEvidence | null;
  asOf?: string;
} = {}): Snapshot {
  const modules: Record<string, { outputs: string[]; default: string }> = {
    "CP-2": { outputs: ["nb/cp2"], default: "nb/cp2" },
    ...(includeNews ? { "CP-NEWS": { outputs: ["nb/cpnews"], default: "nb/cpnews" } } : {}),
  };
  const handoffs: Record<string, Section[]> = {
    [SHA_CREDIT]: [
      sec("Findings", 2, 1),
      sec("Bottom line", 3, 3, [
        textBlock(4, "Credit profile remains stable at 3.2x net leverage."),
      ]),
      sec("Key findings", 3, 6, [textBlock(7, "Liquidity headroom comfortably covers FY2027.")]),
      sec("Contrary evidence and what would change the view", 3, 9, [
        textBlock(10, "Lower benchmark spreads would slow deleveraging."),
      ]),
      sec("Limitations", 3, 12, [textBlock(13, "Unaudited 3Q figures.")]),
    ],
    ...(includeNews ? { [SHA_NEWS]: newsSections } : {}),
  };
  const outputs: Record<string, unknown> = {
    "nb/cp2": {
      id: "nb/cp2",
      run: "nbKey",
      module: "CP-2",
      sha256: SHA_CREDIT,
      label: "CP-2",
      href: "",
    },
    ...(includeNews
      ? {
          "nb/cpnews": {
            id: "nb/cpnews",
            run: "nbKey",
            module: "CP-NEWS",
            sha256: SHA_NEWS,
            label: "CP-NEWS",
            href: "",
          },
        }
      : {}),
  };
  return {
    catalogue: {
      real: [
        {
          id: "northbridge-energy",
          name: "Northbridge Energy",
          issuer: "Northbridge Energy",
          title: "",
          date: "",
          period: "3Q26",
          sector: "Energy",
          metrics: {},
          ratings: [],
        },
      ],
    },
    workspace: {
      runs: {
        nbKey: {
          folder: "nb-2026",
          issuer: "Northbridge Energy",
          issuerKey: "northbridge-energy",
          asOf,
          period: "3Q26",
          pathway: includeNews ? "full" : "custom",
          modules,
          record: {
            steps: includeNews ? [{ module: "CP-2" }, { module: "CP-NEWS" }] : [{ module: "CP-2" }],
          },
          publicationVerified: true,
          lead: {
            module: "CP-2",
            output: "nb/cp2",
            sha256: SHA_CREDIT,
            line: 4,
            text: "Credit profile remains stable at 3.2x net leverage.",
          },
          evidence: {
            newsPack,
            sources: [
              {
                name: "Northbridge prices $500M senior secured notes due 2031",
                documentDate: "2026-10-14",
                type: "news",
                readBy: ["CP-NEWS"],
                sha256: null,
              },
            ],
            unused: [],
            unrecorded: [],
            noSourcesModules: [],
            handoffs: [],
            downloads: [],
            zip: null,
            record: { hashes: [], instructions: [], calls: [], cap: null },
          },
        },
      },
      outputs,
      handoffs,
      models: [],
    },
    chips: {},
  } as unknown as Snapshot;
}

async function openReport(hash: string, snap: Snapshot): Promise<HTMLElement> {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        url === "/connected/snapshot?run=nb-2026"
          ? Response.json(snap)
          : Response.json({ error: "not found" }, { status: 404 }),
      ),
    ),
  );
  window.history.replaceState(null, "", `/report/nb-2026${hash}`);
  const { container } = render(<ReportReader id="nb-2026" mode="synthetic" />);
  await screen.findByRole("navigation", { name: "Report sections" });
  const panel = container.querySelector<HTMLElement>("[data-report-tab]");
  if (!panel) throw new Error(`Missing [data-report-tab] container for ${hash}`);
  return panel;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("CP-NEWS Issuer Report UI (News tab, Overview NewsStrip, Trace/Evidence Vendor login)", () => {
  it("renders golden CP-NEWS News tab without bare codes, URLs, or Bloomberg suffixes and opens Trace Vendor login link", async () => {
    const main = await openReport("#news", buildSnapshot());

    expect(
      await within(main).findByRole("heading", { level: 2, name: /Issuer news/ }),
    ).toBeVisible();
    expect(within(main).getByText("Trailing 3M")).toBeVisible();
    expect(within(main).getAllByText(/Frozen as of 15 Oct 2026/).length).toBeGreaterThanOrEqual(1);
    expect(within(main).getByText(/Refinancing eased near-term liquidity pressure/)).toBeVisible();

    const timeline = within(main).getByRole("grid", { name: "Credit event timeline" });
    const headers = within(timeline)
      .getAllByRole("columnheader")
      .map((cell) => cell.textContent.trim());
    expect(headers).toEqual(["Date", "Pillar", "Event", "Direction", "Corroboration", "Sources"]);
    expect(headers).not.toContain("Source");

    const catalystLink = within(main).getByRole("link", { name: "View calendar catalysts" });
    expect(catalystLink).toHaveAttribute("href", "#calendar");

    const pageText = main.textContent;
    expect(pageText).not.toContain("CP-NEWS");
    expect(pageText).not.toContain("news_pack:");
    expect(pageText).not.toContain("web-4b753bc16daf");
    expect(pageText).not.toContain("https://");
    expect(pageText).not.toContain("BL4793859");

    expect(
      within(main).getByRole("button", { name: "Show sources for the news bottom line" }),
    ).toBeVisible();
    const traceBtn = within(main).getByRole("button", {
      name: "Show sources for news key finding 1",
    });
    fireEvent.click(traceBtn);
    const dialog = await screen.findByRole("dialog");
    const link = within(dialog).getByRole("link", { name: "news_pack:np-001" });
    expect(link).toHaveAttribute("href", "https://www.bloomberg.com/news/articles/nb-001");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(within(dialog).getByText("Vendor login")).toBeVisible();
  });

  it("supports dynamic lookback labels across 1Y, since-prior-run, and coverage fallback without newsPack", async () => {
    await openReport(
      "#news",
      buildSnapshot({
        newsPack: makeNewsPack({ windowLabel: "Trailing 1Y", lookbackPreset: "1Y" }),
      }),
    );
    expect(await screen.findByText("Trailing 1Y")).toBeVisible();
    cleanup();

    await openReport(
      "#news",
      buildSnapshot({
        newsPack: makeNewsPack({
          windowLabel: "Since prior run (2026-09-01)",
          lookbackPreset: "since_prior",
        }),
      }),
    );
    expect(await screen.findByText("Since prior run (2026-09-01)")).toBeVisible();
    cleanup();

    await openReport(
      "#news",
      buildSnapshot({
        newsPack: null,
        newsSections: [
          sec("Request", 2, 1, [textBlock(2, "Window: Since prior run (2026-08-15)")]),
          ...defaultNewsSections(),
        ],
      }),
    );
    expect(await screen.findByText("Since prior run (2026-08-15)")).toBeVisible();
  });

  it("renders stated-gap rows cleanly and designed gap state when CP-NEWS was not included", async () => {
    const gapSections = [
      sec("Findings", 2, 1),
      sec("Bottom line", 3, 2, [textBlock(3, "No material issuer credit news was observed.")]),
      sec("Credit event timeline", 3, 4, [
        tableBlock(
          5,
          ["Date", "Pillar", "Event", "Direction", "Corroboration", "Source", "Notes"],
          [["—", "—", "Not supplied: no dated events", "—", "—", "—", "Quiet quarter"]],
        ),
      ]),
      sec("Events: Issuer news catalysts", 3, 8, [
        tableBlock(9, EVENT_HEADERS, [
          ["—", "—", "—", "Not supplied: no dated catalysts", "—", "—", "—"],
        ]),
      ]),
    ];
    const main = await openReport("#news", buildSnapshot({ newsSections: gapSections }));
    expect(await within(main).findByText(/Not supplied: no dated events/)).toBeVisible();
    expect(within(main).getByText(/Not supplied: no dated catalysts/)).toBeVisible();
    expect(within(main).queryByRole("grid", { name: "Credit event timeline" })).toBeNull();
    cleanup();

    const missingMain = await openReport(
      "#news",
      buildSnapshot({ includeNews: false, newsPack: null }),
    );
    expect(
      await within(missingMain).findByText("Issuer news was not included in this run"),
    ).toBeVisible();
    expect(missingMain.textContent).not.toContain("CP-NEWS");
  });

  it("renders compact frozen 3-item Overview NewsStrip <= asOf and omits when CP-NEWS is absent", async () => {
    const main = await openReport("#overview", buildSnapshot());
    const strip = await within(main).findByRole("list", { name: "Frozen issuer news highlights" });
    const items = within(strip).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    const stripText = strip.textContent;
    expect(stripText).toContain("Priced $500M senior secured notes");
    expect(stripText).toContain("Moody's affirmed B1");
    expect(stripText).toContain("Completed Gulf gathering divestiture");
    expect(stripText).not.toContain("Post-cutoff preliminary earnings flash");
    expect(stripText).not.toContain("Extended revolving credit facility");
    expect(within(main).getByRole("link", { name: "View all in News" })).toHaveAttribute(
      "href",
      "#news",
    );

    const overviewText = main.textContent;
    expect(overviewText).not.toContain("CP-NEWS");
    expect(overviewText).not.toContain("news_pack:");
    expect(overviewText).not.toContain("https://");
    expect(overviewText).not.toContain("BL4793859");
    cleanup();

    await openReport("#overview", buildSnapshot({ includeNews: false, newsPack: null }));
    expect(screen.queryByRole("list", { name: "Frozen issuer news highlights" })).toBeNull();
  });

  it("allows only valid https Vendor login hyperlinks inside Evidence and rejects unsafe schemes or fetchable flags", async () => {
    const packWithUnsafe = makeNewsPack({
      links: {
        "news_pack:np-001": {
          citationId: "news_pack:np-001",
          displayOnlyUrl: "https://www.bloomberg.com/news/articles/nb-001",
          badge: "Vendor login",
          fetchEligible: false,
          sourceName: "Bloomberg News",
          title: "Northbridge senior secured notes pricing",
          publishedAt: "2026-10-14",
        },
        "news_pack:bad-js": {
          citationId: "news_pack:bad-js",
          displayOnlyUrl: "javascript:alert(1)",
          badge: "Vendor login",
          fetchEligible: false,
          sourceName: "Unsafe JS",
          title: "Rejected scheme",
          publishedAt: "2026-10-13",
        },
        "news_pack:bad-http": {
          citationId: "news_pack:bad-http",
          displayOnlyUrl: "http://vendor.example.com/nb-002",
          badge: "Vendor login",
          fetchEligible: false,
          sourceName: "Plain HTTP",
          title: "Rejected http",
          publishedAt: "2026-10-12",
        },
        "news_pack:bad-fetch": {
          citationId: "news_pack:bad-fetch",
          displayOnlyUrl: "https://vendor.example.com/nb-003",
          badge: "Vendor login",
          fetchEligible: true,
          sourceName: "Fetchable flag true",
          title: "Rejected fetchable",
          publishedAt: "2026-10-11",
        },
      },
    });
    const sectionsWithTokens = [
      ...defaultNewsSections().slice(0, 2),
      sec("Bottom line", 3, 7, [
        textBlock(
          8,
          "Basis: [news_pack:np-001], [news_pack:bad-js], [news_pack:bad-http], [news_pack:bad-fetch], [news_pack:missing].",
        ),
      ]),
      ...defaultNewsSections().slice(3),
    ];
    const main = await openReport(
      "#evidence/sources",
      buildSnapshot({ newsPack: packWithUnsafe, newsSections: sectionsWithTokens }),
    );

    const safeLinks = await within(main).findAllByRole("link", { name: "news_pack:np-001" });
    expect(safeLinks.length).toBeGreaterThanOrEqual(1);
    for (const anchor of safeLinks) {
      expect(anchor).toHaveAttribute("href", "https://www.bloomberg.com/news/articles/nb-001");
      expect(anchor).toHaveAttribute("target", "_blank");
      expect(anchor).toHaveAttribute("rel", "noopener noreferrer");
    }
    expect(within(main).getAllByText("Vendor login").length).toBeGreaterThanOrEqual(1);

    for (const unsafeId of [
      "news_pack:bad-js",
      "news_pack:bad-http",
      "news_pack:bad-fetch",
      "news_pack:missing",
    ]) {
      expect(within(main).queryByRole("link", { name: unsafeId })).toBeNull();
    }
  });
});
