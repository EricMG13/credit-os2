import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry } from "../../../publishedReport";
import { CapitalStructureView, capitalStructureLines } from "../../CapitalStructureView";
import { PublishedTraceProvider } from "../../PublishedTrace";
import { entry, section, table } from "../../overview/rows.fixture";
import { leadProps } from "../fixtures/load";

afterEach(cleanup);

const sp = (s: string) => s.split("|");
const sec = (heading: string, line: number, cols: string, rows: string) =>
  section(heading, line, table(line + 1, sp(cols), rows.split("\n").map(sp)));

function renderCapStructure(cp1: OutputEntry) {
  const b = leadProps(cp1);
  const snap = { ...b.snapshot, chips: {} };
  return render(
    <PublishedTraceProvider snapshot={snap} folder={b.run.folder} entries={[cp1]} route="modules">
      <CapitalStructureView lead={b} />
    </PublishedTraceProvider>,
  );
}

describe("CapitalStructureView reconciling lines, omitted units, and Facility register scroll (C-06)", () => {
  it("surfaces contra-debt and finance-lease carrying values in T4.18 when Principal is Not applicable without guessing m on omitted units", () => {
    const cols =
      "Instrument|Type|Carrying Value|Principal|Currency|Coupon or Margin|Maturity|Ranking";
    const rows = [
      "5.25% senior notes due 2029|Notes|505|505|USD|5.25%|2029-05-01|Senior secured",
      "Finance leases|Lease obligations|38|Not applicable|USD|6.50%|2030-01-01|Finance lease",
      "Unamortized deferred financing costs|Aggregate contra-debt, not an instrument|-25|Not applicable: contra-debt|USD|Not applicable|Not applicable|Not applicable",
    ].join("\n");
    const cp1 = entry("CP-1", [], [sec("T4.18 Debt instruments", 10, cols, rows)]);
    const { container } = renderCapStructure(cp1);

    expect(screen.getByRole("row", { name: /5\.25% senior notes due 2029/ })).toHaveTextContent(
      /505 USD/,
    );
    expect(screen.getByRole("row", { name: /^Finance leases/ })).toHaveTextContent(
      /38 USD \(carrying\)/,
    );
    expect(
      screen.getByRole("row", { name: /^Unamortized deferred financing costs/ }),
    ).toHaveTextContent(/-25 USD \(carrying\)/);
    // Standing 2026-11-25 ruling: omitted scale in Currency must NEVER be fabricated into $m / USDm.
    expect(container.textContent).not.toMatch(/\$505m|\$38m|\$25m|USDm/);
  });

  it("surfaces Debt principal to carrying value reconciliation rows alongside Debt stack and Net debt data, preserving unit fidelity", () => {
    const cp1 = entry(
      "CP-1",
      [],
      [
        sec(
          "Chart data: debt stack",
          10,
          "Facility|Ranking|Secured|Amount|Cumulative leverage|Reporting unit|Basis and limitation",
          "Term loans|1|Yes|3999|2.50|US$m|Principal basis",
        ),
        sec(
          "Debt principal to carrying value",
          20,
          "Period|Contractual principal|Reconciling items|Carrying value|Reporting unit|Basis and limitation",
          "FY2025|3999|13|4012|US$m|Add finance leases 38; subtract unamortized deferred financing costs 25; annual p145.",
        ),
        sec(
          "Net debt data",
          30,
          "Period|Gross debt|Cash|Net debt|Reporting unit|Basis and limitation",
          "FY2025|4012|497|3515|US$m|Carrying value debt less cash.",
        ),
      ],
    );
    expect(capitalStructureLines(cp1)).toContain(21);

    renderCapStructure(cp1);
    const group = screen.getByRole("rowgroup", { name: "Principal-to-carrying reconciliation" });
    const w = within(group);
    expect(w.getByRole("row", { name: /Contractual principal/ })).toHaveTextContent("$3,999m");
    expect(w.getByRole("row", { name: /Reconciling items/ })).toHaveTextContent(
      /\$13m.*Add finance leases 38; subtract unamortized deferred financing costs 25/,
    );
    expect(w.getByRole("row", { name: /Carrying total debt/ })).toHaveTextContent("$4,012m");
    const sources = w.getAllByRole("link", { name: "Source" });
    expect(sources).toHaveLength(3);
    for (const link of sources) expect(link.getAttribute("href")).toMatch(/-23$/);
    expect(screen.getByRole("row", { name: /^Cash/ })).toHaveTextContent("$497m");
  });

  it("never guesses m on Debt principal to carrying value when unit omits scale (USD) and falls back to Currency when Reporting unit is blank", () => {
    const cp1 = entry(
      "CP-1",
      [],
      [
        sec(
          "Chart data: debt stack",
          10,
          "Facility|Ranking|Secured|Amount|Cumulative leverage|Reporting unit|Basis and limitation",
          "Term loans|1|Yes|3999|2.50|USD|Principal basis",
        ),
        sec(
          "Debt principal to carrying value",
          20,
          "Period|Contractual principal|Reconciling items|Carrying value|Reporting unit|Currency|Basis and limitation",
          "FY2025|3999|-25|3974||USD|Subtract deferred financing costs 25.",
        ),
      ],
    );
    const { container } = renderCapStructure(cp1);
    expect(screen.getByRole("row", { name: /Contractual principal/ })).toHaveTextContent(
      "3,999 USD",
    );
    expect(screen.getByRole("row", { name: /Reconciling items/ })).toHaveTextContent("(25 USD)");
    expect(screen.getByRole("row", { name: /Carrying total debt/ })).toHaveTextContent("3,974 USD");
    expect(container.textContent).not.toMatch(/\$3,999m|\$3,974m|\$25m|USDm/);
  });

  it("falls back to Gross debt from Net debt data when Debt principal to carrying value is omitted", () => {
    const cp1 = entry(
      "CP-1",
      [],
      [
        sec(
          "Chart data: debt stack",
          10,
          "Facility|Ranking|Secured|Amount|Cumulative leverage|Reporting unit|Basis and limitation",
          "Term loans|1|Yes|3999|2.50|US$m|Principal basis",
        ),
        sec(
          "Net debt data",
          20,
          "Period|Gross debt|Cash|Net debt|Reporting unit|Basis and limitation",
          "FY2025|4012|497|3515|US$m|Gross carrying debt includes finance leases 38 and unamortized costs -25.",
        ),
      ],
    );
    renderCapStructure(cp1);
    expect(screen.getByRole("row", { name: /Carrying total debt/ })).toHaveTextContent("$4,012m");
    expect(screen.getByRole("row", { name: /^Cash/ })).toHaveTextContent("$497m");
  });

  it("prevents Facility register horizontal clipping via grid-cols-1, overflow-x-auto scrollRegion, min-w-max table, and non-wrapping headers", () => {
    const cols =
      "Instrument|Principal|Currency|Coupon or Margin|Maturity|Ranking|Reported EBITDA|Issuer-Adjusted EBITDA|Covenant EBITDA";
    const rows = "Term Loan B|1194|USD|Term SOFR + 175|2031-03-13|Senior secured|2.10|2.05|2.05";
    const cp1 = entry("CP-1", [], [sec("T4.18 Debt instruments", 10, cols, rows)]);
    renderCapStructure(cp1);

    const scroller = screen.getByRole("region", { name: "Multi-basis capital structure table" });
    const outer = scroller.parentElement as HTMLElement;
    expect(outer.className).toContain("grid-cols-1");
    expect(outer.className).toContain("min-w-0");

    expect(scroller.className).toContain("overflow-x-auto");
    expect(scroller.className).toContain("min-w-0");
    expect(scroller.className).toContain("max-w-full");

    const tableEl = within(scroller).getByRole("table");
    expect(tableEl.className).toContain("min-w-max");
    expect(tableEl.className).toContain("w-full");

    const headers = within(tableEl)
      .getAllByRole("columnheader")
      .filter((th) => th.getAttribute("scope") === "col");
    for (const th of headers) expect(th.className).toContain("whitespace-nowrap");

    const tlRow = within(tableEl).getByRole("row", { name: /Term Loan B/ });
    const rankingCell = within(tlRow).getByText("Senior secured").closest("td");
    expect(rankingCell?.className).toContain("whitespace-nowrap");
  });
});

