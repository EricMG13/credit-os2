import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { markdownHandoff } from "./lead.fixture";
import { securityPage } from "./security.fixture";
import { regionNamed, tileNamed } from "../regionQueries";

afterEach(cleanup);

const COMPARISONS = `### Descriptive peer and benchmark evidence

| Comparator | Kind | Reference | Rank | Moody's | S&P | Fitch | Mat | Size | Size unit | YTM | 3Y DM | Δ vs reference | Quote date | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Loan index | Benchmark | Reference loan | Not supplied: aggregate | – | – | – | Not supplied: aggregate | – | – | 6.32 | 270 | -10 | 2025-03-31 | Test quote, line 8 |
| Peer loan | Peer | Reference loan | First lien | B1 | B+ | Not supplied: no Fitch rating | 2031-12-31 | 525 | EUR million | 5.91 | 243 | +17 | 2025-03-31 | Test quote, line 7 |
| Reference loan | Issuer | Reference loan | First lien | B1 | B+ | – | 2031-09-30 | 850 | EUR million | 6.08 | 260 | Not supplied: reference observation | 2025-03-31 | Test quote, line 6 |
| Zero peer | Peer | Reference loan | First lien | – | – | – | 2031-11-30 | 400 | EUR million | 6.08 | 260 | 0 | 2025-03-31 | Test quote, line 9 |
`;

const INSTRUMENTS = `### Instrument data

| Instrument | Period | Rank | Coupon | Margin | Margin index | Maturity | Size | Size unit | Price | Price basis | Yield | Yield basis | DM | DM tenor | Spread | Spread basis | Quote date | Moody's | S&P | Fitch | Fundamental | RV | Structural | Bucket | Rationale | Basis | Rating (DBRS) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Reference loan | 2025-03-31 | First lien | Not supplied: floating rate | 250 | EURIBOR | 2031-09-30 | 850 | EUR million | 99.25 | Bid | 6.08 | YTM | 260 | 3Y | Not supplied: no separate spread | – | 2025-03-31 | B1 | B+ | Not supplied: absent | Supportive | Unclear | Weak | Requires More Work | Indicative bid; no recovery basis | Test quote, line 6 | B (high) |
`;

function publish(comparables: string, asOf?: string, instruments = INSTRUMENTS, withTrace = false) {
  const text = `## Findings\n\n### Bottom line\n\nRequires more work.\n\n${comparables}\n${instruments}`;
  return render(
    securityPage(markdownHandoff("CP-3", text, { sha256: "a".repeat(64) }), asOf, withTrace),
  );
}

function comparisons() {
  return screen.getByRole("table", { name: /issuer reference minus comparator/ });
}

function plotTable() {
  const figure = screen.getByRole("figure", { name: "3Y DM against maturity" });
  fireEvent.click(within(figure).getByRole("button", { name: "Table" }));
  return within(figure).getByRole("table");
}

it("pins the explicit issuer and separates peer and benchmark rows with exact signed deltas", () => {
  publish(COMPARISONS);
  const table = comparisons();
  expect(regionNamed("Comparables table")).toHaveAttribute(
    // G-6
    "tabindex",
    "0",
  );
  expect(
    within(table)
      .getAllByRole("rowheader")
      .map((cell) => cell.textContent),
  ).toEqual([
    "Issuer reference",
    expect.stringContaining("Reference loan"),
    "Peers",
    expect.stringContaining("Peer loan"),
    expect.stringContaining("Zero peer"),
    "Benchmarks",
    expect.stringContaining("Loan index"),
  ]);
  for (const value of ["+17bps", "0bps", "–10bps"]) {
    const badge = within(table).getByText(value, { exact: true }).closest('[role="img"]');
    expect(badge).toBeVisible();
  }
  expect(within(table).getByText("€525m", { exact: true })).toBeInTheDocument();
  // Spec 1.2: a percentage is drawn at one place, half-up (5.91 is 5.9%).
  expect(within(table).getByText("5.9%", { exact: true })).toBeInTheDocument();
  expect(within(table).getByRole("columnheader", { name: "Fitch" })).toBeInTheDocument();
  const peer = within(table).getByRole("row", { name: /Peer loan/ });
  expect(within(peer).getByText("Not stated")).toHaveClass("sr-only");
  expect(within(peer).getByRole("link", { name: "Source for Peer loan" })).toBeInTheDocument();
  expect(table.textContent).not.toContain("Test quote");
});

