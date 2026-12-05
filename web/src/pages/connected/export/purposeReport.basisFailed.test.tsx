import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { context, date, folder, publication, table, text } from "./purposeReport.fixture";
import { reportExports } from "./reportExport";

const safeBasis = `Synthetic Compliance_Monitor snapshot as of ${date}.`;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function portfolioSnapshot() {
  const { snapshot, run, add } = publication("portfolio_decision");
  add("CP-3", [
    context("Findings"),
    text(
      "Portfolio view",
      "LQD reported 33,773,000 USD par of five ARCC notes at a combined 33,762,233.40 USD value, 0.109532894% of matching fund NAV. This measures the named issuer's held exposure; a small NAV share alone does not prove unused capacity, diversification compliance or easy exit. Two notes maturing in2029 account for 17,698,117.83 USD, 52.419866957% of this issuer holding's value; this is the fund's ARCC maturity grouping, not ARCC's total refinancing wall.",
    ),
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
      30,
    ),
  ]);
  const committee = add("CP-6", [
    context("Findings"),
    text("Bottom line", "Evaluate the portfolio exposure."),
    table(
      "Chart data: portfolio limits",
      [
        "Limit",
        "Current exposure",
        "Proposed exposure",
        "Limit value",
        "Reporting unit",
        "Basis and limitation",
      ],
      [
        [
          "Single issuer",
          "2.37",
          "2.40",
          "2.50",
          "% NAV",
          `${safeBasis} Proposal is illustrative.`,
        ],
        ["Unrated", "0", "Not supplied: no comparison", "5.00", "% NAV", safeBasis],
      ],
    ),
  ]);
  const output = snapshot.workspace.outputs[committee.id];
  if (!output) throw new Error("Missing fixture");
  output.charts = [{ kind: "limits", title: "Portfolio limits", table: 20 }];
  run.actionTreatment = {
    "CP-6": {
      output: committee.id,
      sha256: committee.sha256,
      scope: "committee",
      state: "withheld",
      reason: "Committee action requires more work.",
    },
  };
  return snapshot;
}

it("says the portfolio basis could not be loaded, not that no chart is shown, when its request fails", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.stubGlobal("fetch", () => Promise.resolve(new Response("boom", { status: 500 })));
  const report = reportExports(portfolioSnapshot(), folder, "live").resolve("portfolio-decision");
  if (report.state !== "ready") throw new Error(report.reason);
  render(report.document.content);
  expect(await screen.findByText("The portfolio basis could not be loaded.")).toBeVisible();
  expect(
    screen.queryByText("The portfolio exposure and limits chart is not shown in this report."),
  ).toBeNull();
});
