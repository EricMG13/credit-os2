import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { securityPage } from "./security.fixture";
import { sectionsOf } from "./markdown.fixture";
import { regionNamed } from "../regionQueries";
import { compactComparison } from "./cp3";
import { securityComparables } from "./securityComparables";

afterEach(cleanup);

function handoff(markdown: string): OutputEntry {
  return {
    output: {
      module: "CP-3",
      id: "run/CP-3",
      label: "CP-3",
      sha256: "a".repeat(64),
      href: "CP-3.md",
    },
    sections: sectionsOf(markdown),
    selected: true,
  };
}

const row = (name: string) => {
  const decisions = regionNamed("Instrument decisions"); // G-6
  const found = within(decisions).getByRole("rowheader", { name }).closest("tr");
  if (!found) throw new Error(`missing row ${name}`);
  return found;
};

// The real run's section chain and Recommendation table, copied from the TransDigm FY2024 reference
// run (outdated evidence, shape only: apps/issuer-library/fixtures/shape-key.json and the review).
const REAL = `## Findings

### Bottom line

Requires more work: the secured paper is fairly priced against the subordinated notes.

### Recommendation

| Security group | Market level at 2024-09-30 (fair value, % of par) | Structural position | Recovery sensitivity | Relative value | Recommendation |
|---|---|---|---|---|---|
| Term loans (Tranches I, J, K, L) | 99.91% | Senior secured, pari passu with secured notes per filing labels | Moderate | Unclear | Requires More Work |
| Secured notes 2028–2033 (six series) | 101.40% to 105.80%; 103.50% aggregate | Senior secured | Moderate | Unclear | Requires More Work |
| 5.50% 2027 subordinated notes | 99.51% | Senior subordinated | High | Unclear | Requires More Work |
| 2029 subordinated notes (two series) | 96.67% and 97.20% | Senior subordinated | High | Unclear | Requires More Work |

### Relative value

The secured notes trade above par while the subordinated notes trade below it.

### Portfolio Fit

No mandate was supplied, so fit cannot be tested.

## Calculations

None.
`;

// The synthetic proof handoff's summary (proof/handoffs/CP-3.md).
const SYNTHETIC = `## Findings

### Bottom line

Neutral on the secured notes.

### Security decision summary

| Instrument | Market level (31 Mar 2025) | Rank | Relative value | Recommendation | Source |
| --- | --- | --- | --- | --- | --- |
| Synthetic secured notes | $93.80; yield 7.0100%, 7.01% rounded | First lien | Fair | Neutral | Filing p.1 |
| Synthetic unsecured notes | $88.10; yield 9.40% | Unsecured | Cheap | Preferred | Filing p.2 |
| Synthetic term loan | Not supplied: no loan observation | First lien | Unclear | Requires More Work | Filing p.3 |

## Calculations

All amounts USD millions unless stated; yields are percentages from last trades on 2025-03-31; differences in yield are percentage points, shown in bp.
`;