it("draws the signed reference delta once at whole-bp precision and traces the written row", () => {
  const input = COMPARISONS.replace("243 | +17 |", "242.5000 | +17.5000 |")
    .replace("270 | -10 |", "270.5000 | -10.5000 |")
    .replace("260 | 0 |", "260 | 0.0000 |");
  publish(input, undefined, INSTRUMENTS, true);
  const table = comparisons();
  const column = within(table)
    .getAllByRole("columnheader")
    .findIndex((heading) => heading.textContent.startsWith("Δ vs reference"));
  for (const { rowName, rounded, arrow, written, quoteSource } of [
    {
      rowName: /Peer loan/,
      rounded: "+18bps",
      arrow: "up",
      written: "+17.5000",
      quoteSource: "Test quote, line 7",
    },
    {
      rowName: /Loan index/,
      rounded: "–11bps",
      arrow: "down",
      written: "-10.5000",
      quoteSource: "Test quote, line 8",
    },
    {
      rowName: /Zero peer/,
      rounded: "0bps",
      arrow: null,
      written: "0.0000",
      quoteSource: "Test quote, line 9",
    },
  ]) {
    const row = within(table).getByRole("row", { name: rowName });
    const delta = within(row).getAllByRole("cell")[column - 1];
    if (!delta) throw new Error("Missing reference delta column");
    const badge = within(delta).getByRole("img");
    expect(badge).toBeVisible();
    expect(badge).toHaveAccessibleName(/\d+\s*(?:bps|basis points)/);
    expect(badge).toHaveClass("bg-pastel-grey-fill");
    expect(delta.textContent.trim()).toBe(rounded);
    expect(badge.querySelector("[data-arrow]")?.getAttribute("data-arrow") ?? null).toBe(arrow);
    expect(delta.querySelector("[data-comparison-delta] i")).toBeNull();

    fireEvent.click(within(row).getByRole("button", { name: /Show sources for/ }));
    const trace = screen.getByRole("dialog");
    expect(trace).toHaveTextContent(written);
    expect(trace).toHaveTextContent("2025-03-31");
    expect(trace).toHaveTextContent(quoteSource);
    fireEvent.click(within(trace).getByRole("button", { name: "Close" }));
  }
  const issuer = within(table).getByRole("row", { name: /Reference loan/ });
  const referenceDelta = within(issuer).getAllByRole("cell")[column - 1];
  if (!referenceDelta) throw new Error("Missing issuer reference delta cell");
  expect(within(referenceDelta).getByText("Not stated")).toHaveClass("sr-only");
  expect(referenceDelta).toHaveTextContent(/^–Not stated$/u);
  expect(within(issuer).queryByRole("img")).toBeNull();
  const source = within(issuer).getByRole("button", { name: "Show sources for Reference loan" });
  expect(source).toHaveAttribute("data-trace-state", "gap");
  fireEvent.click(source);
  const trace = screen.getByRole("dialog");
  const limitations = within(trace).getByRole("region", { name: "Limitations" });
  const gap = within(limitations).getByText("Reference loan · Δ vs reference").closest("li");
  if (!gap) throw new Error("Missing issuer reference delta gap");
  expect(
    within(gap).getByText("Not supplied: reference observation", { exact: true }),
  ).toBeVisible();
});

