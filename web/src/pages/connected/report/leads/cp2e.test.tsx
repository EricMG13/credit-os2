import path from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, Snapshot } from "../../publishedReport";
import { PublishedTraceProvider } from "../PublishedTrace";
import { entry, table } from "../overview/rows.fixture";
import { bottomLine, EVENT_HEADERS, leadProps, tableSection } from "./lead.fixture";
import { expectCardOrder, modulePage } from "./lead.page";
import { fixtureEntry, retained } from "./markdown.fixture";
import { regionNamed, tileNamed } from "../regionQueries";

afterEach(cleanup);

/** The T2F.3 hedging register with one effective swap, its table starting at `line`. */
const hedgingRegister = (line: number) =>
  tableSection(
    "T2F.3 — Hedging register",
    table(
      line,
      [
        "Hedge Type",
        "Notional",
        "Instrument Covered",
        "Rate / Strike",
        "Maturity",
        "Coverage Status",
        "Limitation",
        "Source",
      ],
      [["Swap", "USD 100 million", "Loan", "3%", "2026", "Effective", "None", "Memo"]],
    ),
  );

const TITLES = [
  "Rate sensitivity",
  "Hedged and unhedged floating-rate debt",
  "All-in cover",
  "Foreign-currency strengthening",
  "Foreign-currency share",
  "Hedge terms",
  "Hedge dates",
  "Macro and hedging view",
  "Statements and records",
] as const;

const macroPage = (entry: OutputEntry) =>
  modulePage(entry, "CP-2E", "Rates, FX & hedging", "2024-09-30");

// G-6: a slot that read nothing draws no card, so each test names the slots it expects absent.
const expectOrder = (absent: readonly string[] = []) => {
  expectCardOrder(TITLES, absent);
};

/** A retained handoff with its `Events: Hedges` table published as the store publishes it. */
function withHedgeEvents(made: OutputEntry) {
  const events = made.sections.find((section) => section.heading === "Events: Hedges");
  const at = events?.blocks.find((block) => block.type === "table");
  made.output.events = at ? [{ lane: "Hedges", table: at.line, gap: null }] : [];
  return made;
}

// Outdated evidence: two real CP-2E handoffs, TransDigm FY2024 (as of 2024-09-30), one run.
const h3 = () => withHedgeEvents(fixtureEntry("CP-2E", retained("esg", "CP-2E-h3.md")));
const h4 = () => withHedgeEvents(fixtureEntry("CP-2E", retained("esg", "CP-2E-h4.md")));
// The synthetic proof handoff, written to the Deploy VII rate-shock grid.
const proof = () => fixtureEntry("CP-2E", retained("..", "..", "proof", "handoffs", "CP-2E.md"));

it("heads the rate sensitivity with the first amount and holds row qualifications off the card (h3)", () => {
  render(macroPage(h3()));
  const tile = tileNamed("Rate sensitivity"); // G-6 one region per card
  expect(tile.className).toMatch(/lg:col-span-12/);
  expect(within(tile).getByRole("heading")).toHaveTextContent(/^Rate sensitivity$/);
  // Fewer than three placed steps: a figure in words, never a bar.
  expect(within(tile).queryByRole("img")).toBeNull();
  expect(tile.querySelectorAll("[data-bar]")).toHaveLength(0);
  const steps = within(tile).getByRole("list", { name: "Rate sensitivity" });
  const rows = within(steps).getAllByRole("listitem");
  // Every row of the table, in its order, the first stated one as the headline.
  expect(rows).toHaveLength(5);
  const [head, comparison, issuer, , stress] = rows;
  if (!head || !comparison || !issuer || !stress) throw new Error("rows missing");
  expect(head).toHaveAttribute("data-headline");
  expect(within(head).getByText("+100 bp static annual borrowing-interest shock")).toBeVisible();
  expect(within(head).getByText("+$58m")).toHaveClass("text-h3");
  expect(within(head).getByText("annual cash interest")).toBeVisible();
  expect(within(head).queryByText(/Mechanical FCF change/)).toBeNull();
  expect(within(comparison).getByText("Historical FCF comparison")).toBeVisible();
  expect(
    within(issuer).getByText("Approximately +USD 30 million annual interest costs"),
  ).toBeVisible();
  expect(within(issuer).queryByText(/Smaller issuer case retained separately/)).toBeNull();
  // A stated gap is the one gap chip with its reason, its qualifier kept beside it.
  expect(within(stress).getByText("Not calculable")).toHaveClass("border-dashed");
  expect(within(stress).getByText("No supported cash-flow exposure base")).toBeVisible();
  expect(within(stress).queryByText(/No invented conversion/)).toBeNull();
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(
    within(tile).getByRole("cell", { name: "+USD 57.89 million annual cash interest" }),
  ).toBeVisible();
  expect(
    within(tile)
      .getAllByRole("link", { name: /^Source for / })
      .at(-1),
  ).toHaveAttribute("href", expect.stringContaining("#evidence/"));
});

