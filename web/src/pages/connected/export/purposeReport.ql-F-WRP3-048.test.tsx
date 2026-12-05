// F-WRP3-048 / T-WRP3-048-E04 (D-WRP3-012): a verified portfolio_decision run of another issuer,
// in its own wording, is offered the Portfolio Decision PDF. SYNTHETIC fixture, built as
// purposeReport.test.tsx builds its "prints current portfolio limits" run: a CP-3 "Portfolio view"
// passage, the T3C.1 holdings input row dated at the as-of date, and a recorded CP-6 hold. The
// control below is the same run with that file's retained-case sentence, so the passage's wording
// is the only difference.
import { expect, it } from "vitest";
import { context, date, folder, publication, table, text } from "./purposeReport.fixture";
import { reportExports } from "./reportExport";

const RETAINED =
  "LQD reported 33,773,000 USD par of five ARCC notes at a combined 33,762,233.40 USD value, 0.109532894% of matching fund NAV. This measures the named issuer's held exposure; a small NAV share alone does not prove unused capacity, diversification compliance or easy exit. Two notes maturing in2029 account for 17,698,117.83 USD, 52.419866957% of this issuer holding's value; this is the fund's ARCC maturity grouping, not ARCC's total refinancing wall.";
const OTHER = "The fund holds USD 1,000,000 par of two Synthetic Borrower notes.";

function offered(exposure: string) {
  const { snapshot, run, add } = publication("portfolio_decision");
  run.issuer = "Synthetic Borrower";
  add("CP-3", [
    context("Findings"),
    text("Portfolio view", exposure),
    table(
      "T3C.1 — Portfolio Input Gate",
      ["Input", "Available / Missing", "Source", "Limitation", "Portfolio Impact"],
      [
        [
          "Holdings and denominator",
          `Available for${date}`,
          "Synthetic fixture observations",
          "Historical fund report, not current trade inventory",
          "Dated observations only",
        ],
      ],
    ),
  ]);
  const committee = add("CP-6", [
    context("Findings"),
    text("Bottom line", "Evaluate the portfolio exposure."),
  ]);
  run.actionTreatment = {
    "CP-6": {
      output: committee.id,
      sha256: committee.sha256,
      scope: "committee",
      state: "withheld",
      reason: "Committee action requires more work.",
    },
  };
  return reportExports(snapshot, folder, "live").options.map((option) => option.id);
}

it("F-WRP3-048 purposeReport > offers the portfolio decision PDF for another issuer's wording", () => {
  expect(offered(RETAINED)).toContain("portfolio-decision");
  expect(offered(OTHER)).toContain("portfolio-decision");
});
