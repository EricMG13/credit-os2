import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { marketPage } from "./market.fixture";
import { markdownHandoff, tableLineOf } from "./lead.fixture";
import { sectionsOf } from "./markdown.fixture";
import { regionNamed, tileNamed } from "../regionQueries";

afterEach(cleanup);

/** The yield slot withholds its comparison for different quote bases: the message is drawn. */
function quoteBasesTile() {
  const tile = within(regionNamed("Yield against maturity")); // G-6
  expect(
    tile.getByText("The yields have different quote bases and cannot be compared here."),
  ).toBeVisible();
  return tile;
}

function withheldYieldTile() {
  const tile = quoteBasesTile();
  expect(tile.queryByRole("list", { name: "Instruments by maturity" })).toBeNull();
  return tile;
}

const handoff = (markdown: string, output: Record<string, unknown> = {}) =>
  markdownHandoff("CP-3D", markdown, output);
const lineOf = tableLineOf;

// No CP-3D handoff exists, real or synthetic: built from the launcher's owner table
// (src/deploy_workflow/owners/cpos_launch_tables.py, `Chart data: yield against maturity`) and the
// CP-3D method's T3E.5 header (docs/reuse/selected-methods/skills/CP-3D). Synthetic values.
const MARKET = `## Findings

### Bottom line

Synthetic: the market prices the subordinated notes wider than the secured notes.

### Chart data: yield against maturity

| Instrument | Maturity date | Yield | Spread | Quote date | Source class | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Synthetic secured notes 2028 | 2028-08-15 | 6.12 | 185 bp | 2025-03-31 | Last trade | % | Yield to maturity from last trades. |
| Synthetic subordinated notes 2027 | 2027-11-15 | 6.80 | Not supplied: no benchmark stated | 2025-03-28 | Last trade | % | Yield to maturity from last trades. |
| Synthetic term loan 2030 | 2030-03-22 | Not supplied: no loan quote in the files | Not supplied: no loan quote | 2025-03-31 | Evaluated price | % | Yield to maturity from last trades. |
| Synthetic senior notes 2031 | 2031-06-30 | 7.40 | 260 bp | 2025-03-31 | Last trade | % | Yield to maturity from last trades. |

### T3E.5 — Implied risk calculations

| security_id | model | horizon | recovery | discount/benchmark | implied default/loss/break-even | formula ID | limitation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Synthetic subordinated notes 2027 | Credit triangle | 3 years | 40% | Treasury curve | 4.2% a year break-even default | F-7 | A model-dependent break-even, not a probability |
`;

function market(markdown = MARKET) {
  return handoff(markdown, {
    charts: [
      {
        title: "Yield against maturity",
        table: lineOf(markdown, "Chart data: yield against maturity"),
        kind: "scatter",
        label: 0,
        date: 1,
        yield: 2,
        spread: 3,
        quoted: 4,
        source: 5,
        unit: "%",
        columns: [2],
      },
    ],
  });
}

/** The placed points, by instrument, with their positions as percent of the plot. */
const points = (figure: HTMLElement) =>
  [...figure.querySelectorAll<HTMLElement>("[data-point]")].map((point) => ({
    name: point.dataset.point,
    left: Number.parseFloat(point.style.left),
    bottom: Number.parseFloat(point.style.bottom),
  }));