it("bounds coupon and long ranking cells while keeping short ranks on one line", () => {
  const cols = "Instrument|Principal|Currency|Coupon or Margin|Maturity|Ranking";
  const longRank = "Senior secured on the principal facilities and subordinated on other assets";
  const rows = [
    `Term Loan A|1194|USD|Term SOFR + 175|2031-03-13|${longRank}`,
    "Term Loan B|800|USD|Term SOFR + 200|2032-03-13|Senior secured",
  ].join("\n");
  renderCapStructure(entry("CP-1", [], [sec("T4.18 Debt instruments", 10, cols, rows)]));

  const table = within(screen.getByRole("region", { name: "Multi-basis capital structure table" }));
  expect(table.getByRole("cell", { name: "Term SOFR + 175" })).toHaveClass(
    "max-w-64",
    "wrap-anywhere",
  );
  expect(table.getByRole("cell", { name: longRank })).toHaveClass(
    "min-w-40",
    "max-w-64",
    "wrap-anywhere",
  );
  expect(table.getByRole("cell", { name: "Senior secured" })).toHaveClass("whitespace-nowrap");
});

it("renders Liquidity as one string with one trace button carrying Cash and Undrawn context when sourced from different lines", () => {
  const base = entry(
    "CP-1",
    [],
    [
      sec(
        "T4.18 Debt instruments",
        10,
        "Instrument|Principal|Currency|Coupon or Margin|Maturity|Ranking",
        "Term Loan B|600|USD|SOFR + 325|2029-06-30|First lien",
      ),
      sec(
        "Net debt data",
        20,
        "Period|Gross debt|Cash|Net debt|Reporting unit|Basis and limitation",
        "FY2025|600|150|450|US$m|Balance sheet cash.",
      ),
      sec(
        "Coverage data",
        30,
        "Field|Period|Value|Unit|Basis",
        "undrawn committed facilities|FY2025|200|US$m|Revolving credit facility notes.",
      ),
    ],
  );
  const cp1: OutputEntry = { ...base, output: { ...base.output, sha256: "1".repeat(64) } };
  renderCapStructure(cp1);

  expect(screen.getByText("Cash $150m · Undrawn $200m")).toBeVisible();
  const liquidityItem = screen.getByText("Liquidity").closest("div");
  expect(liquidityItem).not.toBeNull();
  const liqScope = within(liquidityItem as HTMLElement);
  expect(liqScope.getAllByRole("button")).toHaveLength(1);
  const liquidityButton = liqScope.getByRole("button", { name: "Show sources for Liquidity" });

  const cashRow = screen.getByRole("row", { name: /^Cash/ });
  expect(within(cashRow).getByRole("button", { name: "Show sources for Cash" })).toBeVisible();

  fireEvent.click(liquidityButton);
  const dialog = screen.getByRole("dialog", { name: "Sources for Liquidity" });
  const pane = within(dialog);
  expect(pane.getByText("Cash $150m · Undrawn $200m")).toBeVisible();
  expect(pane.getByText("$150m")).toBeVisible();
  expect(pane.getByText("$200m")).toBeVisible();
  expect(pane.getByText("Revolving credit facility notes.")).toBeVisible();
  expect(pane.getByText("Balance sheet cash.")).toBeVisible();
  expect(pane.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-33$/),
  );
});

