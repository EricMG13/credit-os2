import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { RunContext } from "@/pages/library/parts/RunContext";
import { sectionTraces } from "../../ReportContent";
import type { Snapshot } from "../../publishedReport";
import { entry, table } from "../overview/rows.fixture";
import { BusinessLead } from "./cp1a";
import { bottomLine, EVENT_HEADERS, leadProps, tableSection } from "./lead.fixture";
import { modulePage } from "./lead.page";
import { proofHandoff } from "./proof.fixture";
import type { LeadProps } from "./types";
import { regionNamed } from "../regionQueries";

afterEach(cleanup);

function BusinessFixture(lead: LeadProps) {
  const snapshot = { chips: {} } as Snapshot;
  const traces = sectionTraces(snapshot, lead.entry, lead.entry.sections, lead.run.pathway);
  return (
    <RunContext.Provider value={{ traces, open: () => undefined }}>
      <BusinessLead {...lead} />
    </RunContext.Provider>
  );
}

const MAP = ["From", "Relationship", "Edge type", "To", "Evidence"];

// The synthetic proof handoff's maps and events (proof/handoffs/CP-1A.md); no current-contract real run is retained.
function business(options: { op?: string[][]; own?: string[][]; prose?: boolean } = {}) {
  const made = entry(
    "CP-1A",
    [],
    [
      tableSection(
        "Events: Issuer history",
        table(10, EVENT_HEADERS, [
          [
            "2026",
            "year",
            "2024-11-07",
            "Synthetic maturity",
            "Scheduled — maturity",
            "Filing p.2",
            "Wall",
          ],
          [
            "2025-03-31",
            "day",
            "2024-11-07",
            "Synthetic note",
            "Scheduled — matures",
            "Filing p.1",
            "Wall",
          ],
        ]),
      ),
      ...(options.own
        ? [tableSection("Map: ownership and control", table(20, MAP, options.own))]
        : []),
      ...(options.op
        ? [tableSection("Map: operating model to credit", table(30, MAP, options.op))]
        : []),
      ...(options.prose
        ? [
            { heading: "Findings", level: 2, line: 38, blocks: [] },
            {
              heading: "Transaction summary and new debt issues",
              level: 3,
              line: 40,
              blocks: [
                {
                  type: "text" as const,
                  line: 41,
                  end: 41,
                  text: "A USD 3,000 million secured issue funded the dividend.",
                },
              ],
            },
          ]
        : []),
    ],
  );
  made.output.events = [{ lane: "Issuer history", table: 10, gap: null }];
  made.output.maps = [
    ...(options.own ? [{ name: "ownership and control", table: 20, gap: null }] : []),
    ...(options.op ? [{ name: "operating model to credit", table: 30, gap: null }] : []),
  ];
  return made;
}

const OP = [["Synthetic A", "Synthetic link", "Documentary Fact", "Synthetic B", "Synthetic p.1"]];
const OWN = [["Synthetic C", "Synthetic holds", "Ownership", "Synthetic D", "Synthetic p.1"]];

it("draws the operating model map as the module wrote it, with a table view", () => {
  render(<BusinessFixture {...leadProps(business({ op: OP, own: OWN, prose: true }))} />);
  const tile = regionNamed("Operating model to credit"); // G-6
  const map = within(tile).getByRole("list", { name: "Operating model to credit" });
  expect(within(map).getByText("Synthetic A")).toBeVisible();
  expect(within(map).getByText("Synthetic link")).toBeVisible();
  // Ruling vii: no build note on how the map is typed.
  expect(tile.textContent).not.toMatch(/is not typed in the handoff/);
  expect(within(tile).getAllByRole("link", { name: /Source for/ })[0]).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(within(tile).getByRole("cell", { name: "Synthetic B" })).toBeVisible();
});