it("switches the pinned issuer, its table rows, deltas and scatter to the exact reference", () => {
  const another = `| Other benchmark | Benchmark | Other loan | – | – | – | – | 2033-05-31 | – | – | 7.55 | +425 | -15 | 2025-03-31 | Quote 15 |
| Other peer | Peer | Other loan | First lien | Ba3 | BB- | – | 2033-06-30 | 325 | GBP million | 4.95 | -90 | +500 | 2025-03-31 | Quote 14 |
| Other loan | Issuer | Other loan | First lien | B1 | B+ | – | 2033-04-30 | 570 | GBP million | 6.85 | +410 | Not supplied: reference observation | 2025-03-31 | Quote 13 |
`;
  const origin = INSTRUMENTS.split("\n").find((line) => line.startsWith("| Reference loan |"));
  if (!origin) throw new Error("reference instrument missing");
  const otherOrigin = origin
    .replace("Reference loan", "Other loan")
    .replace("2031-09-30", "2033-04-30")
    .replace("850 | EUR million", "570 | GBP million")
    .replace("6.08 | YTM", "6.85 | YTM")
    .replace("260 | 3Y", "+410 | 3Y");
  publish(COMPARISONS + another, undefined, INSTRUMENTS + otherOrigin);
  const selector = screen.getByRole("combobox", { name: "Reference instrument" });
  expect(selector).toHaveValue("Reference loan");
  const table = comparisons();
  expect(within(table).queryByText("Other peer")).not.toBeInTheDocument();
  expect(within(table).getByText("+17bps", { exact: true })).toBeVisible();
  expect(within(plotTable()).getByText("Peer loan")).toBeInTheDocument();

  fireEvent.change(selector, { target: { value: "Other loan" } });
  expect(
    within(table)
      .getAllByRole("rowheader")
      .map((cell) => cell.textContent),
  ).toEqual([
    "Issuer reference",
    expect.stringContaining("Other loan"),
    "Peers",
    expect.stringContaining("Other peer"),
    "Benchmarks",
    expect.stringContaining("Other benchmark"),
  ]);
  for (const value of ["£325m", "+410", "-90", "+425", "+500bps", "–15bps"]) {
    expect(within(table).getByText(value, { exact: true })).toBeInTheDocument();
  }
  const plotted = plotTable();
  expect(within(plotted).queryByText("Peer loan")).not.toBeInTheDocument();
  expect(within(plotted).getByText("+410", { exact: true })).toBeInTheDocument();
  expect(within(plotted).getByText("-90", { exact: true })).toBeInTheDocument();
  expect(within(plotted).getAllByRole("link", { name: /Source for/ })).toHaveLength(3);
});

it.each([
  [
    "another reference",
    COMPARISONS.replace("| Peer | Reference loan |", "| Peer | Old loan |"),
    "2025-03-31",
    "+17",
  ],
  [
    "another observation date",
    COMPARISONS.replace("243 | +17 | 2025-03-31", "243 | +17 | 2025-03-30"),
    "2025-03-31",
    "+17",
  ],
  [
    "conflicting signed difference",
    COMPARISONS.replace("243 | +17 |", "243 | -17 |"),
    "2025-03-31",
    "-17",
  ],
  [
    "malformed double sign",
    COMPARISONS.replace("243 | +17 |", "277 | +-17 |"),
    "2025-03-31",
    "+-17",
  ],
  ["future quote", COMPARISONS, "2025-03-30", "+17"],
])("preserves text but withholds the peer badge for %s", (_label, input, asOf, stated) => {
  publish(input, asOf);
  const peer = within(comparisons()).getByRole("row", { name: /Peer loan/ });
  expect(within(peer).getByText(stated, { exact: true })).toBeInTheDocument();
  expect(within(peer).queryByRole("img")).toBeNull();
});

it("keeps an unknown written reference visible and excludes its peer from the scatter", () => {
  publish(COMPARISONS.replace("| Peer | Reference loan |", "| Peer | Old loan |"));
  const peer = within(comparisons()).getByRole("row", { name: /Peer loan/ });
  expect(within(peer).getByText("Reference Old loan")).toBeInTheDocument();
  expect(within(plotTable()).queryByText("Peer loan")).not.toBeInTheDocument();
});

