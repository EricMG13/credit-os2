/**
 * Audit S4 (E-ST-09c): the comparison result never says "Every position has a price." beside a
 * line that reads as if prices were missing. The absent-column line is titled as optional columns
 * and lists a price column only when some position had no price from any column. SYNTHETIC.
 */
import { describe, expect, it } from "vitest";
import type { ReferencePortfolio } from "../api";
import { comparisonFacts } from "./plain";

const READ: ReferencePortfolio = {
  name: "Example comparison fund",
  as_of: "2026-10-31",
  positions: 2,
  unpriced: 0,
  limits: 0,
  found: ["Borrower", "Market value"],
  not_found: ["CUSIP", "Bid", "Ask", "Mid price"],
  findings: [],
};

describe("the comparison result's price and absent-column lines (E-ST-09c)", () => {
  it("does not list price columns as absent when every position has a price", () => {
    const facts = comparisonFacts(READ);
    expect(facts).toContain("Every position has a price.");
    expect(facts).toContain("Optional columns not in the file: CUSIP.");
    expect(facts.join(" ")).not.toMatch(/Not found in the file|Bid|Ask|Mid price/);
  });

  it("lists the price columns, under the optional-columns title, when a position has no price", () => {
    const facts = comparisonFacts({ ...READ, unpriced: 1, found: ["Borrower"] });
    expect(facts).toContain("1 position has no price.");
    expect(facts).toContain("Optional columns not in the file: CUSIP, Bid, Ask, Mid price.");
  });

  it("says nothing of absent columns when none is absent", () => {
    expect(comparisonFacts({ ...READ, not_found: [] }).join(" ")).not.toMatch(/not in the file/);
  });

  it("keeps a price column found out of the absent list and drops an empty list's line", () => {
    const facts = comparisonFacts({ ...READ, not_found: ["Bid", "Ask"] });
    expect(facts.join(" ")).not.toMatch(/not in the file/);
  });
});
