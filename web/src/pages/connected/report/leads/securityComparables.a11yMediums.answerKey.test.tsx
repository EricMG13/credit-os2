// Answer key M1 (securityComparables) of the 2026-12-19 a11y Mediums (spec v2): an unstated cell
// draws its dash aria-hidden and its words as sr-only text; no role-less span carries aria-label.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { markdownHandoff } from "./lead.fixture";
import { securityPage } from "./security.fixture";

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

it("M1 an unstated comparables cell draws an aria-hidden dash and Not stated as sr-only text", () => {
  publish(COMPARISONS);
  const peer = within(comparisons()).getByRole("row", { name: /Peer loan/ });
  const reasons = within(peer).getAllByText("Not stated");
  for (const reason of reasons) {
    expect(reason).toHaveClass("sr-only");
    const dash = reason.parentElement?.querySelector('[aria-hidden="true"]');
    expect(dash?.textContent).toBe("–");
  }
});

it("M1 no role-less span in the comparables table carries aria-label", () => {
  publish(COMPARISONS);
  expect(comparisons().querySelectorAll("span[aria-label]:not([role])")).toHaveLength(0);
});