it.each(["Not supplied: source unavailable", "Not supplied by the data provider"])(
  "keeps a written delta but withholds its badge and scatter point without a peer source (%s)",
  (source) => {
    publish(COMPARISONS.replace("Test quote, line 7", source));
    const peer = within(comparisons()).getByRole("row", { name: /Peer loan/ });
    expect(within(peer).getByText("+17", { exact: true })).toBeInTheDocument();
    expect(within(peer).queryByRole("img")).toBeNull();
    expect(within(plotTable()).queryByText("Peer loan")).not.toBeInTheDocument();
  },
);

it.each([
  ["missing cutoff", COMPARISONS, ""],
  ["invalid cutoff", COMPARISONS, "2025-02-30"],
  ["missing issuer source", COMPARISONS.replace("Test quote, line 6", "–"), "2025-03-31"],
  ["missing source column", COMPARISONS.replace(" | Source |", " | Notes |"), "2025-03-31"],
])("keeps the comparable rows without marks for a %s", (_label, input, asOf) => {
  publish(input, asOf);
  expect(within(comparisons()).getByText("+17", { exact: true })).toBeInTheDocument();
  expect(within(comparisons()).queryByRole("img")).toBeNull();
  expect(screen.queryByRole("figure", { name: "3Y DM against maturity" })).not.toBeInTheDocument();
});

it.each([
  ["another tenor", INSTRUMENTS.replace("260 | 3Y", "260 | 5Y")],
  ["an unlabeled tenor", INSTRUMENTS.replace("260 | 3Y", "260 | –")],
  ["a conflicting DM", INSTRUMENTS.replace("260 | 3Y", "261 | 3Y")],
  ["a conflicting maturity", INSTRUMENTS.replace("2031-09-30", "2032-09-30")],
  ["a conflicting date", INSTRUMENTS.replace("2025-03-31 | B1", "2025-03-30 | B1")],
  [
    "an assessment after the cutoff",
    INSTRUMENTS.replace("2025-03-31 | First lien", "2025-04-01 | First lien"),
  ],
  [
    "a quote after its assessment",
    INSTRUMENTS.replace("2025-03-31 | First lien", "2025-03-30 | First lien"),
  ],
  ["a blank identity", INSTRUMENTS.replace("| Reference loan |", "| |")],
  ["a different identity", INSTRUMENTS.replace("| Reference loan |", "| Reference loan (old) |")],
  ["a malformed identity header", INSTRUMENTS.replace("| Instrument |", "| Security |")],
  ["an absent instrument register", ""],
  [
    "a missing origin basis",
    INSTRUMENTS.replace("Test quote, line 6", "Not supplied: quote unavailable"),
  ],
  ["two origins", INSTRUMENTS + (INSTRUMENTS.trimEnd().split("\n").at(-1) ?? "")],
])(
  "keeps authored comparisons but withholds marks for %s in Instrument data",
  (_label, instruments) => {
    publish(COMPARISONS, undefined, instruments);
    const table = comparisons();
    expect(within(table).getByText("+17", { exact: true })).toBeInTheDocument();
    expect(
      within(table).getByRole("link", { name: "Source for Reference loan" }),
    ).toBeInTheDocument();
    expect(within(table).queryByRole("img")).toBeNull();
    expect(
      screen.queryByRole("figure", { name: "3Y DM against maturity" }),
    ).not.toBeInTheDocument();
  },
);

it("keeps each named rating agency in its own column in a retained typed register", () => {
  const split = COMPARISONS.trimEnd().split("\n");
  const agency = split
    .map((line) => {
      if (line.startsWith("|---")) return line + "---|";
      if (line.startsWith("| Comparator")) return line + " Rating (DBRS) |";
      if (line.startsWith("| Peer loan")) return line + " B (high) |";
      return line.startsWith("|") ? line + " – |" : line;
    })
    .join("\n");
  publish(agency);
  const table = comparisons();
  const headings = within(table).getAllByRole("columnheader");
  const at = headings.indexOf(within(table).getByRole("columnheader", { name: "Rating (DBRS)" }));
  const peer = within(table).getByRole("row", { name: /Peer loan/ });
  expect(within(peer).getAllByRole("cell")[at - 1]).toHaveTextContent("B (high)");
  expect(within(peer).getByText("B+")).toBeInTheDocument();
  expect(within(peer).getByRole("img")).toHaveTextContent("+17bps");
});

