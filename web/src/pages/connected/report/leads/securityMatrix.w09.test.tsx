import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { regionNamed } from "../regionQueries";
import { sectionsOf } from "./markdown.fixture";
import { proofHandoff } from "./proof.fixture";
import { securityPage } from "./security.fixture";

afterEach(cleanup);

function makeEntry(markdown: string): OutputEntry {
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

const QUOTE_GAP = "Not supplied: no market quotes were supplied for this run";
const RATING_GAP = "Not supplied: no agency ratings were supplied";

const UNQUOTED_MATRIX = `## Findings

### Bottom line

Senior secured instruments are preferred structurally; pricing is unestablished without quotes.

### Instrument data

| Instrument | Period | Rank | Coupon | Margin | Margin index | Maturity | Size | Size unit | Price | Price basis | Yield | Yield basis | DM | DM tenor | Spread | Spread basis | Quote date | Moody's | S&P | Fitch | Fundamental | RV | Structural | Bucket | Rationale | Basis |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5.875% Senior Secured Notes | 2026-09-30 | First lien | 5.875 | Not supplied: fixed coupon | Not supplied: fixed coupon | 2029-10-15 | 500 | USD million | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${RATING_GAP} | ${RATING_GAP} | ${RATING_GAP} | Supportive | Unclear | Senior secured | Neutral | Carry-only ranking without market quotes | Filing p. 59 |
| 6.125% Senior Unsecured Notes | 2026-09-30 | Senior unsecured | 6.125 | Not supplied: fixed coupon | Not supplied: fixed coupon | 2031-03-01 | 750 | USD million | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${RATING_GAP} | ${RATING_GAP} | ${RATING_GAP} | Supportive | Unclear | Subordinated to secured | Requires More Work | Unsecured ranking lacks pricing | Filing p. 60 |
| Term Loan B | 2026-09-30 | First lien | Not supplied: floating-rate loan | 225 | SOFR | 2030-06-30 | 1200 | USD million | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${RATING_GAP} | ${RATING_GAP} | ${RATING_GAP} | Supportive | Unclear | First lien collateral | Neutral | Floating facility unquoted | Filing p. 61 |
| Revolving Credit Facility | 2026-09-30 | First lien | Not supplied: floating-rate loan | 175 | SOFR | 2029-05-15 | 900 | USD million | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${QUOTE_GAP} | ${RATING_GAP} | ${RATING_GAP} | ${RATING_GAP} | Supportive | Unclear | First lien revolver | No trade ranking | Undrawn liquidity facility | Filing p. 62 |
`;

describe("CP-3 W-09: compact quote-empty rows and collapse shared missing-quote warning spam", () => {
  it("preserves InstrumentMatrix, ViewChips, BucketChip, and Why disclosure while compacting empty Market quote / Agency ratings blocks", () => {
    render(securityPage(makeEntry(UNQUOTED_MATRIX), "2026-09-30", true));
    const matrix = regionNamed("Instrument matrix");
    expect(matrix).toBeVisible();

    const quoteLists = within(matrix).getAllByRole("definition").length;
    expect(quoteLists).toBeGreaterThan(0);

    // Each row compacts its empty Market quote block to 1 <dt> ("Market quote") instead of 5 ("price", "Yield", "DM", "spread", "Quote date").
    const marketQuoteLists = Array.from(matrix.querySelectorAll('dl[aria-label="Market quote"]'));
    expect(marketQuoteLists).toHaveLength(4);
    for (const dl of marketQuoteLists) {
      const terms = Array.from(dl.querySelectorAll("dt")).map((dt) => dt.textContent.trim());
      expect(terms).toEqual(["Market quote"]);
      expect(dl.querySelector("dd")?.textContent.trim()).toBe("–Not supplied");
    }

    // Empty Agency ratings blocks compact cleanly too.
    const ratingLists = Array.from(matrix.querySelectorAll('dl[aria-label="Agency ratings"]'));
    expect(ratingLists).toHaveLength(4);
    for (const dl of ratingLists) {
      const terms = Array.from(dl.querySelectorAll("dt")).map((dt) => dt.textContent.trim());
      expect(terms).toEqual(["Agency ratings"]);
      expect(dl.querySelector("dd")?.textContent.trim()).toBe("–Not supplied");
    }

    // Keep BucketChip, ViewChips and the Why disclosure's chevron cue inside InstrumentMatrix.
    const matrixList = within(matrix).getByRole("list");
    expect(within(matrixList).getAllByText("Neutral")).toHaveLength(2);
    expect(within(matrixList).getAllByText("Requires More Work")).toHaveLength(1);
    const whys = Array.from(matrix.querySelectorAll("button[aria-expanded]")).filter((s) =>
      s.textContent.trim().startsWith("Why"),
    );
    expect(whys).toHaveLength(4);
    for (const trigger of whys) {
      expect(trigger.querySelector('svg[aria-hidden="true"]')).not.toBeNull();
    }
  });

  it("collapses repeated missing-quote warning badges into one quiet notice without per-row warning spam", () => {
    render(securityPage(makeEntry(UNQUOTED_MATRIX), "2026-09-30", true));
    const matrix = regionNamed("Instrument matrix");

    // One quiet section-level notice explaining the shared root cause once.
    const notice = within(matrix).getByRole("note");
    expect(notice).toHaveTextContent(/no market quotes were supplied/i);

    // Header trace button does not spam a huge gap count (e.g. 50 / 101).
    const headerButton = within(matrix).getByRole("button", {
      name: /Show sources for Instrument matrix/i,
    });
    const headerCount = headerButton.querySelector("[data-count]")?.getAttribute("data-count");
    expect(Number(headerCount ?? "1")).toBeLessThanOrEqual(2);

    // Row trace buttons do NOT carry repeated warning gap badges for the shared missing quotes/ratings.
    const rows = within(matrix).getAllByRole("listitem");
    expect(rows).toHaveLength(4);
    for (const row of rows) {
      const rowTrace = within(row).getByRole("button", { name: /^Show sources for / });
      expect(rowTrace).not.toHaveAttribute("data-trace-state", "gap");
    }

    // Opening a row's trace drawer still presents the row's written terms and Evidence link.
    fireEvent.click(
      within(rows[0] as HTMLElement).getByRole("button", {
        name: "Show sources for 5.875% Senior Secured Notes",
      }),
    );
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent("First lien");
    expect(within(dialog).getByRole("link", { name: "Open in Evidence" })).toBeVisible();
  });

  it("keeps distinct row-specific gap warning badges when rows do not share a single missing-quote cause", () => {
    const divergent = UNQUOTED_MATRIX.replace(
      `| 6.125% Senior Unsecured Notes | 2026-09-30 | Senior unsecured | 6.125 | Not supplied: fixed coupon | Not supplied: fixed coupon | 2031-03-01 | 750 | USD million | ${QUOTE_GAP}`,
      "| 6.125% Senior Unsecured Notes | 2026-09-30 | Senior unsecured | 6.125 | Not supplied: fixed coupon | Not supplied: fixed coupon | 2031-03-01 | 750 | USD million | Not supplied: bond quote withheld pending verification",
    );
    render(securityPage(makeEntry(divergent), "2026-09-30", true));
    const matrix = regionNamed("Instrument matrix");
    expect(within(matrix).queryByRole("note")).toBeNull();
    const rows = within(matrix).getAllByRole("listitem");
    expect(
      within(rows[1] as HTMLElement).getByRole("button", { name: /^Show sources for / }),
    ).toHaveAttribute("data-trace-state", "gap");
  });

  it("keeps individual Market quote fields when quotes are present", () => {
    render(securityPage(proofHandoff("CP-3"), "2025-03-31", true));
    const matrix = regionNamed("Instrument matrix");
    expect(within(matrix).queryByRole("note")).toBeNull();
    const firstQuoteList = matrix.querySelector('dl[aria-label="Market quote"]');
    expect(firstQuoteList).not.toBeNull();
    const terms = Array.from(firstQuoteList?.querySelectorAll("dt") ?? []).map((dt) =>
      dt.textContent.trim(),
    );
    expect(terms).toContain("Last price");
    expect(terms).toContain("Quote date");
  });

  it("retains row-specific non-quote gap warning indicators while collapsing shared quote spam", () => {
    const withDistinctRvGap = UNQUOTED_MATRIX.replace(
      `${RATING_GAP} | Supportive | Unclear | First lien collateral | Neutral`,
      `${RATING_GAP} | Supportive | Not supplied: peer comparables unavailable | First lien collateral | Neutral`,
    );
    render(securityPage(makeEntry(withDistinctRvGap), "2026-09-30", true));
    const matrix = regionNamed("Instrument matrix");
    expect(within(matrix).getByRole("note")).toHaveTextContent(/no market quotes were supplied/i);

    const rows = within(matrix).getAllByRole("listitem");
    expect(rows).toHaveLength(4);
    expect(
      within(rows[0] as HTMLElement).getByRole("button", { name: /^Show sources for / }),
    ).not.toHaveAttribute("data-trace-state", "gap");
    expect(
      within(rows[1] as HTMLElement).getByRole("button", { name: /^Show sources for / }),
    ).not.toHaveAttribute("data-trace-state", "gap");
    expect(
      within(rows[2] as HTMLElement).getByRole("button", { name: /^Show sources for / }),
    ).toHaveAttribute("data-trace-state", "gap");
    expect(
      within(rows[3] as HTMLElement).getByRole("button", { name: /^Show sources for / }),
    ).not.toHaveAttribute("data-trace-state", "gap");
  });
});
