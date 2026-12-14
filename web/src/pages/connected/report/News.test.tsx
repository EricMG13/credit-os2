import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PublishedSource, PublishedTraceProvider } from "./PublishedTrace";
import { NewsPackText, newsPackTokens } from "./newsPackLinks";
import { newsParagraphParts } from "./newsModel";
import { ReportReader } from "../ReportLibrary";
import {
  evidencePath,
  type Block,
  type NewsPackEvidence,
  type NewsPackLink,
  type Section,
  type Snapshot,
} from "../publishedReport";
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

const VALID_LINK: NewsPackLink = {
  citationId: "news_pack:np-001",
  displayOnlyUrl: "https://www.bloomberg.com/news/articles/nb-001",
  badge: "Vendor login",
  fetchEligible: false,
  sourceName: "Bloomberg News",
  title: "Northbridge prices $500M senior secured notes due 2031",
  publishedAt: "2026-10-14",
};

function makeNewsPack(overrides: Partial<NewsPackEvidence> = {}): NewsPackEvidence {
  return {
    windowLabel: "Trailing 3M",
    windowFrom: "2026-07-15",
    windowTo: "2026-10-15",
    asOf: "2026-10-15",
    lookbackPreset: "3M",
    links: { [VALID_LINK.citationId]: VALID_LINK },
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
  newsMetadata,
}: {
  newsSections?: Section[];
  includeNews?: boolean;
  newsPack?: NewsPackEvidence | null;
  asOf?: string | null;
  newsMetadata?: {
    state?: { established: boolean; declared: null };
    events?: { table: number; gap: string }[];
  };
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
            ...newsMetadata,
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
  await waitFor(
    () => {
      expect(within(panel).queryByRole("status", { name: "Loading this page" })).toBeNull();
    },
    { timeout: 10_000 },
  );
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
    expect(within(main).getByText("Frozen as of 15 Oct 2026")).toBeVisible();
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
    expect(await screen.findByText("Since prior run (1 Sep 2026)")).toBeVisible(); // §1.1 D-1.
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
    expect(await screen.findByText("Since prior run (15 Aug 2026)")).toBeVisible(); // §1.1 D-1.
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
      sec("Gaps", 3, 12, [
        tableBlock(13, ["Severity", "Gap", "Impact"], [["High", "Subject coverage limited", ""]]),
      ]),
    ];
    const main = await openReport("#news", buildSnapshot({ newsSections: gapSections }));
    expect(await within(main).findByText(/Not supplied: no dated events/)).toBeVisible();
    expect(within(main).getByText(/Not supplied: no dated catalysts/)).toBeVisible();
    expect(
      within(main).getByRole("button", {
        name: "Show sources for coverage gap: Subject coverage limited",
      }),
    ).toBeVisible();
    expect(within(main).queryByRole("grid", { name: "Credit event timeline" })).toBeNull();
    for (const name of ["timeline gap", "catalyst gap"]) {
      fireEvent.click(within(main).getByRole("button", { name: `Show sources for ${name}` }));
      const dialog = await screen.findByRole("dialog");
      expect(dialog).toHaveTextContent("Not supplied");
      fireEvent.keyDown(dialog, { key: "Escape" });
    }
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

  it("uses the pack cutoff for both the freeze label and event selection", async () => {
    const main = await openReport("#overview", buildSnapshot({ asOf: null }));
    expect(within(main).getByText("Frozen as of 15 Oct 2026")).toBeVisible();
    expect(within(main).queryByText("Post-cutoff preliminary earnings flash")).toBeNull();
  });

  it.each([null, "2026-02-31", "2026-10-15\n"])(
    "omits the strip without a valid cutoff (%s)",
    async (asOf) => {
      const main = await openReport("#overview", buildSnapshot({ asOf, newsPack: null }));
      expect(
        within(main).queryByRole("list", { name: "Frozen issuer news highlights" }),
      ).toBeNull();
    },
  );

  it("withholds dated catalysts when the analysis is not established", async () => {
    const main = await openReport(
      "#news",
      buildSnapshot({
        newsMetadata: { state: { established: false, declared: null } },
      }),
    );
    expect(within(main).queryByText("Quarterly leverage covenant compliance test")).toBeNull();
    expect(within(main).getByText(/dated events are withheld because the state/)).toBeVisible();
  });

  it("keeps the recorded catalyst gap alongside published events", async () => {
    const main = await openReport(
      "#news",
      buildSnapshot({
        newsMetadata: { events: [{ table: 29, gap: "The issuer supplied no January dates." }] },
      }),
    );
    expect(within(main).getByText("Quarterly leverage covenant compliance test")).toBeVisible();
    expect(within(main).getByText("The issuer supplied no January dates.")).toBeVisible();
  });

  it("withholds catalyst rows sharing an Evidence line and traces the gap to the table", async () => {
    const main = await openReport(
      "#news",
      buildSnapshot({
        newsSections: [
          sec("Events: Issuer news catalysts", 3, 44, [
            {
              type: "table",
              line: 45,
              headers: EVENT_HEADERS,
              rows: [
                {
                  line: 47,
                  cells: ["2026-12-01", "day", "2026-10-14", "Covenant test", "Scheduled", "", ""],
                },
                {
                  line: 47,
                  cells: [
                    "2026-12-02",
                    "day",
                    "2026-10-14",
                    "Facility expiry",
                    "Scheduled",
                    "",
                    "",
                  ],
                },
              ],
            },
          ]),
        ],
      }),
    );
    expect(
      within(main).getByText("The event table does not identify each event row."),
    ).toBeVisible();
    expect(within(main).queryByText("Covenant test")).toBeNull();
    expect(within(main).queryByText("Facility expiry")).toBeNull();
    fireEvent.click(within(main).getByRole("button", { name: "Show sources for catalyst gap" }));
    const trace = await screen.findByRole("dialog");
    expect(within(trace).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
      "href",
      `/report/nb-2026#evidence/nb%2Fcpnews~${SHA_NEWS}-45`,
    );
  });

  it("draws News when a partial snapshot has no Evidence", async () => {
    const snapshot = buildSnapshot({ asOf: null });
    const run = snapshot.workspace.runs.nbKey;
    if (!run) throw new Error("Missing Northbridge run");
    Reflect.deleteProperty(run, "evidence");
    const main = await openReport("#news", snapshot);
    expect(within(main).getByText("Quarterly leverage covenant compliance test")).toBeVisible();
    expect(within(main).queryByText(/Frozen as of/)).toBeNull();
  });

  it("keeps blank analytical cells distinct from recorded labels and zero", async () => {
    const main = await openReport(
      "#news",
      buildSnapshot({
        newsSections: [
          sec("Credit event timeline", 3, 18, [
            tableBlock(
              19,
              ["Date", "Pillar", "Event", "Direction", "Corroboration"],
              [["2026-10-14", "Financing", "Notes priced", "", ""]],
            ),
          ]),
          sec("Events: Issuer news catalysts", 3, 28, [
            tableBlock(29, EVENT_HEADERS, [
              ["2026-12-01", "day", "2026-10-14", "Test date", "", "", ""],
            ]),
          ]),
          sec("Source coverage and gaps", 3, 33, [
            tableBlock(
              34,
              ["Lane", "Status", "Admitted", "Notes"],
              [
                ["Press releases", "Covered", "", ""],
                ["Ratings", "Covered", "0", ""],
                ["Regulatory filings", "Covered", "1,234", ""],
                ["Other events", "Covered", "0 contemporaneous events added", ""],
              ],
            ),
          ]),
        ],
      }),
    );
    expect(main).not.toHaveTextContent(/Neutral|Reported|Scheduled/);
    const lanes = within(main).getByRole("list", { name: "News source coverage" });
    const [blank, zero, comma, prose] = within(lanes).getAllByRole("listitem");
    expect(blank).not.toHaveTextContent("0 admitted");
    expect(zero).toHaveTextContent("0 admitted");
    expect(comma).toHaveTextContent("1,234 admitted");
    expect(prose).toHaveTextContent("0 contemporaneous events added");
    expect(prose).not.toHaveTextContent("added admitted");
  });

  it.each([false, true])(
    "excludes uncited vendor links (news module selected: %s)",
    async (includeNews) => {
      const main = await openReport(
        "#evidence/sources",
        buildSnapshot({ includeNews, newsSections: [] }),
      );
      expect(within(main).queryByRole("link", { name: "news_pack:np-001" })).toBeNull();
    },
  );

  it("keeps a citation in another module's Evidence handoff as plain text", async () => {
    const snap = buildSnapshot();
    snap.workspace.handoffs[SHA_CREDIT] = [
      sec("Bottom line", 3, 3, [textBlock(4, "Basis: [news_pack:np-001].")]),
    ];
    const main = await openReport(`#evidence/nb%2Fcp2~${SHA_CREDIT}-4`, snap);
    expect(main).toHaveTextContent("news_pack:np-001");
    expect(within(main).queryByRole("link", { name: "news_pack:np-001" })).toBeNull();
  });

  it("keeps another module's Trace citation as plain text", async () => {
    const snapshot = buildSnapshot();
    const output = snapshot.workspace.outputs["nb/cp2"];
    if (!output) throw new Error("Missing the fundamental credit fixture output.");
    const entry = {
      output,
      selected: true,
      sections: [
        sec("Key findings", 3, 3, [textBlock(4, "Cover is thin.\nBasis: [news_pack:np-001].")]),
      ],
    };
    render(
      <PublishedTraceProvider
        snapshot={snapshot}
        folder="nb-2026"
        entries={[entry]}
        route="overview"
      >
        <PublishedSource href={evidencePath("nb-2026", entry, 4)} name="interest cover">
          View source
        </PublishedSource>
      </PublishedTraceProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Show sources for interest cover" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("news_pack:np-001");
    expect(within(dialog).queryByRole("link", { name: "news_pack:np-001" })).toBeNull();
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

const token = "news_pack:np-001";
const portal = "https://www.bloomberg.com/news/articles/nb-001";
const secondToken = "news_pack:np-002";
const creditSightsArticle = "https://www.creditsights.com/articles/42";

it.each([
  [`${creditSightsArticle}?docid=42`, true],
  ["https://www.creditsights.com:443/articles/42?DocId=A_b-9&ID=2&articleId=3&ID=4", true],
  [`${creditSightsArticle}?utm_source=1`, false],
  [`${creditSightsArticle}?docid=42&other=x`, false],
  [`${creditSightsArticle}?id=`, false],
  [`${creditSightsArticle}?id=a.b`, false],
  [`${creditSightsArticle}?id=a+b`, false],
  [`${creditSightsArticle}#frag`, false],
  [` ${portal}`, false],
  [`${portal} `, false],
  ["https://unknown.example/article", false],
  ["https://evil-app.creditsights.com/article", false],
  ["https://research.app.creditsights.com/a", false],
  ["https://app.creditsights.com/a?utm=1#top", false],
  ["https://app.creditsights.com/a?", false],
  ["https://app.creditsights.com/a#", false],
  ["https://analyst:secret@app.creditsights.com/article", false],
  ["https://@www.creditsights.com/a", false],
  ["https://app.creditsights.com:8443/article", false],
])("renders a vendor URL only when admitted (%s)", (displayOnlyUrl, admitted) => {
  const newsPack = makeNewsPack();
  newsPack.links[secondToken] = { ...VALID_LINK, citationId: secondToken, displayOnlyUrl };
  render(<NewsPackText text={secondToken} newsPack={newsPack} />);
  if (admitted) {
    expect(screen.queryByRole("link", { name: secondToken })?.getAttribute("href")).toBe(
      displayOnlyUrl,
    );
  } else {
    expect(screen.getByText(secondToken)).toBeVisible();
    expect(screen.queryByRole("link")).toBeNull();
  }
});

it.each([
  [`"${secondToken}"`, [secondToken], [secondToken]],
  [`**${secondToken}**`, [secondToken], [secondToken]],
  [`(${secondToken})`, [secondToken], [secondToken]],
  [`${secondToken}.`, [secondToken], [secondToken]],
  [`${token}.annex:other`, [`${token}.annex:other`], []],
  [`[${secondToken}:]`, [], []],
])("collects and renders the full citation in %s", (text, collected, anchors) => {
  const newsPack = makeNewsPack();
  newsPack.links[secondToken] = { ...VALID_LINK, citationId: secondToken };
  const { container } = render(<NewsPackText text={text} newsPack={newsPack} />);
  expect.soft(newsPackTokens(text)).toEqual(collected);
  const links = screen.queryAllByRole("link");
  expect.soft(links).toHaveLength(anchors.length);
  anchors.forEach((name, index) => expect.soft(links[index]).toHaveAccessibleName(name));
  if (anchors.length === 0) expect(container.textContent).toBe(text);
});

it.each(["news_pack:NP-001", "NEWS_PACK:np-001", "news_pack:np-001:other", "news_pack:np-001-"])(
  "resolves only an exact case-sensitive citation (%s)",
  (text) => {
    render(<NewsPackText text={text} newsPack={makeNewsPack()} />);
    expect(screen.queryByRole("link")).toBeNull();
  },
);

it("requires the citation map key and record ID to agree", () => {
  const newsPack = makeNewsPack();
  newsPack.links[token] = { ...VALID_LINK, citationId: "news_pack:np-002" };
  render(<NewsPackText text={`${token}, news_pack:np-002`} newsPack={newsPack} />);
  expect(screen.queryByRole("link")).toBeNull();
});

it.each(["trace", "evidence"])("keeps a longer citation unresolved in %s", async (surface) => {
  const longer = `${token}.annex:other`;
  const newsSections = [
    sec("Findings", 2, 3),
    sec("Bottom line", 3, 7, [textBlock(8, `Notes priced.\nBasis: [${longer}].`)]),
  ];
  const snapshot = buildSnapshot({ newsSections });
  if (surface === "evidence") {
    const main = await openReport("#evidence/sources", snapshot);
    expect(
      within(main).queryByRole("heading", { name: /Approved news pack vendor sources/ }),
    ).toBeNull();
    return;
  }
  const main = await openReport("#news", snapshot);
  fireEvent.click(
    within(main).getByRole("button", { name: "Show sources for the news bottom line" }),
  );
  const dialog = await screen.findByRole("dialog");
  expect(dialog).toHaveTextContent(longer);
  expect(within(dialog).queryByRole("link", { name: token })).toBeNull();
});

it("ignores a null vendor citation record", async () => {
  const newsPack = makeNewsPack();
  Object.assign(newsPack.links, { "news_pack:broken": null });
  const newsSections = [
    ...defaultNewsSections(),
    sec("Sources", 2, 43, [textBlock(44, "[news_pack:broken]")]),
  ];
  const main = await openReport("#evidence/sources", buildSnapshot({ newsPack, newsSections }));
  expect(within(main).getByRole("link", { name: token })).toBeVisible();
});

it("cleans portal hosts with ports, mail headers and closing instrument codes in prose", () => {
  const block = {
    type: "text" as const,
    line: 8,
    end: 8,
    text: "From: Vendor sender\nSent: Tuesday\nSubject: Vendor alert\nTo: Analyst\nTerm Loan B, BL4793859 Corp. Consult app.creditsights.com:443/x for details.",
  };
  expect(newsParagraphParts(block).body).toBe("Term Loan B. Consult for details.");
});

it("cleans a 10,000-character whitespace run in under 50 ms", () => {
  const block = {
    type: "text" as const,
    line: 8,
    end: 8,
    text: `Notes${" ".repeat(10_000)}priced.`,
  };
  const start = performance.now();
  expect(newsParagraphParts(block).body).toBe("Notes priced.");
  expect(performance.now() - start).toBeLessThan(50);
});

it.each(["CP-NEWS", "CP-1A"])("cleans 10,000 characters of (%s) in under 50 ms", (code) => {
  const tag = `(${code}) `;
  const block = {
    type: "text" as const,
    line: 8,
    end: 8,
    text: `Notes priced. ${tag.repeat(Math.floor(10_000 / tag.length))}`,
  };
  const start = performance.now();
  const { body } = newsParagraphParts(block);
  expect(performance.now() - start).toBeLessThan(50);
  expect(body).toMatch(/^Notes priced\. \(/);
});

it("resolves an exact citation before sentence punctuation on an approved host", () => {
  const newsPack = makeNewsPack();
  const displayOnlyUrl = "https://app.creditsights.com/a";
  newsPack.links[token] = { ...VALID_LINK, displayOnlyUrl };
  const { container } = render(<NewsPackText text={`Basis: ${token}.`} newsPack={newsPack} />);
  expect(screen.getByRole("link", { name: token })).toHaveAttribute("href", displayOnlyUrl);
  expect(container.textContent.endsWith(".")).toBe(true);
});
