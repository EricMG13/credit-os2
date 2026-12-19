// Answer key M1 (securityMatrix) of the 2026-12-19 a11y Mediums (spec v2): a gap in the instrument
// matrix's Market quote and Agency ratings facts draws its dash aria-hidden and its word as sr-only
// text; no role-less span carries aria-label.
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { regionNamed } from "../regionQueries";
import { sectionsOf } from "./markdown.fixture";
import { securityPage } from "./security.fixture";

afterEach(cleanup);

const QUOTE_GAP = "Not supplied: no market quotes were supplied for this run";
const RATING_GAP = "Not supplied: no agency ratings were supplied";

const HEAD =
  "| Instrument | Period | Rank | Coupon | Margin | Margin index | Maturity | Size | Size unit | Price | Price basis | Yield | Yield basis | DM | DM tenor | Spread | Spread basis | Quote date | Moody's | S&P | Fitch | Fundamental | RV | Structural | Bucket | Rationale | Basis |";

const gaps = (word: string, n: number) => Array.from({ length: n }, () => word).join(" | ");

// Row one has no quote and no rating; row two has a price and a rating but not the rest.
const MATRIX = `## Findings

### Bottom line

Senior secured instruments are preferred structurally; pricing is unestablished without quotes.

### Instrument data

${HEAD}
${HEAD.replace(/[^|]+/g, " --- ")}
| 5.875% Senior Secured Notes | 2026-09-30 | First lien | 5.875 | Not supplied: fixed coupon | Not supplied: fixed coupon | 2029-10-15 | 500 | USD million | ${gaps(QUOTE_GAP, 9)} | ${gaps(RATING_GAP, 3)} | Supportive | Unclear | Senior secured | Neutral | Carry-only ranking without market quotes | Filing p. 59 |
| Term Loan B | 2026-09-30 | First lien | Not supplied: floating-rate loan | 225 | SOFR | 2030-06-30 | 1200 | USD million | 99.25 | Bid | ${gaps(QUOTE_GAP, 7)} | B1 | ${gaps(RATING_GAP, 2)} | Supportive | Unclear | First lien collateral | Neutral | Floating facility, part quoted | Filing p. 61 |
`;

const entry = (markdown: string): OutputEntry => ({
  output: {
    module: "CP-3",
    id: "run/CP-3",
    label: "CP-3",
    sha256: "a".repeat(64),
    href: "CP-3.md",
  },
  sections: sectionsOf(markdown),
  selected: true,
});

it("M1 every gap dash in the instrument matrix facts is aria-hidden beside sr-only reason text", () => {
  render(securityPage(entry(MATRIX), "2026-09-30", true));
  const matrix = regionNamed("Instrument matrix");
  const gapped = [...matrix.querySelectorAll("dl dd")].filter((dd) =>
    dd.textContent.trim().startsWith("–"),
  );
  expect(gapped.length).toBeGreaterThan(0);
  for (const dd of gapped) {
    const dash = dd.querySelector("span");
    expect(dash?.textContent).toBe("–");
    expect(dash).toHaveAttribute("aria-hidden", "true");
    const reason = dd.querySelector(".sr-only");
    expect(reason).not.toBeNull();
    // Every gap in the fixture is written "Not supplied: …", so the word read today is "Not supplied".
    expect(reason?.textContent.trim()).toBe("Not supplied");
  }
});

it("M1 no role-less span in the instrument matrix carries aria-label", () => {
  render(securityPage(entry(MATRIX), "2026-09-30", true));
  const matrix = regionNamed("Instrument matrix");
  expect(matrix.querySelectorAll("span[aria-label]:not([role])")).toHaveLength(0);
});