it("keeps the revenue gap, ownership, history and written transaction in separate sections", () => {
  render(modulePage(business({ op: OP, own: OWN, prose: true }), "CP-1A", "Business & governance"));
  // G-6: the revenue mix slot read nothing, so it draws no card (and no zero).
  expect(screen.queryByRole("region", { name: "Revenue mix" })).toBeNull(); // G-6
  expect(document.getElementById("module-slot-findings")).toBeNull();
  expect(BusinessLead.slots?.some(({ id }) => id === "findings")).toBe(false);
  const own = screen.getByRole("list", { name: "Ownership and control" });
  expect(within(own).getByText("Synthetic C")).toBeVisible();
  const commentary = within(regionNamed("Analytical commentary"));
  const detail = commentary.getByText(/A USD 3,000 million secured issue/);
  expect(detail).toBeVisible(); // C-S2-I2
  expect(detail.closest("details")).toBeNull(); // C-S2-I2
  const history = within(regionNamed("Capital allocation")); // G-6
  fireEvent.click(history.getByRole("button", { name: "Table" }));
  expect(history.getByRole("rowheader", { name: "2025-03-31" })).toBeVisible();
  expect(history.getByRole("rowheader", { name: "2026" })).toBeVisible();
});

it("keeps explicit and absent gaps in their fixed slots", () => {
  const gapped = business({ own: OWN });
  gapped.output.maps = [
    { name: "ownership and control", table: 20, gap: null },
    { name: "operating model to credit", table: 99, gap: "no operating drivers stated" },
  ];
  render(<BusinessFixture {...leadProps(gapped)} />);
  const operating = within(regionNamed("Operating model to credit")); // G-6
  fireEvent.click(operating.getByRole("button", { name: /Sources.*gap/ }));
  expect(screen.getByRole("dialog")).toHaveTextContent("No operating drivers stated");
  cleanup();
  render(<BusinessFixture {...leadProps(entry("CP-1A", [], []))} />);
  // G-6: slots that read nothing draw no card.
  for (const name of ["Operating model to credit", "Corporate and debt structure"])
    expect(screen.queryByRole("region", { name })).toBeNull(); // G-6
});

it("draws nothing for a blocked module", () => {
  const { container } = render(
    <BusinessFixture
      {...leadProps(entry("CP-1A", [], bottomLine("Not assessable: no filing was supplied.")))}
    />,
  );
  expect(container).toBeEmptyDOMElement();
});