it("merges Cash basis and source references into Liquidity trace without duplicating identical strings", () => {
  const base = entry(
    "CP-1",
    [],
    [
      sec(
        "T4.18 Debt instruments",
        10,
        "Instrument|Principal|Currency|Coupon or Margin|Maturity|Ranking",
        "Term Loan B|600|USD|SOFR + 325|2029-06-30|First lien",
      ),
      sec(
        "Net debt data",
        20,
        "Period|Gross debt|Cash|Net debt|Reporting unit|Basis and limitation|Source|Evidence",
        "FY2025|600|150|450|US$m|Balance sheet cash excludes restricted cash.|annual.pdf, p. 45|cash-note.pdf, p. 2",
      ),
      sec(
        "Coverage data",
        30,
        "Field|Period|Value|Unit|Basis|Source",
        "undrawn committed facilities|FY2025|200|US$m|Revolving credit facility notes.|annual.pdf, p. 45",
      ),
    ],
  );
  const cp1: OutputEntry = { ...base, output: { ...base.output, sha256: "1".repeat(64) } };
  renderCapStructure(cp1);
  fireEvent.click(screen.getByRole("button", { name: "Show sources for Liquidity" }));
  const pane = within(screen.getByRole("dialog", { name: "Sources for Liquidity" }));
  expect(pane.getByText("Balance sheet cash excludes restricted cash.")).toBeVisible();
  expect(pane.getByText("Revolving credit facility notes.")).toBeVisible();
  expect(pane.getAllByText("annual.pdf, p. 45")).toHaveLength(1);
  expect(pane.getByText("cash-note.pdf, p. 2")).toBeVisible();
});
