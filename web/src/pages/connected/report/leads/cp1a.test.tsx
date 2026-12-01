import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { entry, table } from "../overview/rows.fixture";
import { BusinessLead } from "./cp1a";
import { bottomLine, EVENT_HEADERS, leadProps, tableSection } from "./lead.fixture";
import { proofHandoff } from "./proof.fixture";

afterEach(cleanup);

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
  render(<BusinessLead {...leadProps(business({ op: OP, own: OWN, prose: true }))} />);
  const tile = screen.getByRole("region", { name: "Operating model to credit" });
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

it("states the revenue mix gap and draws ownership and the history, never the transaction passage", () => {
  render(<BusinessLead {...leadProps(business({ op: OP, own: OWN, prose: true }))} />);
  const mix = screen.getByRole("region", { name: "Revenue mix" });
  expect(within(mix).getByText("This page could not read the revenue mix.")).toBeVisible();
  expect(within(mix).queryByText("0")).toBeNull();
  const own = screen.getByRole("list", { name: "Ownership and control" });
  expect(within(own).getByText("Synthetic C")).toBeVisible();
  // The module page frame draws the written section; the lead does not repeat it.
  expect(screen.queryByRole("region", { name: "Transaction and new debt" })).toBeNull();
  expect(document.body.textContent).not.toMatch(/A USD 3,000 million secured issue/);
  const history = within(screen.getByRole("region", { name: "Capital allocation" }));
  fireEvent.click(history.getByRole("button", { name: "Table" }));
  expect(history.getByRole("rowheader", { name: "2025-03-31" })).toBeVisible();
  expect(history.getByRole("rowheader", { name: "2026" })).toBeVisible();
});

it("says why when a map is absent or gapped", () => {
  const gapped: OutputEntry = business({ own: OWN });
  gapped.output.maps = [
    { name: "ownership and control", table: 20, gap: null },
    { name: "operating model to credit", table: 99, gap: "no operating drivers stated" },
  ];
  render(<BusinessLead {...leadProps(gapped)} />);
  expect(
    within(screen.getByRole("region", { name: "Operating model to credit" })).getByText(
      "No operating drivers stated",
    ),
  ).toBeVisible();
  cleanup();
  render(<BusinessLead {...leadProps(entry("CP-1A", [], []))} />);
  expect(screen.getByText("This page could not read the operating model.")).toBeVisible();
  expect(
    screen.getByText("This page could not read who owns and controls the issuer."),
  ).toBeVisible();
});

it("draws nothing for a blocked module", () => {
  const { container } = render(
    <BusinessLead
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
  render(<BusinessLead {...leadProps(made)} />);
  const own = screen.getByRole("region", { name: "Ownership and control" });
  expect(within(own).getByRole("list", { name: "Ownership and control" })).toHaveTextContent(
    "Synthetic C",
  );
  expect(within(own).getByText("Row not drawn: Shareholder register absent")).toBeVisible();
  const history = within(screen.getByRole("region", { name: "Capital allocation" }));
  fireEvent.click(history.getByRole("button", { name: "Table" }));
  expect(history.getByRole("cell", { name: "Listed" })).toBeVisible();
  expect(history.getByRole("cell", { name: "Date could not be placed" })).toBeVisible();
  expect(history.getByRole("rowheader", { name: "Q5 2024" })).toBeVisible();
  expect(history.getByRole("cell", { name: "Unplaced" })).toBeVisible();
});

it("prints a lane's stated gap instead of drawing nothing", () => {
  const made = business();
  made.output.events = [{ lane: "Issuer history", table: 10, gap: "no dated history supplied" }];
  render(<BusinessLead {...leadProps(made)} />);
  expect(
    within(screen.getByRole("region", { name: "Capital allocation" })).getByText(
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
  render(<BusinessLead {...leadProps(made)} />);
  const page = document.body.textContent;
  expect(page).not.toMatch(/annual_report|offering_memo|CP-2A/);
  const tile = screen.getByRole("region", { name: "Operating model to credit" });
  // Review 3, P11: the readable words and figure stay; only the cited clause goes to the trace.
  expect(within(tile).getByText("Drives 60% of EBITDA")).toBeVisible();
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(tile.textContent).not.toMatch(/annual_report|CP-2A/);
});

it("keeps the Northbridge revenue mix gap and the exact written row in its table", () => {
  render(<BusinessLead {...leadProps(proofHandoff("CP-1A"))} />);
  const mix = within(screen.getByRole("region", { name: "Revenue mix" }));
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
  render(<BusinessLead {...leadProps(business({ own: OWN, prose: true }))} />);
  expect(
    screen
      .getAllByRole("region")
      .map((region) => region.getAttribute("aria-label"))
      .filter(
        (name) =>
          name &&
          [
            "Revenue mix",
            "Ownership and control",
            "Capital allocation",
            "Operating model to credit",
          ].includes(name),
      ),
  ).toEqual([
    "Revenue mix",
    "Ownership and control",
    "Capital allocation",
    "Operating model to credit",
  ]);
});

const MIX_HEADERS = ["Business line", "Revenue mix", "Period", "Status", "Limitation", "Source"];

function businessWithMix(rows: string[][]) {
  const made = business();
  made.sections.push(tableSection("revenue_business_mix", table(70, MIX_HEADERS, rows)));
  return made;
}

it("shows reconciled segment and end-market rings, calculations and source addresses from the latest year", () => {
  const show = leadProps(
    businessWithMix([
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
    ]),
  );
  render(<BusinessLead {...show} />);
  const tile = within(screen.getByRole("region", { name: "Revenue mix" }));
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
  expect(
    growth.getByRole("link", { name: "Source for Power & Control revenue growth" }),
  ).toHaveAttribute("href", expect.stringMatching(/-72$/));
  fireEvent.click(tile.getByRole("button", { name: "Table" }));
  expect(tile.getByRole("cell", { name: "Approximately 31% / 27% / 40% / 2%" })).toBeVisible();
});

it("keeps cross-currency parts and incomplete buckets out of the rings", () => {
  render(
    <BusinessLead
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
  const mix = screen.getByRole("region", { name: "Revenue mix" });
  expect(mix.querySelectorAll("circle")).toHaveLength(0);
  expect(mix).not.toHaveTextContent("YoY");
  expect(within(mix).getByText("$100m")).toBeVisible();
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
  const { rerender } = render(<BusinessLead {...leadProps(businessWithMix(rows))} />);
  const mix = within(screen.getByRole("region", { name: "Revenue mix" }));
  expect(mix.getAllByText("≈£12m")).toHaveLength(2);
  expect(mix.getAllByText("≈+20.0% YoY")).toHaveLength(2);
  expect(
    mix.getByRole("region", { name: "Revenue by end market" }).querySelector("circle"),
  ).toBeNull();
  rerender(
    <BusinessLead
      {...leadProps(
        businessWithMix([...rows, ["Total revenue", "GBP 12 million", date, "", "", ""]]),
      )}
    />,
  );
  expect(
    mix.getByRole("region", { name: "Revenue by segment" }).querySelector("circle"),
  ).toBeNull();
});