it("draws the real run's recommendation table as text: prices, not yields, so no bar", () => {
  render(securityPage(handoff(REAL)));
  const tile = regionNamed("Instrument decisions"); // G-6
  // F3: every column the module wrote, in its order, Recovery sensitivity included.
  expect(
    within(within(tile).getByRole("table"))
      .getAllByRole("columnheader")
      .map((cell) => cell.textContent),
  ).toEqual([
    "Security group",
    "Market level at 2024-09-30 (fair value, % of par)",
    "Structural position",
    "Recovery sensitivity",
    "Relative value",
    "Recommendation",
    "Source",
  ]);
  const secured = row("Secured notes 2028–2033 (six series)");
  expect(within(secured).getByText("101.40% to 105.80%; 103.50% aggregate")).toBeInTheDocument();
  expect(within(secured).getByText("Senior secured")).toBeInTheDocument();
  expect(within(secured).getByText("Moderate")).toBeInTheDocument();
  expect(within(row("5.50% 2027 subordinated notes")).getByText("High")).toBeInTheDocument();
  expect(within(secured).getByText("Requires More Work")).toBeInTheDocument();
  // Stated values are never labelled Not supplied; no column the module did not write is added.
  expect(within(secured).queryByText("Not supplied")).toBeNull();
  expect(within(tile).getByText("This page could not read a spread.")).toBeVisible();
  expect(within(row("Term loans (Tranches I, J, K, L)")).getByText("99.91%")).toBeInTheDocument();
  expect(tile.querySelectorAll("[data-bar]")).toHaveLength(0);
  expect(within(secured).getByRole("link", { name: /Source for Secured notes/ })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
  expect(within(tile).queryByRole("note")).toBeNull();
});

it("draws a stated yield-to-worst and spread as written, and no spread gap", () => {
  const stated = REAL.replace(
    "| Recovery sensitivity | Relative value | Recommendation |\n|---|---|---|---|---|---|",
    "| Recovery sensitivity | Yield to worst | Spread | Relative value | Recommendation |\n|---|---|---|---|---|---|---|---|",
  )
    .replace(
      "| Moderate | Unclear | Requires More Work |\n| Secured",
      "| Moderate | 6.4% | 250 bp | Unclear | Requires More Work |\n| Secured",
    )
    .replaceAll("| Moderate | Unclear |", "| Moderate | 6.1% | 220 bp | Unclear |")
    .replaceAll("| High | Unclear |", "| High | 8.2% | 410 bp | Unclear |");
  render(securityPage(handoff(stated)));
  const tile = regionNamed("Instrument decisions"); // G-6
  const loans = row("Term loans (Tranches I, J, K, L)");
  expect(within(loans).getByText("6.4%")).toBeInTheDocument();
  expect(within(loans).getByText("250 bp")).toBeInTheDocument();
  expect(
    within(row("Secured notes 2028–2033 (six series)")).getByText("220 bp"),
  ).toBeInTheDocument();
  expect(within(tile).getByRole("columnheader", { name: "Yield to worst" })).toBeInTheDocument();
  expect(within(tile).getByRole("columnheader", { name: "Spread" })).toBeInTheDocument();
  expect(within(tile).queryByText("Not supplied")).toBeNull();
  expect(within(tile).queryByText(/could not read a spread/)).toBeNull();
  // The card on a phone draws them too.
  const card = within(within(tile).getByRole("list", { name: "Instruments" }))
    .getAllByRole("listitem")
    .find((item) =>
      within(item).queryByRole("heading", { name: "Term loans (Tranches I, J, K, L)" }),
    );
  if (!card) throw new Error("missing card");
  expect(within(card).getByText("6.4%")).toBeInTheDocument();
  expect(within(card).getByText("250 bp")).toBeInTheDocument();
});

it("draws the yield bars where a last-trade yield reads, each against the largest", () => {
  render(securityPage(handoff(SYNTHETIC)));
  const secured = row("Synthetic secured notes");
  // Spec 1.2: a percentage is drawn at one place (7.0100 is 7.0%).
  expect(within(secured).getByText("7.0%")).toBeInTheDocument();
  expect(within(secured).getByText("Neutral")).toBeInTheDocument();
  expect(within(row("Synthetic unsecured notes")).getByText("Preferred")).toBeInTheDocument();
  const tile = regionNamed("Instrument decisions"); // G-6
  expect(tile.querySelectorAll("[data-bar]")).toHaveLength(2);
  const loan = row("Synthetic term loan");
  expect(loan.querySelector("[data-bar]")).toBeNull();
  expect(within(loan).getAllByText("No loan observation")).toHaveLength(2);
  expect(within(loan).queryByText(/Not supplied: /)).toBeNull();
  // A source cell is for the trace only.
  expect(within(tile).queryByText("Filing p.1")).toBeNull();
});

it("withholds the bars when the run's date is before the last trades", () => {
  render(securityPage(handoff(SYNTHETIC), "2025-03-30"));
  const tile = regionNamed("Instrument decisions"); // G-6
  expect(tile.querySelectorAll("[data-bar]")).toHaveLength(0);
  // Spec 1.2: a percentage is drawn at one place (7.0100 is 7.0%).
  expect(within(row("Synthetic secured notes")).getByText("7.0%")).toBeInTheDocument();
  expect(
    within(tile).getByText("No pair of comparable last trades is supplied for this run."),
  ).toBeInTheDocument();
});

it("states that the relative-value passage carries comparisons when no peer table exists", () => {
  render(securityPage(handoff(REAL)));
  // Prose stays in Analytical commentary, away from the comparables and instruments.
  expect(document.getElementById("module-slot-findings")).toBeNull();
  const commentary = within(regionNamed("Analytical commentary"));
  expect(commentary.getByRole("region", { name: "Relative value" })).toBeVisible();
  expect(commentary.getByRole("region", { name: "Portfolio Fit" })).toBeVisible();
  const peers = regionNamed("Comparables"); // G-6
  expect(within(peers).queryByRole("region", { name: "Relative value" })).toBeNull();
  expect(
    within(regionNamed("Instrument matrix")).queryByRole("region", { name: "Portfolio Fit" }),
  ).toBeNull();
  expect(
    within(peers).getByText(
      "No separate peer-level table is included; the module reports comparisons in its relative-value findings.",
    ),
  ).toBeVisible();
  expect(peers.textContent).not.toMatch(/could not read peer levels/);
  expect(peers.textContent).not.toMatch(/has no peer levels/);
});

it("keeps the same slots and shows gaps for a handoff without instrument data", () => {
  render(securityPage(handoff("## Findings\n\n### Bottom line\n\nNeutral.\n")));
  expect(
    within(regionNamed("Instrument matrix")).getByText(
      // G-6
      "This page could not read the instrument decisions.",
    ),
  ).toBeVisible();
  expect(
    within(regionNamed("Comparables")).getByText(
      // G-6
      "No peer-level table or relative-value findings are included in this module.",
    ),
  ).toBeVisible();
});

it("draws no slot card for a blocked module", () => {
  render(
    securityPage(
      handoff(
        "## Findings\n\n### Bottom line\n\nNot assessable: no market quotes were supplied. More.\n",
      ),
    ),
  );
  // G-6: slots that read nothing draw no card.
  expect(screen.queryByRole("region", { name: "Comparables" })).toBeNull(); // G-6
  expect(screen.queryByRole("region", { name: "Instrument matrix" })).toBeNull(); // G-6
  expect(screen.queryByRole("table")).toBeNull();
});

// Review 6, V4: a last trade the market level states as missing carries the module's reason.
it("gives a last-trade gap the market level's stated reason, never a bare chip", () => {
  render(securityPage(handoff(SYNTHETIC)));
  const loan = row("Synthetic term loan");
  expect(within(loan).queryByText("This page could not read a last trade.")).toBeNull();
  // The market level's reason, and the last trade's.
  expect(within(loan).getAllByText("No loan observation")).toHaveLength(2);
});

// Verbatim excerpt of the replayed TDG handoff: the matrix heading has no em dash, there is no
// decision summary or Recommendation table, and the peer levels sit under their own heading.
const REPLAY = `## Findings

### Bottom line

Requires more work.

### T3.6 Fundamental value matrix

All note amounts are carrying values; loan principal is a separately labelled identity check, never substituted for allocated carrying debt. All securities have Requires More Work selection status. Secured and subordinated classes are not pooled for spread comparison.

| Security / Issuer | Fundamental View | Relative-Value View | Structural / Recovery View | Final Matrix Bucket | Rationale | Evidence ID | Source |
|---|---|---|---|---|---|---|---|
| TransDigm Inc. Tranche I, USD, 2028-08-24 | Cash generation supportive; leverage/policy constrain | Unclear; quote not supplied | Senior secured; recovery unquantified | Requires More Work | Principal USD 1,871 million; SOFR +275 bp; do not infer missing price from J | F1–F7 | Financial foundation (CP-1); TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm.jsonl, page 59 |
| TransDigm Inc. Tranche J, USD, 2031-02-28; provisional sheet BL466719 Corp | Same issuer view | Unclear; bid/ask 100.00/100.13 points; YTM 6.2%; 3Y DM 247 bp; assigned 2024-09-30 | Senior secured; not ranked above secured notes by enforcement | Requires More Work | SOFR +250 bp and maturity agree; principal USD 3,632 million versus sheet size USD 3,641 million; exact identifier mapping not established | F1–F7; RV1–RV6 | TDG market quotes 2024-09-30.md, page 1; TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm.jsonl, page 59 |
| Revolver; securitization; finance leases; government advances | Relevant funding and competing claims, not quoted investment candidates | Unclear; investment market values not supplied | Separate receivables collateral; other relative priorities incomplete | No trade ranking | Facilities and asset-specific claims cannot be assumed freely purchasable; claim amounts remain in recovery table | F5–F7 | Financial foundation (CP-1); Legal & covenants (CP-4) |

### Descriptive peer and benchmark evidence

The comparisons retain the source's three-year discount-margin basis, not contractual margin or yield to worst. No loan-level average is calculated, and index observations are not individual peers.
Basis: TDG market quotes 2024-09-30.md, page 1

| Comparator and exact row identity | Terms and metric | Observation basis | J minus comparator | Interpretation and limitation | Source |
|---|---|---|---|---|---|
| StandardAero B1 / BL4793859 | 1L senior secured; Ba3/BB-; maturity 2031-10-31; YTM 5.6%; 3Y DM 193 bp | Assigned 2024-09-30; size USD 1,630 million | +54 bp | Closest indicated ratings; guarantee, covenants, reset/call basis and currency denomination not independently established | TDG market quotes 2024-09-30.md, page 1 |
| US Leveraged Loan Index Ba / I38940US | USD index; YTM 6.3%; 3Y DM 251 bp | Assigned 2024-09-30; aggregate, not a peer loan | -4 bp | Rating context only; index weighting, duration and collateral mix differ | TDG market quotes 2024-09-30.md, page 1 |
| Sector Ratings Average | Not supplied: no such block in the transcription | No observation | Not calculable: aggregate absent | No substitute aggregate or additional peer count invented | TDG market quotes 2024-09-30.md, page 1 |
`;

it("draws the matrix whatever its heading's dash and the peer levels the module wrote", () => {
  render(securityPage(handoff(REPLAY), undefined, true));
  expect(document.body.textContent).not.toMatch(/could not read the instrument decisions/);
  expect(document.body.textContent).not.toMatch(/could not read peer levels/);
  const matrix = regionNamed("Instrument matrix"); // G-6
  expect(within(matrix).getAllByText("Requires More Work").length).toBeGreaterThan(0);
  expect(within(matrix).getAllByText("No trade ranking").length).toBeGreaterThan(0);
  const peers = regionNamed("Comparables"); // G-6
  const table = within(peers).getByRole("table", { name: /J minus comparator/ });
  expect(within(table).getByRole("columnheader", { name: "J minus comparator" })).toBeVisible();
  const cells = within(within(table).getByRole("row", { name: /StandardAero B1/ })).getAllByRole(
    "cell",
  );
  expect(cells.slice(0, 9).map((cell) => cell.textContent)).toEqual([
    "1L senior secured",
    "–Not stated",
    "–Not stated",
    "–Not stated",
    "Oct-31",
    "$1,630m",
    "5.6%",
    "193 bp",
    "+54 bp",
  ]);
  const benchmarks = within(table).getByRole("rowgroup", { name: "Benchmarks" });
  expect(
    within(benchmarks).getByRole("rowheader", { name: /US Leveraged Loan Index Ba/ }),
  ).toBeInTheDocument();
  expect(within(benchmarks).getByText("251 bp", { exact: true })).toBeInTheDocument();
  expect(within(peers).getByText("Aggregate absent")).toBeInTheDocument();
  expect(within(peers).getByText(/No loan-level average is calculated/)).toBeInTheDocument();
  expect(peers.textContent).not.toMatch(/TDG market quotes|\.md|BL4793859|Ba3\/BB-/);
  expect(peers.querySelector("[data-comparison-delta]")).toBeNull();
  expect(screen.queryByRole("figure", { name: "3Y DM against maturity" })).not.toBeInTheDocument();

  const j = within(matrix)
    .getByRole("heading", { name: /TransDigm Inc. Tranche J/ })
    .closest("li");
  if (!j) throw new Error("Tranche J instrument row missing");
  expect(j).toHaveTextContent("provisional sheet");
  expect(j).not.toHaveTextContent("BL466719");
  fireEvent.click(within(j).getByText("Why", { exact: true }));
  expect(within(j).getByText(/exact identifier mapping not established/)).toBeVisible();
  fireEvent.click(within(peers).getByRole("button", { name: /Show sources for StandardAero B1/ }));
  const trace = screen.getByRole("dialog");
  expect(trace.textContent).toContain("StandardAero B1 / BL4793859");
  expect(trace.textContent).toContain("currency denomination not independently established");
});

it("does not split an older comparison table without explicitly labelled facts", () => {
  const generic = REPLAY.split("\n")
    .filter((line) => !line.startsWith("| US Leveraged Loan Index Ba"))
    .join("\n")
    .replace("maturity 2031-10-31; YTM 5.6%; 3Y DM 193 bp", "2031-10-31; 5.6%; 193 bp");
  render(securityPage(handoff(generic)));
  const peers = regionNamed("Comparables"); // G-6
  expect(within(peers).getByRole("columnheader", { name: "Terms and metric" })).toBeInTheDocument();
  expect(within(peers).getAllByText(/Ba3\/BB-; 2031-10-31; 5.6%; 193 bp/).length).toBeGreaterThan(
    0,
  );
});

it("leaves unavailable comparable ratings in the source row", () => {
  const markdown = `### Descriptive peer and benchmark evidence

| Comparator | Kind | Reference | Rank | Moody's | S&P | Fitch | Mat | Size | Size unit | YTM | 3Y DM | Δ vs reference | Quote date | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Karman B | Peer | Tranche J | First lien | Not supplied: #N/A N/A | B+ | Not supplied: no Fitch label | 2032-04-01 | 768 | USD million | 6.4 | 270 | Not supplied: no confirmed reference DM | 2024-09-30 | Test quote |
`;
  render(securityPage(handoff(markdown), undefined, true));
  const peers = within(regionNamed("Comparables"));
  expect(peers.queryByText(/#N\/A N\/A/)).toBeNull();
  const row = within(peers.getByRole("row", { name: /Karman B/ }));
  expect(
    row.getAllByText("Not stated").filter((node) => node.classList.contains("sr-only")),
  ).toHaveLength(3);
  fireEvent.click(row.getByRole("button", { name: /Show sources for Karman B/ }));
  expect(screen.getByRole("dialog")).toHaveTextContent("#N/A N/A");
});

const COMPARABLE_SCOPE = `### Descriptive peer and benchmark evidence

| Comparator | Kind | Reference | Rank | Moody's | S&P | Fitch | Mat | Size | Size unit | YTM | 3Y DM | Δ vs reference | Quote date | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tranche J | Issuer | Tranche J | First lien | B1 | B+ | – | 2031-02-28 | 3641 | USD million | 6.2 | 247 | – | 2024-09-30 | Test quote |
`;

it("gives the comparables table a width floor and wraps at word boundaries", () => {
  render(securityPage(handoff(COMPARABLE_SCOPE)));
  const table = within(regionNamed("Comparables table")).getByRole("table");
  const [layout] = document.getElementsByClassName("[&_.cs-mod-table-wrap_table]:table-fixed");
  expect(layout).toContainElement(table);
  expect(layout).toHaveClass(
    "[&_.cs-mod-table-wrap_table]:min-w-[58rem]",
    "[&_.cs-mod-table-wrap_th]:wrap-break-word",
    "[&_.cs-mod-table-wrap_td]:wrap-break-word",
  );
  expect(layout).not.toHaveClass("[&_.cs-mod-table-wrap_th]:wrap-anywhere");
  expect(layout).not.toHaveClass("[&_.cs-mod-table-wrap_td]:wrap-anywhere");
});

it.each([
  ["shared issuer fields", false],
  ["cloned issuer fields", true],
])("compacts a padded rating gap with %s", (_label, cloned) => {
  const data = securityComparables(handoff(COMPARABLE_SCOPE), "2024-09-30");
  const scope = data?.scopes[0];
  if (!data || !scope) throw new Error("Issuer comparison scope missing");
  scope.issuer.Fitch = "  #N/A N/A  ";
  if (cloned) scope.issuer = { ...scope.issuer };
  const compacted = compactComparison(data).scopes[0];
  expect(compacted?.issuer.Fitch).toBe("");
  expect(compacted?.rows[0]?.fields.Fitch).toBe("");
  expect(scope.issuer.Fitch).toBe("  #N/A N/A  ");
  if (!cloned) expect(compacted?.issuer).toBe(compacted?.rows[0]?.fields);
});

it("keeps a comparable's stated quote-date gap visible under its name", () => {
  const markdown = `### Descriptive peer and benchmark evidence

| Comparator | Kind | Reference | Rank | Moody's | S&P | Fitch | Mat | Size | Size unit | YTM | 3Y DM | Δ vs reference | Quote date | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tranche J | Issuer | Tranche J | First lien | B1 | B+ | – | 2031-02-28 | 3641 | USD million | 6.2 | 247 | – | 2024-09-30 | Test quote, line 6 |
| Peer loan | Peer | Tranche J | First lien | B1 | B+ | BB | 2031-12-31 | 525 | EUR million | 5.91 | 243 | +17 | Not supplied: no dated quote | Test quote, line 7 |
`;
  const data = securityComparables(handoff(markdown), "2024-09-30");
  if (!data) throw new Error("Comparables data missing");
  expect(compactComparison(data).scopes[0]?.rows[1]?.fields["Quote date"]).toBe(
    "Not supplied: no dated quote",
  );
  render(securityPage(handoff(markdown), "2024-09-30", true));
  const peerRow = within(regionNamed("Comparables")).getByRole("row", { name: /Peer loan/ });
  const header = within(peerRow).getByRole("rowheader");
  expect(header).toHaveTextContent("Not supplied");
  expect(header).toHaveTextContent("No dated quote");
});