it("retains two authored rows and traces when their display names share one scatter mark", () => {
  publish(COMPARISONS.replace("| Zero peer |", "| Peer loan |"));
  for (const table of [comparisons(), plotTable()]) {
    const sourceLinks = within(table).getAllByRole("link", { name: "Source for Peer loan" });
    expect(sourceLinks).toHaveLength(2);
    expect(sourceLinks[0]).not.toHaveAttribute("href", sourceLinks[1]?.getAttribute("href"));
  }
});

it("keeps an exact quote when the rounded tick extent would clip its mark", () => {
  publish(
    COMPARISONS.replace("6.08 | 260 | Not supplied", "6.08 | +300.00000000001 | Not supplied"),
    undefined,
    INSTRUMENTS.replace("260 | 3Y", "300.00000000001 | 3Y"),
  );
  expect(within(plotTable()).getByText("+300.00000000001", { exact: true })).toBeInTheDocument();
});

it("uses ruled placeholders as gaps with row traces", () => {
  const unknown = "Not supplied: no market observations";
  const comparables = COMPARISONS.split("\n").slice(0, 4).join("\n");
  const instruments = INSTRUMENTS.split("\n").slice(0, 4).join("\n");
  publish(
    `${comparables}\n| No comparable assessed | ${Array(13).fill(unknown).join(" | ")} | Review basis |\n`,
    undefined,
    `${instruments}\n| No instrument assessed | 2025-03-31 | ${Array(23).fill(unknown).join(" | ")} | Review basis | ${unknown} |\n`,
  );
  const compare = regionNamed("Comparables"); // G-6
  const matrix = regionNamed("Instrument matrix"); // G-6
  expect(within(compare).getByText("No market observations")).toBeVisible();
  expect(
    within(compare).getByRole("link", { name: "Source for No comparable assessed" }),
  ).toBeVisible();
  expect(within(compare).queryByRole("table")).not.toBeInTheDocument();
  expect(within(matrix).getByText("No market observations")).toBeVisible();
  expect(
    within(matrix).getByRole("link", { name: "Source for No instrument assessed" }),
  ).toBeVisible();
  expect(within(matrix).queryByRole("list")).not.toBeInTheDocument();
});

it("withholds marks when two issuer rows claim the same reference", () => {
  const issuer = COMPARISONS.split("\n").find((line) => line.includes("| Issuer |"));
  if (!issuer) throw new Error("reference row missing");
  publish(COMPARISONS + issuer.replace(/\| Reference loan \| Issuer/, "| Other loan | Issuer"));
  expect(within(comparisons()).queryByRole("img")).toBeNull();
  expect(screen.getByText(/No distinct, dated maturity and 3Y DM pairs/)).toBeInTheDocument();
});

it("uses the instrument terms and shows the written decision and rationale once", () => {
  publish(COMPARISONS);
  const matrix = tileNamed("Instrument matrix"); // G-6 one region per card
  for (const text of [
    "First lien",
    "EURIBOR 250 bp",
    "€850m",
    "99.25 points",
    // Spec 1.2: a percentage is drawn at one place, half-up (6.08 is 6.1%); bp levels as written.
    "6.1%",
    "260 bp",
    "B (high)",
    "Supportive",
    "Unclear",
    "Weak",
    "Requires More Work",
  ]) {
    expect(within(matrix).getByText(text, { exact: true })).toBeInTheDocument();
  }
  const why = within(matrix).getByRole("button", { name: "Why Reference loan" });
  expect(why).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(why);
  expect(why).toHaveAttribute("aria-expanded", "true");
  expect(within(matrix).getByText("Indicative bid; no recovery basis")).toBeVisible();
  expect(matrix.textContent).not.toMatch(/Test quote|Floating rate/);
});