it("heads h4 with its closing-portfolio cell in full and links each written case", () => {
  render(macroPage(h4()));
  const ladder = regionNamed("Rate sensitivity"); // G-6
  const rows = within(within(ladder).getByRole("list", { name: "Rate sensitivity" })).getAllByRole(
    "listitem",
  );
  expect(rows).toHaveLength(5);
  const [head, , component] = rows;
  if (!head || !component) throw new Error("rows missing");
  // Review 4, Q2: the first stated row heads the tile; its cell states two amounts, so it is the
  // cell in full, never the component that happens to state one.
  expect(head).toHaveAttribute("data-headline");
  expect(within(head).getByText("+100 bp, closing portfolio")).toBeVisible();
  expect(
    within(head).getByText(
      "USD +57.89 million annual cash-interest outflow; FCF USD -57.89 million before tax/interest-income effects",
    ),
  ).toHaveClass("text-h4");
  expect(within(head).queryByText(/3.08% of FY2024 FCF/)).toBeNull();
  expect(component).not.toHaveAttribute("data-headline");
  expect(within(component).getByText("+100 bp, identified receivables component")).toBeVisible();
  expect(within(component).getByText("+$5m annual interest outflow")).toBeVisible();
  expect(within(component).queryByText(/Included in, not additional to/)).toBeNull();
  expect(ladder.querySelectorAll("[data-headline]")).toHaveLength(1);
});

it("draws hedged against unhedged floating-rate debt as one bar of the two stated amounts (h3)", () => {
  render(macroPage(h3()));
  const tile = regionNamed(TITLES[1]); // G-6
  const figure = within(tile).getByRole("img");
  expect(figure).toHaveAccessibleName(
    /Hedged floating-rate debt USD 3,400 million.*Unhedged floating-rate debt USD 5,789 million/,
  );
  expect(within(figure).getByText("$3,400m")).toBeInTheDocument();
  expect(within(figure).getByText(/^\$5,789m/)).toBeInTheDocument(); // G-14: the written share follows it
  const hedged = figure.querySelector('[data-segment="hedged"]');
  // 3,400 of 9,189, worked by hand: 37.0008% of the bar.
  expect(parseFloat((hedged as HTMLElement).style.width)).toBeCloseTo(37.0008, 3);
  expect(within(tile).getByRole("heading")).toHaveTextContent(
    /^Hedged and unhedged floating-rate debt$/,
  );
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(within(tile).getByRole("row", { name: /^Gross floating-rate debt/ })).toHaveTextContent(
    "USD 9,189 million",
  );
});