it("draws a map's stated edges with its gap row, and a withheld lane's rows with the count not placed", () => {
  const made = business({
    own: [
      ...OWN,
      ["Not supplied: shareholder register absent", "Holds", "Ownership", "Issuer", "—"],
    ],
  });
  // The store withholds a map or lane with one bad row: no descriptor, the handoff's table stands.
  made.output.maps = [];
  made.output.events = [];
  made.sections.push(
    tableSection(
      "Events: Issuer history",
      table(80, EVENT_HEADERS, [
        ["2024", "year", "—", "Listed", "Historical — listed", "Filing", "Equity"],
        ["Q5 2024", "quarter", "—", "Unplaced", "Historical — x", "Filing", "Equity"],
      ]),
    ),
  );
  made.sections.splice(0, 1);
  render(<BusinessFixture {...leadProps(made)} />);
  const own = regionNamed("Corporate and debt structure"); // G-6
  expect(within(own).getByRole("list", { name: "Ownership and control" })).toHaveTextContent(
    "Synthetic C",
  );
  expect(within(own).getByText("Row not drawn: Shareholder register absent")).toBeVisible();
  const history = within(regionNamed("Capital allocation")); // G-6
  fireEvent.click(history.getByRole("button", { name: "Table" }));
  expect(history.getByRole("cell", { name: "Listed" })).toBeVisible();
  expect(history.getByRole("cell", { name: "Date could not be placed" })).toBeVisible();
  expect(history.getByRole("rowheader", { name: "Q5 2024" })).toBeVisible();
  expect(history.getByRole("cell", { name: "Unplaced" })).toBeVisible();
  expect(history.getByRole("link", { name: "Source for Unplaced" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-83$/),
  );
});

it("prints a lane's stated gap instead of drawing nothing", () => {
  const made = business();
  made.output.events = [{ lane: "Issuer history", table: 10, gap: "no dated history supplied" }];
  render(<BusinessFixture {...leadProps(made)} />);
  expect(
    within(regionNamed("Capital allocation")).getByText(
      // G-6
      "No dated history supplied",
    ),
  ).toBeVisible();
});

it("draws no source reference or module code from a map edge or a dated event", () => {
  const made = business({
    op: [
      [
        "Retail",
        "Drives 60% of EBITDA per annual_report.pdf p. 12",
        "Documentary Fact",
        "CP-2A downside",
        "S1",
      ],
    ],
  });
  made.sections.push(
    tableSection(
      "Chart data: issuer history",
      table(60, EVENT_HEADERS, [
        [
          "2024-03-01",
          "day",
          "2024-03-01",
          "Notes issued (offering_memo.pdf p. 3)",
          "Historical — issued",
          "S2",
          "Debt",
        ],
      ]),
    ),
  );
  made.output.events = [{ lane: "Issuer history", table: 60 }];
  render(<BusinessFixture {...leadProps(made)} />);
  const page = document.body.textContent;
  expect(page).not.toMatch(/annual_report|offering_memo|CP-2A/);
  const tile = regionNamed("Operating model to credit"); // G-6
  // Review 3, P11: the readable words and figure stay; only the cited clause goes to the trace.
  expect(within(tile).getByText("Drives 60% of EBITDA")).toBeVisible();
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(tile.textContent).not.toMatch(/annual_report|CP-2A/);
});

it("keeps the Northbridge revenue mix gap and the exact written row in its table", () => {
  render(<BusinessFixture {...leadProps(proofHandoff("CP-1A"))} />);
  const mix = within(regionNamed("Revenue mix")); // G-6
  expect(mix.getByText("The handoff does not state a complete segment mix.")).toBeVisible();
  expect(mix.getByText("The handoff does not state a complete end-market split.")).toBeVisible();
  fireEvent.click(mix.getByRole("button", { name: "Table" }));
  const written = within(mix.getByRole("region", { name: "Revenue mix table" }));
  expect(written.getByRole("columnheader", { name: "Item" })).toBeVisible();
  expect(written.getByRole("rowheader", { name: "Observed" })).toBeVisible();
  expect(written.getByRole("cell", { name: "Not supplied: nothing to report" })).toBeVisible();
  expect(written.getByRole("link", { name: /Source for Observed/ })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
});

it("puts the same four figures in reading order, including the operating model gap", () => {
  render(<BusinessFixture {...leadProps(business({ own: OWN, prose: true }))} />);
  expect([
    // G-6: a chart card names its region beside its tile's; each name once. A slot that read
    // nothing (here the revenue mix and the operating model) draws no card.
    ...new Set(
      screen
        .getAllByRole("region")
        .map((region) => region.getAttribute("aria-label"))
        .filter(
          (name) =>
            name &&
            [
              "Revenue mix",
              "Corporate and debt structure",
              "Capital allocation",
              "Operating model to credit",
            ].includes(name),
        ),
    ),
  ]).toEqual(["Corporate and debt structure", "Capital allocation"]); // G-6
});

const MIX_HEADERS = ["Business line", "Revenue mix", "Period", "Status", "Limitation", "Source"];

function businessWithMix(rows: string[][]) {
  const made = business();
  made.sections.push(tableSection("revenue_business_mix", table(70, MIX_HEADERS, rows)));
  return made;
}

const RECONCILED_MIX = [
  [
    "Power & Control",
    "USD 3,941 million; prior USD 3,316 million",
    "FY2024; FY2023",
    "Documentary Fact",
    "Includes acquisitions",
    "Filing p.164",
  ],
  [
    "Airframe",
    "USD 3,809 million; prior USD 3,094 million",
    "FY2024; FY2023",
    "Documentary Fact",
    "Includes acquisitions",
    "Filing p.164",
  ],
  [
    "Non-aviation",
    "USD 190 million; prior USD 175 million",
    "FY2024; FY2023",
    "Documentary Fact",
    "",
    "Filing p.164",
  ],
  [
    "Consolidated",
    "USD 7,940 million; prior USD 6,585 million",
    "FY2024; FY2023",
    "Documentary Fact",
    "",
    "Filing p.164",
  ],
  [
    "Commercial aftermarket / OEM / defense / non-aerospace",
    "Approximately 31% / 27% / 40% / 2%",
    "FY2024",
    "Management estimates",
    "",
    "Filing p.9",
  ],
  [
    "Proprietary / total aftermarket",
    "Approximately 55% / 45%",
    "FY2024",
    "Management estimates",
    "Overlapping lenses",
    "Filing p.4",
  ],
];

it("shows reconciled segment and end-market rings, calculations and source addresses from the latest year", () => {
  const show = leadProps(businessWithMix(RECONCILED_MIX));
  render(<BusinessFixture {...show} />);
  const tile = within(regionNamed("Revenue mix")); // G-6
  expect(tile.getByText("$7,940m")).toBeVisible();
  expect(tile.getByText("+20.6% YoY")).toBeVisible();
  const segments = tile.getByRole("region", { name: "Revenue by segment" });
  expect(segments.querySelectorAll("circle")).toHaveLength(3);
  expect(within(segments).getByText("$3,941m")).toBeVisible();
  const endMarkets = tile.getByRole("region", { name: "Revenue by end market" });
  expect(endMarkets.querySelectorAll("circle")).toHaveLength(4);
  expect(within(endMarkets).getByText("≈31.0%")).toBeVisible();
  expect(within(endMarkets).queryByText("Proprietary")).toBeNull();
  const growth = within(tile.getByRole("region", { name: "Segment revenue growth" }));
  expect(growth.getByText("+18.8% YoY")).toBeVisible();
  // G-7: each growth is a badge named in words with the owner's revenue tone; no inline bar.
  expect(growth.getByRole("img", { name: "rose 18.8% year on year, better" })).toHaveAttribute(
    "data-tone",
    "better",
  );
  expect(tile.getByRole("img", { name: "rose 20.6% year on year, better" })).toBeVisible();
  expect(
    tile
      .getByRole("region", { name: "Segment revenue growth" })
      .querySelector("span.bg-better-mark, span.bg-worse-mark"),
  ).toBeNull();
  expect(
    growth.getByRole("link", { name: "Source for Power & Control revenue growth" }),
  ).toHaveAttribute("href", expect.stringMatching(/-72$/));
  fireEvent.click(tile.getByRole("button", { name: "Table" }));
  expect(tile.getByRole("cell", { name: "Approximately 31% / 27% / 40% / 2%" })).toBeVisible();
});

it("keeps cross-currency parts and incomplete buckets out of the rings", () => {
  render(
    <BusinessFixture
      {...leadProps(
        businessWithMix([
          ["Segment A", "EUR 90 million", "FY2024", "", "", ""],
          ["Segment B", "USD 10 million", "FY2024", "", "", ""],
          ["Consolidated", "USD 100 million; prior USD 80 million", "FY2024; FY2022", "", "", ""],
          ["Commercial / defense", "55% / 40%", "FY2024", "", "", ""],
          ["Commercial / defense", "55% / 45%", "FY2025E", "", "", ""],
        ]),
      )}
    />,
  );
  const mix = regionNamed("Revenue mix"); // G-6
  expect(mix.querySelectorAll("circle")).toHaveLength(0);
  expect(mix).not.toHaveTextContent("YoY");
  expect(within(mix).getByText("$100m")).toBeVisible();
});

it("U15-04 renders the reconciled segment growth on one labelled comparison chart", () => {
  const input = businessWithMix(RECONCILED_MIX);
  const digest = "a".repeat(64);
  input.output.sha256 = digest;
  render(modulePage(input, "CP-1A", "Business & governance"));
  const mix = within(regionNamed("Revenue mix"));
  expect(mix.getByText("$7,940m")).toBeVisible();
  expect(mix.getByText("+20.6% YoY")).toBeVisible();
  const growth = within(mix.getByRole("region", { name: "Segment revenue growth" }));
  for (const [name, written, line] of [
    ["Power & Control", "+18.8% YoY", 72],
    ["Airframe", "+23.1% YoY", 73],
    ["Non-aviation", "+8.6% YoY", 74],
  ] as const) {
    expect(growth.getByText(written, { exact: true })).toBeVisible();
    expect(growth.getByRole("link", { name: `Source for ${name} revenue growth` })).toHaveAttribute(
      "href",
      `/report/run#evidence/run%2FCP-1A~${digest}-${String(line)}`,
    );
  }
  const name = /segment revenue growth.*(?:percent|%)/iu;
  const charts = [
    ...growth.queryAllByRole("img", { name }),
    ...growth.queryAllByRole("figure", { name }),
  ];
  expect(charts).toHaveLength(1);
  expect(charts[0]).toBeVisible();
});

it("keeps fiscal end dates comparable and qualifiers visible, while refusing a second whole", () => {
  const date = "FY2024 / 2024-09-30";
  const current = `${date}; FY2023 / 2023-09-30`;
  const rows = [
    [
      "Commercial segment",
      "Approximately GBP 12 million; prior GBP 10 million",
      current,
      "",
      "",
      "",
    ],
    ["Consolidated", "Approximately GBP 12 million; prior GBP 10 million", current, "", "", ""],
    ["Commercial OEM / defense", "60% / 40%", date, "", "Not mutually exclusive", ""],
  ];
  const { rerender } = render(<BusinessFixture {...leadProps(businessWithMix(rows))} />);
  const mix = within(regionNamed("Revenue mix")); // G-6
  expect(mix.getAllByText("≈£12m")).toHaveLength(2);
  expect(mix.getAllByText("≈+20.0% YoY")).toHaveLength(2);
  // G-7, C-S3-5: the name carries direction, tone and the approximation, with no "≈" symbol.
  expect(
    mix.getAllByRole("img", { name: "approximately rose 20.0% year on year, better" }),
  ).toHaveLength(2);
  expect(
    mix.getByRole("region", { name: "Revenue by end market" }).querySelector("circle"),
  ).toBeNull();
  rerender(
    <BusinessFixture
      {...leadProps(
        businessWithMix([...rows, ["Total revenue", "GBP 12 million", date, "", "", ""]]),
      )}
    />,
  );
  expect(
    mix.getByRole("region", { name: "Revenue by segment" }).querySelector("circle"),
  ).toBeNull();
});

it("attaches a source-named borrower’s facility and keeps unspecified issuers separate", () => {
  const made = business({
    own: [
      ["Listed holders", "Hold shares", "Ownership", "Parent plc", "Filing p.1"],
      ["Parent plc", "Holds stock", "Ownership", "Borrower Inc.", "Filing p.2"],
      [
        "Domestic subsidiary",
        "Guarantees the facility",
        "Guarantee",
        "Borrower Inc.",
        "Filing p.3",
      ],
      ["Foreign subsidiary", "Grants a lien on shares", "Security", "Borrower Inc.", "Filing p.4"],
    ],
  });
  made.sections.push(
    tableSection(
      "transaction_summary",
      table(
        70,
        ["Transaction", "Status", "Credit relevance", "Source"],
        [
          [
            "Borrower Inc. incremental Tranche L term loans: USD 1,500 million; maturity 2032-01-19",
            "Completed September recap financing",
            "Secured",
            "Filing p.54",
          ],
          [
            "Senior secured notes: USD 1,500m, 6.00%",
            "Completed September recap financing",
            "Secured",
            "Filing p.55",
          ],
          [
            "Borrower Inc. senior unsecured bonds: USD 500 million",
            "Proposed",
            "No obligation stated",
            "Filing p.56",
          ],
          [
            "Borrower Inc. subordinated notes redemption: USD 600 million",
            "Completed September recap financing",
            "Retired",
            "Filing p.57",
          ],
        ],
      ),
    ),
  );
  render(<BusinessFixture {...leadProps(made)} />);
  const structure = within(regionNamed("Corporate and debt structure")); // G-6
  const borrower = within(structure.getByRole("region", { name: "Borrower Inc." }));
  const unknown = within(structure.getByRole("region", { name: "Issuer not stated" }));
  expect(borrower.getByText("incremental Tranche L term loans")).toBeVisible();
  expect(borrower.getByText("$1,500m")).toBeVisible();
  expect(borrower.queryByText(/senior.*notes|bonds/i)).toBeNull();
  expect(unknown.getByText("Senior secured notes")).toBeVisible();
  expect(unknown.getByText("$1,500m")).toBeVisible();
  expect(unknown.getByRole("link", { name: "Source for Senior secured notes" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-73$/),
  );
  fireEvent.click(structure.getByRole("button", { name: "Table" }));
  expect(structure.getByRole("cell", { name: "Guarantee" })).toBeVisible();
  expect(structure.getByRole("cell", { name: "Security" })).toBeVisible();
});

it("uses a written debt register without treating missing as zero", () => {
  const made = business();
  made.sections.push(
    tableSection(
      "Chart data: Debt instruments",
      table(
        70,
        ["Issuer", "Instrument", "Amount", "Reporting unit"],
        [
          ["Issuer A", "Term loan", "12.4", "EUR millions"],
          ["Issuer A", "Revolver", "0", "EUR millions"],
          ["Not supplied", "Senior notes", "Not supplied", "USD millions"],
        ],
      ),
    ),
  );
  render(<BusinessFixture {...leadProps(made)} />);
  const structure = within(regionNamed("Corporate and debt structure")); // G-6
  const named = within(structure.getByRole("region", { name: "Issuer A" }));
  expect(named.getByText("€12m")).toBeVisible();
  expect(named.getByText("€0m")).toBeVisible();
  const unknown = within(structure.getByRole("region", { name: "Issuer not stated" }));
  expect(unknown.getByText("–")).toBeVisible();
});

it("joins operating outcomes from the same saved map and keeps unsupported links in Table", () => {
  const made = business({
    op: [
      [
        "Installed parts",
        "Generate repeat demand",
        "Management Language",
        "Replacement demand",
        "p.4",
      ],
      [
        "Replacement demand",
        "Supports debt-service resilience",
        "Analyst Interpretation",
        "Cash-flow durability",
        "p.4",
      ],
      ["Certification", "Limits substitutions", "Documentary Fact", "Supply reliance", "p.5"],
      [
        "Supply reliance",
        "Disruption can delay cash receipts",
        "Analyst Interpretation",
        "Cash-flow volatility",
        "p.6",
      ],
      [
        "Supply reliance",
        "Does not support credit resilience",
        "Analyst Interpretation",
        "Unclassified result",
        "p.7",
      ],
      [
        "Supply reliance",
        "Supports an increase in credit risk",
        "Analyst Interpretation",
        "Credit risk",
        "p.8",
      ],
    ],
  });
  render(<BusinessFixture {...leadProps(made)} />);
  const operating = within(regionNamed("Operating model to credit")); // G-6
  // D212: one neutral lane; no relationship wording files a path on a side or keeps it out.
  const lane = within(operating.getByRole("region", { name: "Operating paths" }));
  expect(lane.getByText("Cash-flow durability")).toBeVisible();
  expect(lane.getByText("Cash-flow volatility")).toBeVisible();
  expect(
    lane.getByRole("link", { name: "Source for Supports debt-service resilience" }),
  ).toHaveAttribute("href", expect.stringMatching(/-33$/));
  expect(lane.getByText("Unclassified result")).toBeVisible();
  expect(lane.getByText("Credit risk")).toBeVisible();
  fireEvent.click(operating.getByRole("button", { name: "Table" }));
  expect(operating.getByRole("cell", { name: "Unclassified result" })).toBeVisible();
});

it("C-10: reads debt instruments from Transaction and capital allocation summary and supports bn/billions without colons", () => {
  const made = business({ own: OWN });
  made.sections.push(
    tableSection(
      "Transaction and capital allocation summary",
      table(
        70,
        ["Transaction", "Status", "Credit relevance", "Source"],
        [
          [
            "New senior secured notes, USD 2.0bn due 2033",
            "Historical — completed",
            "Refinancing capacity",
            "Filing p.12",
          ],
          [
            "Incremental Term Loan B (USD 500 million)",
            "Historical — issued",
            "Funds acquisition",
            "Filing p.14",
          ],
          [
            "Subordinated debt repayment, USD 410 million",
            "Historical — repaid",
            "Deleveraging",
            "Filing p.15",
          ],
        ],
      ),
    ),
  );
  render(<BusinessFixture {...leadProps(made)} />);
  const structure = within(regionNamed("Corporate and debt structure"));
  const debtSection = within(structure.getByRole("region", { name: "Debt instruments by issuer" }));
  expect(debtSection.getByText("USD 2.0bn")).toBeVisible();
  expect(debtSection.getByText("$500m")).toBeVisible();
  expect(debtSection.queryByText("$410m")).toBeNull();
});

it("ignores lowercase 'for 150 million' in debt titles and extracts amount when colon follows embedded money", () => {
  const made = business({ own: OWN });
  made.sections.push(
    tableSection(
      "Transaction and capital allocation summary",
      table(
        70,
        ["Transaction", "Status", "Credit relevance", "Source"],
        [
          [
            "New senior secured notes (USD 2.0bn): refinancing",
            "Historical — issued",
            "Refinancing capacity",
            "Filing p.12",
          ],
          [
            "Senior notes for 150 million cash",
            "Historical — issued",
            "Working capital",
            "Filing p.14",
          ],
        ],
      ),
    ),
  );
  render(<BusinessFixture {...leadProps(made)} />);
  const structure = within(regionNamed("Corporate and debt structure"));
  const debtSection = within(structure.getByRole("region", { name: "Debt instruments by issuer" }));
  expect(debtSection.getByText("New senior secured notes")).toBeVisible();
  expect(debtSection.getByText("USD 2.0bn")).toBeVisible();
  expect(debtSection.queryByText("FOR 150m")).toBeNull();
});