it("keeps a price quote qualifier readable and its citation in the row trace", () => {
  publish(COMPARISONS, undefined, INSTRUMENTS.replace("| Bid |", "| Bid (quotes.pdf p.4) |"), true);
  const matrix = tileNamed("Instrument matrix"); // G-6 one region per card
  expect(within(matrix).getByText("Bid price")).toBeInTheDocument();
  expect(matrix.textContent).not.toContain("quotes.pdf");
  fireEvent.click(within(matrix).getByRole("button", { name: /Show sources for Reference loan/ }));
  expect(screen.getByRole("dialog").textContent).toContain("Bid (quotes.pdf p.4)");
});

// Spec 1.2: a percentage at one place, half-up on the written text; a negative one in parentheses
// in a table (A-1) and with a minus sign elsewhere. The written value stays in the pane (D-18).
it("draws coupons and yields at one place, from the written decimal text", () => {
  publish(
    COMPARISONS.replace("5.91 | 243", "-0.25 | 243"),
    undefined,
    INSTRUMENTS.replace("Not supplied: floating rate | 250", "7.0500 | 250"),
  );
  const matrix = regionNamed("Instrument matrix"); // G-6
  expect(within(matrix).getByText("7.1%", { exact: true })).toBeInTheDocument();
  expect(within(comparisons()).getByText("(0.3%)", { exact: true })).toBeInTheDocument();
});

it.each([
  ["99", "99 points"],
  ["99.5", "99.5 points"],
  ["100", "100 points"],
  ["0", "0 points"],
  ["-99", "(99 points)"],
  ["+99", "+99 points"],
  ["0.001", "<0.01 points"],
  ["0.004", "<0.01 points"],
  ["-0.004", "(<0.01 points)"],
  ["+0.001", "<0.01 points"],
  ["0.000", "0.00 points"],
  ["-0.000", "0.00 points"],
  ["99.914%", "99.91%"],
  ["0.004%", "<0.01%"],
  ["-0.004%", "(<0.01%)"],
  ["(0.004%)", "(<0.01%)"],
  ["+99.915%", "+99.92%"],
  ["99.50 points", "99.50 points"],
  ["$93.80", "$93.80"],
])("draws the price %s as %s", (written, expected) => {
  publish(COMPARISONS, undefined, INSTRUMENTS.replace("| 99.25 |", `| ${written} |`));
  expect(within(tileNamed("Instrument matrix")).getByText(expected, { exact: true })).toBeVisible();
});

it("keeps the exact written price in the trace when the matrix rounds it", () => {
  publish(COMPARISONS, undefined, INSTRUMENTS.replace("| 99.25 |", "| 102.8571 |"), true);
  const matrix = within(tileNamed("Instrument matrix"));
  expect(matrix.getByText("102.86 points", { exact: true })).toBeVisible();
  fireEvent.click(matrix.getByRole("button", { name: /Show sources for Reference loan/ }));
  expect(screen.getByRole("dialog")).toHaveTextContent("102.8571");
});

it("U16-01 leads with the typed instrument recommendation before its comparisons", () => {
  publish(COMPARISONS);
  const recommendation = screen.getByRole("heading", { name: /^Recommendation by instrument$/u });
  const support = regionNamed("Comparables");
  expect(
    recommendation.compareDocumentPosition(support) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  const decisions = within(screen.getByRole("grid", { name: /^Instrument decisions$/u }));
  const reference = within(decisions.getByRole("row", { name: /^Reference loan\b/u }));
  expect(reference.getByText("Requires More Work", { exact: true })).toBeVisible();
  expect(reference.getByText("99.25", { exact: true })).toBeVisible();
  expect(reference.getByRole("link", { name: "Source for Reference loan" })).toHaveAttribute(
    "href",
    `/report/run#evidence/run%2FCP-3~${"a".repeat(64)}-20`,
  );
  const comparison = within(comparisons());
  for (const delta of ["+17bps", "0bps", "–10bps"]) {
    expect(comparison.getByText(delta, { exact: true })).toBeVisible();
  }
});