it("keeps h4's compound gross cell and unread impact cells as text, never a number", () => {
  render(macroPage(h4()));
  const hedge = regionNamed(TITLES[1]); // G-6
  const figure = within(hedge).getByRole("img");
  expect(within(figure).getByText("$3,400m")).toBeInTheDocument();
  expect(within(hedge).queryByText(/9,189/)).toBeNull();
  fireEvent.click(within(hedge).getByRole("button", { name: "Table" }));
  expect(
    within(hedge).getByRole("cell", {
      name: "USD 9,189 million principal; USD 9,128 million carrying",
    }),
  ).toBeVisible();
  // Two amounts in one cell are never placed as a bar.
  const ladder = regionNamed("Rate sensitivity"); // G-6
  expect(ladder.querySelectorAll("[data-bar]")).toHaveLength(0);
});

it("states the foreign-share gap, lists the hedge terms without sources and the hedge dates", () => {
  render(macroPage(h3()));
  // G-6: the foreign-share slot read nothing, so it draws no card.
  expect(screen.queryByRole("region", { name: TITLES[4] })).toBeNull(); // G-6
  // Ruling vii: no note on what a run would need.
  expect(screen.queryByText(/supplied at run start/)).toBeNull();
  const terms = regionNamed("Hedge terms table"); // G-6 one region per card
  // G-14 (O-11): the terms are always open as a table, no disclosure to press.
  expect(terms.querySelector("details")).toBeNull(); // G-14
  expect(
    within(within(terms).getByRole("grid", { name: "Hedge terms table" })).getAllByRole(
      "gridcell",
      {
        name: "Three-month SOFR floor 2.00%; ceiling 3.50%",
      },
    ),
  ).toHaveLength(2); // G-14
  expect(within(terms).queryByText(/tdg-20240930/)).toBeNull();
  // The hedge dates take their own row, after the hedged split.
  const lane = regionNamed("Hedge dates"); // G-6
  expect(lane).toHaveClass("col-span-12");
  expect(regionNamed(TITLES[1]).compareDocumentPosition(lane)).toBe(
    // G-6
    Node.DOCUMENT_POSITION_FOLLOWING,
  );
  const dates = screen.getByRole("list", { name: "Hedge dates" });
  const rows = within(dates).getAllByRole("listitem");
  // All five dated rows are drawn: the first three in the lane, the other two behind its disclosure.
  expect(rows).toHaveLength(3);
  expect(rows[0]).toHaveTextContent("2023-03-31");
  const toggle = screen.getByRole("button", { name: "Show the other 2 dated rows" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("list", { name: "Hedge dates, the other dated rows" })).toBeNull();
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  const more = screen.getByRole("list", { name: "Hedge dates, the other dated rows" });
  expect(within(more).getAllByRole("listitem")).toHaveLength(2);
});

it("reads the hedge register by id where the canonical title does not match (h4)", () => {
  render(macroPage(h4()));
  const terms = regionNamed("Hedge terms table"); // G-6 one region per card
  expect(
    within(terms).getByRole("gridcell", { name: "Three-month Term SOFR cap 1.25%" }), // G-14: always open
  ).toBeVisible();
});

it("draws the rate-shock grid first when the handoff carries it, its two steps as stated figures", () => {
  render(macroPage(proof()));
  const tile = tileNamed("Rate sensitivity"); // G-6 one region per card
  expect(tile.className).toMatch(/lg:col-span-12/);
  // G-14: grouped bars per shock, before and after hedges, the change as a badge.
  const figure = within(tile).getByRole("list", { name: /^Added annual interest by rate shock/ }); // G-14
  const [first, second] = within(figure).getAllByRole("listitem");
  if (!first || !second) throw new Error("rate steps missing");
  expect(within(first).getByText("+100 bp")).toBeVisible();
  // D-18 / spec 1.2: money as whole millions (`463.996` US$m is `$464m`).
  expect(within(first).getByText("$8m")).toBeVisible();
  expect(within(first).getByText("$5m")).toBeVisible();
  expect(within(second).getByText("+200 bp")).toBeVisible();
  expect(within(second).getByText("$16m")).toBeVisible();
  expect(within(tile).getByRole("heading")).toHaveTextContent(/^Rate sensitivity$/);
  expect(within(second).queryByRole("img")).toBeNull(); // G-14: no badge without an after figure
  expect(within(second).getByRole("link", { name: "Source for +200 bp" })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
  expect(within(second).getByText("No hedge sensitivity retained")).toBeVisible(); // G-14
  expectOrder(["All-in cover", "Foreign-currency share", "Macro and hedging view"]); // G-6
  // proof T2F.4 writes "USD 300m" / "USD 500m": read as written, one bar of the two.
  const hedge = regionNamed(TITLES[1]); // G-6
  const bar = within(hedge).getByRole("img");
  expect(within(bar).getByText("$300m")).toBeInTheDocument();
  expect(within(bar).getByText(/^\$500m/)).toBeInTheDocument(); // G-14: · 62.5% follows
  expect(regionNamed("Hedge terms")).toBeVisible(); // G-6
});

it("draws no foreign-currency share card for the module's own FX limitation", () => {
  const made = entry(
    "CP-2E",
    [],
    [
      tableSection(
        "Gaps",
        table(
          10,
          ["Gap", "Severity", "Affected analysis", "Effect", "Remediation", "Source"],
          [
            [
              "G1",
              "High",
              "FX register",
              "Currency split by entity was not disclosed.",
              "Ask",
              "Memo",
            ],
          ],
        ),
      ),
      hedgingRegister(20),
    ],
  );
  render(macroPage(made));
  // G-5, G-14: no figure written, so no card; the limitation travels by the unfilled-slot path.
  expect(screen.queryByRole("region", { name: TITLES[4] })).toBeNull(); // G-5, G-14
  // G-6: the rate sensitivity slot read nothing, so it draws no card.
  expect(screen.queryByRole("region", { name: "Rate sensitivity" })).toBeNull(); // G-6
});

it("draws no slot card for a blocked module", () => {
  const stopped = entry("CP-2E", [], bottomLine("Not assessable: no debt schedule was supplied."));
  render(macroPage(stopped));
  expectOrder(TITLES.slice(0, -1)); // G-6
  for (const name of TITLES.slice(0, -1)) expect(screen.queryByRole("region", { name })).toBeNull(); // G-6
});

it("places a bar only for a cash impact that states one amount; a range or a qualified one is listed as written", () => {
  const made = entry(
    "CP-2E",
    [],
    [
      {
        heading: "T2F.5 — Sensitivity register",
        level: 4,
        line: 9,
        blocks: [
          table(
            10,
            ["Sensitivity", "Estimated Cash Impact", "Source"],
            [
              ["+100 bp SOFR", "USD 5 million to USD 8 million a year, before hedges", "S1"],
              ["+150 bp SOFR", "USD 9 million, about USD 7 million after hedges", "S1"],
              ["+175 bp SOFR", "USD 10 million – 12 million a year", "S1"],
              ["+200 bp SOFR", "USD 16 million a year", "S1"],
            ],
          ),
        ],
      },
    ],
  );
  render(macroPage(made));
  const tile = regionNamed("Rate sensitivity"); // G-6
  // One step states one amount: no ladder, and no row is promoted for parsing.
  expect(within(tile).queryByRole("img")).toBeNull();
  expect(tile.querySelectorAll("[data-bar]")).toHaveLength(0);
  const steps = within(tile).getByRole("list", { name: "Rate sensitivity" });
  const rows = within(steps).getAllByRole("listitem");
  expect(rows).toHaveLength(4);
  const impacts = [
    "+100 bp SOFRUSD 5 million to USD 8 million a year, before hedges",
    "+150 bp SOFRUSD 9 million, about USD 7 million after hedges",
    "+175 bp SOFRUSD 10 million – 12 million a year",
    "+200 bp SOFR$16m a year",
  ];
  for (const [index, impact] of impacts.entries()) {
    expect(rows[index]).toHaveTextContent(impact);
  }
  expect(rows[0]).toHaveAttribute("data-headline");
  // A range heads the tile whole, never its first amount alone in large type.
  expect(
    within(rows[0] as HTMLElement).getByText(
      "USD 5 million to USD 8 million a year, before hedges",
    ),
  ).toHaveClass("text-h4");
});

it("draws three or more stated steps as a ladder on one axis", () => {
  const made = entry(
    "CP-2E",
    [],
    [
      {
        heading: "T2F.5 — Sensitivity register",
        level: 4,
        line: 9,
        blocks: [
          table(
            10,
            ["Sensitivity", "Estimated Cash Impact", "Source"],
            [
              ["+100 bp SOFR", "USD 8 million", "S1"],
              ["+200 bp SOFR", "USD 16 million", "S1"],
              ["+300 bp SOFR", "USD 24 million", "S1"],
            ],
          ),
        ],
      },
    ],
  );
  render(macroPage(made));
  const tile = regionNamed("Rate sensitivity"); // G-6
  expect(within(tile).getByRole("img")).toHaveAccessibleName(
    // D-18 / spec 1.2: drawn money is compact; the bars keep the written cells for the checks.
    "Rate sensitivity: +100 bp SOFR: $8m; +200 bp SOFR: $16m; +300 bp SOFR: $24m.",
  );
  expect(
    [...tile.querySelectorAll("[data-bar]")].map((bar) => bar.getAttribute("data-bar")),
  ).toEqual(["USD 8 million", "USD 16 million", "USD 24 million"]);
});

it("keeps register ids and source names off the page on the real h4 handoff", () => {
  render(macroPage(h4()));
  const page = document.body.textContent;
  expect(page).not.toMatch(/\bT2F\.\d|tdg-20240930|CP-2E/);
});

it("keeps an unassigned chart gap and its written row under Records", () => {
  const made = h3();
  made.sections.push(
    tableSection(
      "Chart data: hedge coverage",
      table(5001, ["Period", "Amount"], [["FY2025", "Not supplied: no hedge notional by year"]]),
    ),
  );
  made.output.chartGaps = [
    { title: "Hedge coverage", table: 5001, gap: "no hedge notional by year" },
  ];
  render(macroPage(made));
  expect(screen.queryByRole("region", { name: "Hedge coverage" })).toBeNull();
  const records = within(regionNamed("Statements and records")); // G-6
  fireEvent.click(records.getByRole("button", { name: "Show records" }));
  fireEvent.click(records.getByRole("button", { name: /^Chart tables/ }));
  fireEvent.click(records.getByRole("button", { name: "Hedge coverage" }));
  expect(records.getByText(/no hedge notional by year/)).toBeVisible();
});

it("heads the tile with the first row that states a result, a stated gap before it kept as its chip", () => {
  const made = entry(
    "CP-2E",
    [],
    [
      {
        heading: "T2F.5 — Sensitivity register",
        level: 4,
        line: 9,
        blocks: [
          table(
            10,
            ["Sensitivity", "Estimated Cash Impact", "FCF / Liquidity Implication", "Source"],
            [
              ["+100 bp SOFR", "Not calculable: no floating base stated", "None", "S1"],
              ["+200 bp SOFR", "Approximately USD 16 million a year", "Before hedges", "S1"],
            ],
          ),
        ],
      },
    ],
  );
  render(macroPage(made));
  const tile = regionNamed("Rate sensitivity"); // G-6
  const [first, second] = within(
    within(tile).getByRole("list", { name: "Rate sensitivity" }),
  ).getAllByRole("listitem");
  if (!first || !second) throw new Error("rows missing");
  expect(first).toHaveAttribute("data-headline");
  expect(within(first).getByText("Approximately USD 16 million a year")).toHaveClass("text-h4");
  expect(within(first).queryByText("Before hedges")).toBeNull();
  expect(within(second).getByText("Not calculable")).toHaveClass("border-dashed");
  expect(within(second).getByText("No floating base stated")).toBeVisible();
  expect(tile.textContent).not.toMatch(/Not calculable:/);
});

it("draws no foreign share card when no share or limitation was supplied", () => {
  render(macroPage(proof()));
  // G-6: the foreign-share slot read nothing, so it draws no card.
  expect(screen.queryByRole("region", { name: TITLES[4] })).toBeNull(); // G-6
});

// Verbatim from the replayed TDG handoff's Gaps table (four columns, no FX register label); the
// hedge register is a minimal stand-in only so that the page has a register to draw.
it("draws no foreign-currency share card for the module's own currency gap, found by its words", () => {
  const made = entry(
    "CP-2E",
    [],
    [
      tableSection(
        "Gaps",
        table(
          10,
          ["Gap", "Why it matters", "Conclusion affected", "Severity"],
          [
            [
              "Issuer's +1 pp sensitivity of about USD 30 million against the method figure of USD 57.89 million, not reconciled",
              "Doubles or halves the rate sensitivity",
              "Rate sensitivity size; Moderate level holds either way",
              "Material",
            ],
            [
              "Hedges not mapped to named term loan tranches; swap all-in rates use a legacy 3.25% margin",
              "Linkage of hedge to debt rests on general wording",
              "Hedged amount of USD 3,400 million",
              "Minor",
            ],
            [
              "Invoicing currency of foreign-customer sales, cost currency split and cash by jurisdiction not stated",
              "FX mismatch cannot be built",
              "FX view relies on the issuer's 10% statement",
              "Minor",
            ],
            [
              "Environmental remediation accrual amount not read",
              "Remediation cash outflow unsized",
              "Remediation left unclassified",
              "Minor",
            ],
            [
              "No hedges disclosed beyond 2027-09-30 and no statement of plans to replace the 2025 expiries",
              "Future protection unknown",
              "Post-expiry sensitivity uses unchanged balances",
              "Minor",
            ],
            [
              "Hedge terms at later dates were not checked against the December 2024 quarterly report",
              "A new hedge after the as-of date would reduce the cliff",
              "Hedge cliff timing",
              "Minor",
            ],
            [
              "Use restriction",
              "These results describe rate, FX, input-cost and ESG sensitivity only; they are not a forecast of rates, a hedge recommendation or a covenant measure",
              "All conclusions",
              "Minor",
            ],
          ],
        ),
      ),
      hedgingRegister(40),
    ],
  );
  render(macroPage(made));
  expect(screen.queryByRole("region", { name: TITLES[4] })).toBeNull(); // G-5, G-14
});

// The whole replayed TDG CP-2E handoff, verbatim (fixtures/cp2e_tdg_replay.md).
it("draws no foreign-currency share card for the replayed handoff's own currency gap", () => {
  const whole = fixtureEntry(
    "CP-2E",
    path.resolve(import.meta.dirname, "fixtures", "cp2e_tdg_replay.md"),
  );
  render(macroPage(whole));
  expect(screen.queryByRole("region", { name: TITLES[4] })).toBeNull(); // G-5, G-14
});

it("keeps repeated basis-point shocks as dated cases with exact row traces", () => {
  const made = entry(
    "CP-2E",
    [],
    [
      tableSection(
        "T2F.5 — Rate sensitivity",
        table(
          20,
          ["Sensitivity", "Estimated Cash Impact"],
          [
            ["+100 bps at the cutoff", "USD 57.89m"],
            ["+100 bps after swap expiry", "USD 62.51m"],
            ["+100 bps after all hedges expire", "USD 91.89m"],
          ],
        ),
      ),
    ],
  );
  render(macroPage(made));
  const rate = within(regionNamed(TITLES[0])); // G-6
  expect(rate.queryByRole("img")).toBeNull();
  expect(rate.getByText("$92m")).toBeVisible();
  expect(
    rate.getByRole("link", { name: "Source for +100 bps after all hedges expire" }),
  ).toHaveAttribute("href", expect.stringMatching(/-24$/));
});

it("holds a floating-rate split whose exact stated gross amount conflicts", () => {
  const made = entry(
    "CP-2E",
    [],
    [
      tableSection(
        "T2F.4 — Floating-rate exposure",
        table(
          20,
          ["Metric", "Amount"],
          [
            ["Gross floating-rate debt", "USD 900m"],
            ["Hedged floating-rate debt", "USD 300m"],
            ["Unhedged floating-rate debt", "USD 500m"],
          ],
        ),
      ),
    ],
  );
  render(macroPage(made));
  const debt = within(regionNamed(TITLES[1])); // G-6
  expect(debt.queryByRole("img")).toBeNull();
  expect(debt.getByText(/do not reconcile/)).toBeVisible();
  fireEvent.click(debt.getByRole("button", { name: "Table" }));
  expect(debt.getByRole("cell", { name: "USD 900m" })).toBeVisible();
});

function floatingRateShare() {
  const made = entry(
    "CP-2E",
    [],
    [
      tableSection(
        "T2F.4 — Floating-rate exposure",
        table(
          20,
          ["Metric", "Amount"],
          [
            ["Gross floating-rate debt", "USD 800m"],
            ["Hedged floating-rate debt", "USD 300m"],
            ["Unhedged floating-rate debt", "USD 500m"],
            ["Unhedged debt percentage", "62.50%"],
          ],
        ),
      ),
    ],
  );
  return { ...made, output: { ...made.output, sha256: "e".repeat(64) } };
}

it("G-14: the unhedged share comes from the table the bar's amounts come from, with no Credit Implication column", () => {
  render(macroPage(floatingRateShare()));
  const debt = regionNamed(TITLES[1]);
  expect(debt.textContent).toMatch(/Unhedged\s*\$500m\s*·\s*62\.5%/);
  expect(debt.textContent).not.toMatch(/Hedged\s*\$300m[^A-Za-z]{0,12}37\.5%/);
});

it("U15-11 names the written unhedged share and labels each visible split once", () => {
  render(macroPage(floatingRateShare()));
  const debt = within(regionNamed(TITLES[1]));
  const figure = debt.getByRole("img");
  expect(figure).toHaveAccessibleName(/Hedged floating-rate debt USD 300m/u);
  expect(figure).toHaveAccessibleName(/Unhedged floating-rate debt USD 500m/u);
  expect(debt.getByText("$300m")).toBeVisible();
  expect(debt.getByText("$500m · 62.5%")).toBeVisible();
  expect(regionNamed(TITLES[1])).not.toHaveTextContent("37.5%");
  expect(debt.getByRole("link", { name: `Source for ${TITLES[1]}` })).toHaveAttribute(
    "href",
    `/report/run#evidence/run%2FCP-2E~${"e".repeat(64)}-20`,
  );
  expect.soft(figure).toHaveAccessibleName(/62\.50?%/u);
  expect.soft(debt.getAllByText("Hedged", { exact: true })).toHaveLength(1);
  expect.soft(debt.getAllByText("Unhedged", { exact: true })).toHaveLength(1);

  fireEvent.click(debt.getByRole("button", { name: "Table" }));
  expect(debt.getByRole("cell", { name: "USD 800m" })).toBeVisible();
});

it("keeps a hedge with an unplaced date, together with its trace", () => {
  const made = entry(
    "CP-2E",
    [],
    [
      tableSection(
        "Events: Hedges",
        table(20, EVENT_HEADERS, [
          ["2026", "year", "2025-01-02", "Hedge expiry", "Scheduled — expiry", "Filing", "Rates"],
          ["TBD", "unknown", "—", "Unplaced expiry", "Scheduled — expiry", "Filing", "Rates"],
        ]),
      ),
    ],
  );
  render(macroPage(made));
  const dates = within(regionNamed("Hedge dates")); // G-6
  expect(dates.getByText("Hedge expiry")).toBeVisible();
  expect(dates.getByRole("list", { name: /rows not placed/ })).toHaveTextContent("Unplaced expiry");
  expect(dates.getByRole("link", { name: "Source for Unplaced expiry" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-23$/),
  );
});

it("retains rate rows with different cash measurement periods as written", () => {
  const made = entry(
    "CP-2E",
    [],
    [
      tableSection(
        "T2F.5 — Rate sensitivity",
        table(
          20,
          ["Sensitivity", "Estimated Cash Impact"],
          [
            ["+100 bp SOFR", "USD 5 million a month"],
            ["+200 bp SOFR", "USD 60 million a year"],
            ["+300 bp SOFR", "USD 90 million a year"],
          ],
        ),
      ),
    ],
  );
  render(macroPage(made));
  const rate = within(regionNamed(TITLES[0])); // G-6
  expect(rate.queryByRole("img")).toBeNull();
  expect(rate.getByText("a month")).toBeVisible();
  expect(rate.getByText("$60m a year")).toBeVisible();
});

// D-18 / spec 1.2: a percentage is drawn at one place, half-up (3.0792553191... is 3.1%) and a
// multiple at two (3.0561224... is 3.06x). Figures already at reading precision keep the module's
// words, and the table view and the pane keep the written cell.
it("rounds a ratio written at calculation precision on the card and keeps the written cell", () => {
  render(macroPage(h3()));
  const tile = regionNamed("Rate sensitivity"); // G-6
  const list = within(tile).getByRole("list", { name: "Rate sensitivity" });
  expect(list).toHaveTextContent("interest burden 3.1% of historical FCF");
  expect(list).not.toHaveTextContent("3.0792553");
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(
    within(tile).getByRole("cell", {
      name: /interest burden 3\.0792553191489361702127659574468085106% of historical FCF/,
    }),
  ).toBeInTheDocument();
});

// D-18: "The written value stays in the trace drawer". A ladder has no row control, so the tile's
// pane carries every row as written.
it("keeps every written rate step in the pane of a ladder that draws them rounded", () => {
  const made = entry(
    "CP-2E",
    [],
    [
      {
        heading: "T2F.5 — Sensitivity register",
        level: 4,
        line: 9,
        blocks: [
          table(
            10,
            ["Sensitivity", "Estimated Cash Impact", "Source"],
            [
              ["+100 bp SOFR", "USD 8.40 million", "S1"],
              ["+200 bp SOFR", "USD 16.80 million", "S1"],
              ["+300 bp SOFR", "USD 25.20 million", "S1"],
            ],
          ),
        ],
      },
    ],
  );
  // A trace address names its handoff by a SHA-256.
  made.output.sha256 = "a".repeat(64);
  const { run } = leadProps(made);
  render(
    <PublishedTraceProvider
      snapshot={{ chips: {} } as Snapshot}
      folder={run.folder}
      entries={[made]}
      route="modules"
    >
      {macroPage(made)}
    </PublishedTraceProvider>,
  );
  const tile = regionNamed("Rate sensitivity"); // G-6
  expect(tile).toHaveTextContent("$17m");
  expect(tile).not.toHaveTextContent("16.80");
  fireEvent.click(within(tile).getByRole("button", { name: "Show sources for Rate sensitivity" }));
  const pane = screen.getByRole("dialog");
  fireEvent.click(within(pane).getByText(/^Written figures · /));
  for (const written of ["USD 8.40 million", "USD 16.80 million", "USD 25.20 million"])
    expect(within(pane).getByText(written)).toBeInTheDocument();
});

it("W-11: renders Hedge dates axis with As of rule separated below badge row and non-overlapping marks", () => {
  render(macroPage(h3()));
  const lane = regionNamed("Hedge dates");
  expect(within(lane).getByTestId("event-axis")).toBeVisible();
  expect(within(lane).getByText("As of 30 Sep 2024")).toBeVisible();
  const rule = lane.querySelector<HTMLElement>("[data-as-of-rule]");
  expect(rule?.parentElement?.parentElement).toHaveClass("top-11");
});