it("draws each quoted instrument as a point on a true maturity-date axis, labelled as written", () => {
  render(marketPage(market()));
  const tile = regionNamed("Yield against maturity"); // G-6
  // Ruling (a): the title is the subject.
  expect(within(tile).getByRole("heading", { level: 3 })).toHaveTextContent(
    /^Yield against maturity$/,
  );
  const figure = within(tile).getByRole("img");
  expect(figure).toHaveAccessibleName(
    "Yield against maturity date, in %. Synthetic subordinated notes 2027 matures 2027-11-15 at 6.80%. Synthetic secured notes 2028 matures 2028-08-15 at 6.12%. Synthetic senior notes 2031 matures 2031-06-30 at 7.40%.",
  );
  const placed = points(figure);
  expect(placed.map((point) => point.name)).toEqual([
    "Synthetic subordinated notes 2027",
    "Synthetic secured notes 2028",
    "Synthetic senior notes 2031",
  ]);
  const [early, middle, late] = placed;
  // Later maturities sit further right; the 2028 and 2031 points are 2.9 years apart, the 2027 and
  // 2028 points 0.75 years, so the second gap is the wider one.
  expect(early?.left).toBeLessThan(middle?.left ?? 0);
  expect((late?.left ?? 0) - (middle?.left ?? 0)).toBeGreaterThan(
    2 * ((middle?.left ?? 0) - (early?.left ?? 0)),
  );
  // Higher yields sit higher: 7.40 above 6.80 above 6.12.
  expect(late?.bottom).toBeGreaterThan(early?.bottom ?? 0);
  expect(early?.bottom).toBeGreaterThan(middle?.bottom ?? 0);
  const key = within(tile).getByRole("list", { name: "Instruments by maturity" });
  expect(
    within(key)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual([
    "1Synthetic subordinated notes 2027Nov-276.8%",
    "2Synthetic secured notes 2028Aug-286.1%",
    "3Synthetic senior notes 2031Jun-317.4%",
  ]);
  expect(within(key).queryByText(/term loan/)).toBeNull();
  expect(within(figure).getByText("2028")).toBeInTheDocument();
  expect(within(figure).getByText("0")).toBeInTheDocument();
  expect(within(figure).queryByText(/term loan/)).toBeNull();
  // G13: every label is page text in CSS pixels, never SVG text a viewBox rescales.
  expect(tile.querySelector("svg text")).toBeNull();
  expect(figure.querySelector("path, polyline")).toBeNull();
});

it("keeps coincident yields legible and retains each tranche's exact source row", () => {
  const markdown = MARKET.replace(
    "| Synthetic senior notes 2031 | 2031-06-30 | 7.40 | 260 bp | 2025-03-31 | Last trade | % | Yield to maturity from last trades. |",
    `| Synthetic tranche A | 2030-06-30 | 7.0100 | 260 bp | 2025-03-31 | Last trade | % | Yield to maturity from last trades. |
| Synthetic tranche B | 2030-06-30 | 7.0100 | 261 bp | 2025-03-31 | Last trade | % | Yield to maturity from last trades. |
| Synthetic tranche C | 2030-06-30 | 7.01000 | 262 bp | 2025-03-31 | Last trade | % | Yield to maturity from last trades. |`,
  ).concat(`
### T3E.1 Security and observation register

| security_id | currency | quote_type |
| --- | --- | --- |
| Synthetic secured notes 2028 | USD | Last trade |
| Synthetic subordinated notes 2027 | USD | Last trade |
| Synthetic tranche A | USD | Last trade |
| Synthetic tranche B | USD | Last trade |
| Synthetic tranche C | USD | Last trade |
`);
  render(marketPage(market(markdown)));
  const tile = within(regionNamed("Yield against maturity"));
  const figure = tile.getByRole("img");
  const labelled = [...figure.querySelectorAll<HTMLElement>("[data-point]")].filter((point) =>
    point.textContent?.trim(),
  );
  const coordinates = labelled.map(({ style }) => `${style.left},${style.bottom}`);
  expect(new Set(coordinates).size).toBe(coordinates.length);

  const legend = within(tile.getByRole("list", { name: "Instruments by maturity" }));
  const observations = [
    ["Synthetic tranche A", "7.0100", "260 bp"],
    ["Synthetic tranche B", "7.0100", "261 bp"],
    ["Synthetic tranche C", "7.01000", "262 bp"],
  ] as const;
  for (const [instrument, yieldValue, spread] of observations) {
    expect(
      tile.getByRole("img", {
        name: (name) => name.includes(`${instrument} matures 2030-06-30 at ${yieldValue}%.`),
      }),
    ).toBe(figure);
    const row = legend.getByText(instrument, { exact: true }).closest("li");
    if (!row) throw new Error(`Missing observation for ${instrument}`);
    expect(within(row).getByText("7.0%", { exact: true })).toBeVisible();
    expect(row.querySelector("time")).toHaveAttribute("datetime", "2030-06-30");
    fireEvent.click(within(row).getByRole("button", { name: `Show sources for ${instrument}` }));
    const trace = screen.getByRole("dialog");
    for (const [field, value] of [
      ["Instrument", instrument],
      ["Maturity date", "2030-06-30"],
      ["Yield", yieldValue],
      ["Spread", spread],
      ["Quote date", "2025-03-31"],
      ["Source class", "Last trade"],
      ["Reporting unit", "%"],
    ] as const) {
      const label = within(trace).getByText(field, { selector: "dt", exact: true });
      const definition = label.nextElementSibling;
      expect(definition?.tagName).toBe("DD");
      expect(definition?.textContent).toBe(value);
    }
    fireEvent.click(within(trace).getByRole("button", { name: "Close" }));
  }

  fireEvent.click(tile.getByRole("button", { name: "Table" }));
  const table = tile.getByRole("table");
  for (const [instrument, yieldValue, spread] of observations) {
    const row = within(table).getByRole("row", { name: new RegExp(instrument) });
    for (const value of ["2030-06-30", yieldValue, spread]) {
      expect(within(row).getByRole("cell", { name: value, exact: true })).toBeVisible();
    }
  }
});

it("lists two quoted instruments as figures, with no date axis under three points", () => {
  const two = market();
  two.sections = sectionsOf(MARKET.replace(/\| Synthetic senior notes 2031 .*\n/, ""));
  render(marketPage(two));
  const tile = regionNamed("Yield against maturity"); // G-6
  expect(tile.querySelectorAll("[data-point]")).toHaveLength(0);
  expect(within(tile).queryByRole("img")).toBeNull();
  const list = within(tile).getByRole("list", { name: "Instruments by maturity" });
  expect(
    within(list)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual([
    "1Synthetic subordinated notes 2027Nov-276.8%",
    "2Synthetic secured notes 2028Aug-286.1%",
  ]);
  expect(within(tile).queryByText("2028")).toBeNull();
});

// Independent values specified from the R07 offline proof's northbridge-filing.txt, lines 5–6.
const R07 = `## Findings

### Bottom line

The synthetic notes have different yields by rank and maturity.

### Chart data: yield against maturity

| Instrument | Maturity date | Yield | Spread | Quote date | Source class | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Synthetic secured notes | 2030-06-30 | 7.0100 | Not supplied: no option-adjusted spread | 2025-03-31 | Last trade | % | Yield basis: YTM. Synthetic USD last trade (northbridge-filing.txt, line 5). |
| Synthetic unsecured notes | 2032-12-31 | 8.9000 | Not supplied: no option-adjusted spread | 2025-03-31 | Last trade | % | Yield basis: YTM. Synthetic USD last trade (northbridge-filing.txt, line 5). |
| Synthetic term loan | 2031-09-30 | Not supplied: the EUR bid is outside the USD last-trade comparison | 260 bp three-year DM | 2025-03-31 | Bid | % | The EUR bid and discount margin have separate bases (northbridge-filing.txt, line 6). |

### T3E.1 Security and observation register

| security_id | currency | quote_type |
| --- | --- | --- |
| Synthetic secured notes | USD | Last trade |
| Synthetic unsecured notes | USD | Last trade |
| Synthetic term loan | EUR | Bid |

### T3E.3 Issuer curve

| security_id | maturity/call date | spread/yield | seniority | curve residual | explanation status |
| --- | --- | --- | --- | --- | --- |
| Synthetic secured notes | 2030-06-30 | YTM 7.0100% | First lien | Not supplied: sample too small for a fitted curve | Dated level only |

### T3E.5 Implied loss and default

| security_id | model | horizon | recovery | discount/benchmark | implied default/loss/break-even | formula ID | limitation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Synthetic secured notes | Not applied | Not supplied: no default horizon | Not supplied: no recovery assumption | Not supplied: no benchmark | Not supplied: default estimate unsupported | Not applied | Source-reported yield only |
`;

it("shows only the comparable USD last trades and keeps their written precision in the trace", () => {
  render(marketPage(market(R07)));
  const yieldTile = within(regionNamed("Yield against maturity")); // G-6
  const placed = within(yieldTile.getByRole("list", { name: "Instruments by maturity" }));
  for (const value of ["7.0%", "8.9%", "Jun-30", "Dec-32"]) {
    expect(placed.getByText(value)).toBeVisible();
  }
  expect(yieldTile.queryByRole("img")).toBeNull();
  expect(yieldTile.queryByText(/6\.08|260 bp/u)).toBeNull();
  const unplaced = yieldTile.getByRole("list", { name: "Instruments not placed" });
  expect(unplaced).toHaveTextContent("The EUR bid is outside the USD last-trade comparison");

  const curve = within(yieldTile.getByRole("list", { name: "Issuer curve gaps" }));
  expect(curve.getByText(/sample too small for a fitted curve/)).toBeVisible();
  expect(yieldTile.queryByText(/could not read the issuer curve/)).toBeNull();
  fireEvent.click(curve.getByRole("button", { name: "Show sources for Issuer curve" }));
  const curveTrace = screen.getByRole("dialog");
  expect(curveTrace).toHaveTextContent("Not supplied: sample too small for a fitted curve");
  expect(curveTrace).toHaveTextContent("YTM 7.0100%");
  fireEvent.click(within(curveTrace).getByRole("button", { name: "Close" }));

  const implied = regionNamed("Market-implied default"); // G-6
  expect(implied).toHaveTextContent("Not applied");
  expect(implied).toHaveTextContent("No default horizon");
  expect(implied).toHaveTextContent("No recovery assumption");
  expect(implied).toHaveTextContent("Default estimate unsupported");
  expect(screen.getByRole("button", { name: "Market-implied default · gap" })).toBeVisible();

  const source = placed.getByRole("button", { name: "Show sources for Synthetic secured notes" });
  source.focus();
  expect(source).toHaveFocus();
  fireEvent.click(source);
  const trace = screen.getByRole("dialog");
  for (const value of ["7.0100", "2030-06-30", "Last trade", "northbridge-filing.txt, line 5"]) {
    expect(trace).toHaveTextContent(value);
  }
});

function unsecuredObservation(input: string, before: string, after: string) {
  return input.replace(/^\| Synthetic unsecured notes \| 2032-12-31 .*$/m, (row) =>
    row.replace(before, after),
  );
}

it("keeps yield figures and trace badges on one line within their rows", () => {
  const input = R07.replace("260 bp three-year DM", "Not supplied: no comparable spread");
  render(marketPage(market(input)));
  const tile = within(regionNamed("Yield against maturity"));
  const unplaced = within(tile.getByRole("list", { name: "Instruments not placed" })).getByRole(
    "listitem",
  );
  const curve = within(tile.getByRole("list", { name: "Issuer curve gaps" })).getByRole("listitem");
  const unplacedTrace = within(unplaced).getByRole("button", {
    name: "Show sources for Synthetic term loan",
  });
  expect(unplacedTrace).toHaveAttribute("data-trace-state", "gap");
  expect(unplacedTrace.querySelector("[data-count]")).toHaveAttribute("data-count", "2");

  const placed = within(tile.getByRole("list", { name: "Instruments by maturity" }));
  const implied = within(regionNamed("Market-implied default"));
  for (const row of [unplaced, curve]) expect(row).not.toHaveClass("flex-wrap");
  for (const yieldValue of ["7.0%", "8.9%"]) {
    expect(placed.getByText(yieldValue)).toHaveClass("whitespace-nowrap");
  }
  for (const trace of [
    unplacedTrace,
    within(curve).getByRole("button", { name: "Show sources for Issuer curve" }),
    ...placed.getAllByRole("button", { name: /Show sources for/ }),
    implied.getByRole("button", { name: "Show sources for Synthetic secured notes" }),
  ]) {
    expect(trace.closest("span.inline-flex")).toHaveClass("shrink-0", "whitespace-nowrap");
  }
});

const distinctCitation = unsecuredObservation(
  R07,
  "northbridge-filing.txt, line 5",
  "northbridge-filing.txt, lines 3 and 5",
);

it.each([
  ["with the typed observation register", distinctCitation],
  ["with the legacy chart alone", distinctCitation.replace(/### T3E\.1[\s\S]*?(?=### T3E\.3)/, "")],
])("keeps comparable USD yields when only the citation differs %s", (_, markdown) => {
  render(marketPage(market(markdown)));
  const tile = within(regionNamed("Yield against maturity")); // G-6
  const placed = within(tile.getByRole("list", { name: "Instruments by maturity" }));
  expect(placed.getByText("7.0%")).toBeVisible();
  expect(placed.getByText("8.9%")).toBeVisible();
  expect(tile.queryByText(/northbridge-filing/)).toBeNull();
  fireEvent.click(
    placed.getByRole("button", { name: "Show sources for Synthetic unsecured notes" }),
  );
  const trace = screen.getByRole("dialog");
  expect(trace).toHaveTextContent("8.9000");
  expect(trace).toHaveTextContent("northbridge-filing.txt, lines 3 and 5");
});

it("uses the authored typed yield basis when a row adds a liquidity qualification", () => {
  const markdown = unsecuredObservation(
    distinctCitation,
    "Synthetic USD last trade (northbridge",
    "Synthetic USD last trade. No observed size (northbridge",
  );
  render(marketPage(market(markdown)));
  const tile = within(regionNamed("Yield against maturity")); // G-6
  expect(tile.getByRole("list", { name: "Instruments by maturity" })).toHaveTextContent("8.9%");
  expect(tile.getByText(/No observed size/)).toBeVisible();
});

it("retains meaningful words inside a source-bearing legacy parenthetical", () => {
  const markdown = unsecuredObservation(
    distinctCitation.replace(/### T3E\.1[\s\S]*?(?=### T3E\.3)/, ""),
    "(northbridge-filing.txt, lines 3 and 5)",
    "(indicative bid from northbridge-filing.txt, lines 3 and 5)",
  );
  render(marketPage(market(markdown)));
  withheldYieldTile();
});

it.each([
  [
    "a quote qualification inside a source-bearing parenthetical",
    "(northbridge-filing.txt, lines 3 and 5)",
    "(indicative bid from northbridge-filing.txt, lines 3 and 5)",
    "indicative bid",
  ],
  ["a written quote type", "Synthetic USD last trade", "Synthetic USD bid", "Synthetic USD bid"],
  [
    "a written clean price",
    "Synthetic USD last trade",
    "Synthetic USD last trade. Clean price",
    "Clean price",
  ],
  [
    "a written dirty price",
    "Synthetic USD last trade",
    "Synthetic USD last trade. Dirty price",
    "Dirty price",
  ],
  [
    "a price qualification after liquidity wording",
    "Synthetic USD last trade",
    "Synthetic USD last trade. No observed size; dirty price",
    "dirty price",
  ],
])("does not let typed YTM erase %s", (_, before, after, qualification) => {
  const markdown = unsecuredObservation(distinctCitation, before, after);
  render(marketPage(market(markdown)));
  const tile = withheldYieldTile();
  expect(tile.queryByRole("img")).toBeNull();
  fireEvent.click(tile.getByRole("button", { name: "Table" }));
  const row = within(tile.getByRole("row", { name: /^Synthetic unsecured notes/ }));
  expect(row.getByRole("cell", { name: "8.9000" })).toBeVisible();
  expect(row.getByRole("cell", { name: "Last trade" })).toBeVisible();
  expect(row.getByRole("cell", { name: new RegExp(qualification, "i") })).toBeVisible();
  expect(tile.queryByText(/northbridge-filing/)).toBeNull();
  fireEvent.click(row.getByRole("button", { name: "Show sources for Synthetic unsecured notes" }));
  const trace = screen.getByRole("dialog");
  expect(trace).toHaveTextContent(qualification);
  expect(trace).toHaveTextContent("8.9000");
  expect(trace).toHaveTextContent("northbridge-filing.txt, lines 3 and 5");
});

it("does not compare a written clean price with a dirty price", () => {
  const clean = distinctCitation.replaceAll(
    "Synthetic USD last trade (",
    "Synthetic USD last trade. Clean price (",
  );
  render(marketPage(market(unsecuredObservation(clean, "Clean price", "Dirty price"))));
  withheldYieldTile();
});

it("does not treat a typed yield-basis difference as citation-only", () => {
  render(
    marketPage(
      market(unsecuredObservation(distinctCitation, "Yield basis: YTM", "Yield basis: YTC")),
    ),
  );
  withheldYieldTile();
});

function equivalentChartBasis(input: string) {
  return input.replace(
    "| 2025-03-31 | Bid | % | The EUR bid and discount margin have separate bases (northbridge-filing.txt, line 6). |",
    "| 2025-03-31 | Last trade | % | Yield basis: YTM. Synthetic USD last trade (northbridge-filing.txt, line 5). |",
  );
}

it.each([
  ["different chart source classes and typed bases", (input: string) => input],
  [
    "different typed currencies",
    (input: string) =>
      equivalentChartBasis(input).replace(
        "| Synthetic term loan | EUR | Bid |",
        "| Synthetic term loan | EUR | Last trade |",
      ),
  ],
  [
    "different typed quote types",
    (input: string) =>
      equivalentChartBasis(input).replace(
        "| Synthetic term loan | EUR | Bid |",
        "| Synthetic term loan | USD | Bid |",
      ),
  ],
] as const)("does not compare percent yields with %s", (_, basis) => {
  render(
    marketPage(
      market(
        basis(
          R07.replace(
            "Not supplied: the EUR bid is outside the USD last-trade comparison",
            "6.0800",
          ),
        ),
      ),
    ),
  );
  const tile = quoteBasesTile();
  expect(tile.queryByRole("img")).toBeNull();
  expect(tile.queryByRole("list", { name: "Instruments by maturity" })).toBeNull();
  fireEvent.click(tile.getByRole("button", { name: "Table" }));
  for (const name of ["6.0800", "7.0100", "8.9000", "260 bp three-year DM"])
    expect(tile.getByRole("cell", { name })).toBeVisible();
});

it.each([
  [
    "a near-match security",
    "| Synthetic secured notes | USD | Last trade |",
    "| Synthetic secured note | USD | Last trade |",
  ],
  [
    "a duplicate security",
    "| Synthetic unsecured notes | USD | Last trade |",
    "| Synthetic secured notes | USD | Last trade |",
  ],
])("withholds a comparison with %s in the observation register", (_, before, after) => {
  render(marketPage(market(R07.replace(before, after))));
  const tile = within(regionNamed("Yield against maturity")); // G-6
  expect(
    tile.getByText("A currency and quote type could not be matched to every yield."),
  ).toBeVisible();
  expect(tile.queryByRole("img")).toBeNull();
  expect(tile.queryByRole("list", { name: "Instruments by maturity" })).toBeNull();
});

it.each([
  ["source class", "| Last trade | % |", "| Bid | % |"],
  ["observation basis", "Yield to maturity from last trades.", "Yield to call."],
])("requires the written %s to agree on a legacy handoff", (_, before, after) => {
  render(marketPage(market(MARKET.replace(before, after))));
  const tile = quoteBasesTile();
  expect(tile.queryByRole("img")).toBeNull();
  expect(tile.queryByRole("list", { name: "Instruments by maturity" })).toBeNull();
});

it("opens the declared chart gap and its exact source from the yield slot", () => {
  const reason = "Not supplied: no contemporaneous observations in quotes.pdf page 4.";
  const markdown = `## Findings

### Bottom line

No market observations were established.

### Chart data: yield against maturity

| Instrument | Yield |
| --- | --- |
| Synthetic secured notes | Not supplied: no cutoff quote |
`;
  const line = lineOf(markdown, "Chart data: yield against maturity") + 2;
  render(
    marketPage(
      handoff(markdown, {
        chartGaps: [{ title: "Yield against maturity", gap: reason, table: line }],
      }),
    ),
  );
  const tile = within(regionNamed("Yield against maturity")); // G-6
  expect(tile.queryByText(/quotes\.pdf/)).toBeNull();
  const source = tile.getByRole("button", { name: /^Sources ·/ });
  fireEvent.click(source);
  const trace = screen.getByRole("dialog");
  expect(trace).toHaveTextContent(reason);
  expect(trace).toHaveTextContent(`Handoff line ${line.toString()}`);
});

it("keeps a withheld chart's records available without plotting them", () => {
  render(marketPage(handoff(MARKET)));
  const tile = within(regionNamed("Yield against maturity")); // G-6
  expect(tile.queryByRole("img")).toBeNull();
  expect(tile.queryByRole("list", { name: "Instruments by maturity" })).toBeNull();
  fireEvent.click(tile.getByText("The table as written"));
  expect(tile.getByRole("cell", { name: "6.12" })).toBeVisible();
});

it("lists an unquoted instrument with its reason and draws the issuer curve gap in its place", () => {
  render(marketPage(market()));
  const tile = regionNamed("Yield against maturity"); // G-6
  const unplaced = within(tile).getByRole("list", { name: "Instruments not placed" });
  const [loan] = within(unplaced).getAllByRole("listitem");
  if (!loan) throw new Error("one unplaced row");
  expect(within(loan).getByText("Synthetic term loan 2030")).toBeVisible();
  expect(within(loan).getByText("Not supplied")).toBeVisible();
  expect(within(loan).getByText("No loan quote in the files")).toBeVisible();
  // G7: no raw "X: Not supplied: reason".
  expect(tile.textContent).not.toMatch(/: Not supplied: /);
  expect(within(tile).getByText("This page could not read the issuer curve.")).toBeVisible();
  // Ruling vii: no method notes on the reader's page.
  expect(tile.textContent).not.toMatch(/No curve is drawn|methodology/);
});

it("gives spread and quote date in the table view, as written", () => {
  render(marketPage(market()));
  const tile = regionNamed("Yield against maturity"); // G-6
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(within(tile).getByRole("cell", { name: "185 bp" })).toBeVisible();
  expect(within(tile).getByRole("cell", { name: "2025-03-28" })).toBeVisible();
  expect(
    within(tile).getByRole("cell", { name: "Not supplied: no loan quote in the files" }),
  ).toBeVisible();
  // F15: the per-row unit and basis stay with their rows.
  expect(
    within(tile).getAllByRole("cell", { name: "Yield to maturity from last trades." }),
  ).toHaveLength(4);
  expect(within(tile).getByRole("columnheader", { name: "Reporting unit" })).toBeVisible();
  expect(
    within(tile)
      .getAllByRole("button", { name: /Show sources for/ })
      .at(-1),
  ).toBeVisible();
});

it("draws the market-implied default as written with its model and horizon", () => {
  const markdown = MARKET.replace(
    "| Synthetic subordinated notes 2027 | Credit triangle",
    "| Synthetic subordinated notes 2027, BL466719 Corp | Credit triangle",
  );
  render(marketPage(market(markdown)));
  const tile = regionNamed("Market-implied default"); // G-6
  expect(document.getElementById("module-slot-market-implied-default")?.parentElement).toHaveClass(
    "col-span-12",
  );
  expect(tile).not.toHaveTextContent("BL466719");
  expect(within(tile).getByText("Implied default/loss/break-even")).toBeVisible();
  expect(within(tile).getByText("Synthetic subordinated notes 2027 · 2")).toBeVisible();
  expect(within(tile).getByText("Credit triangle")).toBeVisible();
  expect(within(tile).getByText("3 years")).toBeVisible();
  expect(within(tile).getByText("4.2% a year break-even default")).toBeVisible();
  expect(within(tile).queryByText("F-7")).toBeNull();
  const source = within(tile).getByRole("button", {
    name: /sources for Synthetic subordinated notes/,
  });
  source.focus();
  fireEvent.click(source);
  const trace = screen.getByRole("dialog");
  for (const detail of [
    "BL466719 Corp",
    "Credit triangle",
    "3 years",
    "40%",
    "Treasury curve",
    "F-7",
    "4.2% a year break-even default",
    "A model-dependent break-even, not a probability",
  ])
    expect(trace).toHaveTextContent(detail);
});

it.each([
  ["missing", handoff("## Findings\n\n### Bottom line\n\nThin.\n"), "not in this run"],
  ["unreadable", handoff("", { parseError: "Could not read the handoff" }), "not in this run"],
  [
    "blocked",
    handoff("## Findings\n\n### Bottom line\n\nNot assessable: no market quotes were supplied.\n"),
    "no market quotes were supplied",
  ],
])(
  "draws no slot card and keeps the module's reason when the handoff is %s",
  (_, output, reason) => {
    render(marketPage(output));
    // G-6: a slot that read nothing draws no card. A blocked module's yield slot still draws its own
    // reason; its implied-default slot read nothing.
    expect(screen.queryByRole("region", { name: "Market-implied default" })).toBeNull(); // G-6
    if (reason === "not in this run") {
      expect(screen.queryByRole("region", { name: "Yield against maturity" })).toBeNull(); // G-6
    } else {
      const figure = regionNamed("Yield against maturity"); // G-6
      expect(figure).toHaveTextContent(reason);
      expect(within(figure).queryByRole("img")).toBeNull();
    }
    if (output.output.parseError)
      expect(screen.getByText(/output could not be read into sections/i)).toBeVisible();
  },
);

it("labels the earliest and latest maturity dates when the points fall within one year", () => {
  const near = MARKET.replace("| 2028-08-15 |", "| 2027-06-01 |")
    .replace("| 2027-11-15 |", "| 2027-08-01 |")
    .replace("| 2031-06-30 |", "| 2027-07-01 |");
  const made = market();
  made.sections = sectionsOf(near);
  render(marketPage(made));
  const figure = within(regionNamed("Yield against maturity")).getByRole(
    // G-6
    "img",
  );
  expect(within(figure).getByText("2027-06-01")).toBeInTheDocument();
  expect(within(figure).getByText("2027-08-01")).toBeInTheDocument();
  expect(within(figure).queryByText("2027")).toBeNull();
});

it("places no point when the yields are in more than one unit, and says so", () => {
  const mixed = MARKET.replace(
    "| 6.80 | Not supplied: no benchmark stated | 2025-03-28 | Last trade | % |",
    "| 680 | Not supplied: no benchmark stated | 2025-03-28 | Last trade | bp |",
  );
  const made = market();
  made.sections = sectionsOf(mixed);
  render(marketPage(made));
  const tile = regionNamed("Yield against maturity"); // G-6
  expect(tile.querySelectorAll("[data-point]")).toHaveLength(0);
  expect(within(tile).getByText("The yields are stated in more than one unit.")).toBeVisible();
  expect(within(tile).queryByText(/could not read the issuer curve/)).toBeNull();
  expect(within(tile).queryByText(/^Yield in/)).toBeNull();
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(within(tile).getByRole("cell", { name: "680" })).toBeVisible();
  expect(within(tile).getByRole("cell", { name: "6.12" })).toBeVisible();
});

it("gives a yield below zero its own reason, and draws no source reference in a reason line", () => {
  const made = market();
  made.sections = sectionsOf(
    MARKET.replace("| 6.80 |", "| -0.2 |").replace(
      "Not supplied: no loan quote in the files",
      "Not supplied: see loan_tape.xlsx row 4",
    ),
  );
  render(marketPage(made));
  const tile = regionNamed("Yield against maturity"); // G-6
  const unplaced = within(tile).getByRole("list", { name: "Instruments not placed" });
  expect(within(unplaced).getByText("Synthetic subordinated notes 2027")).toBeVisible();
  expect(within(unplaced).getByText("Stated yield below zero; not placed.")).toBeVisible();
  expect(tile.textContent).not.toMatch(/loan_tape/);
});

it("names an implied-risk row without a security by its place", () => {
  const made = market();
  made.sections = sectionsOf(
    MARKET.replace(
      "| Synthetic subordinated notes 2027 | Credit triangle |",
      "|  | Credit triangle |",
    ),
  );
  render(marketPage(made));
  const tile = regionNamed("Market-implied default"); // G-6
  expect(within(tile).getByText("Row 1")).toBeVisible();
  expect(within(tile).getByRole("button", { name: "Show sources for Row 1" })).toBeVisible();
});

// Review 4, Q6 and Q5: a long key above its value; the lone shorter tile takes the full row.
it("puts the implied default's long keys above their values, in a full row under the yields", () => {
  render(marketPage(market()));
  const tile = tileNamed("Market-implied default"); // G-6 one region per card
  const key = within(tile).getByText("Implied default/loss/break-even");
  expect(key.closest("dl")).toHaveClass("grid-cols-1");
  expect(tile).toHaveClass("lg:col-span-12");
  expect(tileNamed("Yield against maturity")).toHaveClass(
    // G-6
    "lg:col-span-12",
  );
  // Filled columns use the available row; a single estimate leaves no empty columns.
  expect(within(tile).getByRole("list", { name: "Market-implied default" })).toHaveClass(
    "grid-cols-[repeat(auto-fit,minmax(min(100%,20rem),1fr))]",
  );
});

it("trims leading whitespace on an implied-default header before capitalizing Implied", () => {
  const made = market();
  made.sections = made.sections.map((section) => ({
    ...section,
    blocks: section.blocks.map((block) =>
      block.type === "table" && block.headers.includes("implied default/loss/break-even")
        ? {
            ...block,
            headers: block.headers.map((header) =>
              header === "implied default/loss/break-even" ? " implied PD" : header,
            ),
          }
        : block,
    ),
  }));
  render(marketPage(made));
  const tile = tileNamed("Market-implied default");
  expect(within(tile).getByText("Implied PD", { exact: true }).textContent).toBe("Implied PD");
});
