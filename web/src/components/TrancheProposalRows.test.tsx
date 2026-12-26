import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { TrancheProposal } from "@/pages/connected/publishedReport";
import { TrancheProposalRows } from "./TrancheProposalRows";

afterEach(cleanup);

const loan = "Alder tranche A";
const proposal: TrancheProposal = {
  instrument_id: loan,
  uncapped_call: "Hold",
  valuation: { instrument_id: loan, valuation_band: "Fair" },
  credit_score: {
    status: "Full",
    composite_score: "3.00",
    scored_count: 12,
    total_factors: 17,
    liquidity_scored: true,
    maturity_scored: true,
  },
};

it("shows the full count and composite on the tranche", () => {
  render(<TrancheProposalRows proposals={[proposal]} />);
  const count = screen.getByText("Full · 12 of 17 factors scored");
  expect(count).toBeVisible();
  expect(count.parentElement?.textContent).toBe("Full · 12 of 17 factors scored · 3.00");
});

it("explains the provisional minimum without a composite", () => {
  const withheld: TrancheProposal = {
    ...proposal,
    uncapped_call: "Withheld",
    credit_score: {
      ...proposal.credit_score,
      status: "Not Scored",
      scored_count: 7,
      composite_score: null,
    },
  };
  render(<TrancheProposalRows proposals={[withheld]} />);
  expect(screen.getByText("Not Scored · 7 of 17 factors scored")).toBeVisible();
  expect(screen.getByText("A provisional score needs at least 8 scored factors.")).toBeVisible();
  expect(screen.queryByText("3.00")).toBeNull();
});

it("explains missing price talk beside the provisional count", () => {
  const noTalk: TrancheProposal = {
    ...proposal,
    uncapped_call: "Withheld",
    valuation: {
      instrument_id: loan,
      valuation_band: "Withheld",
      withheld_reason: "Missing Spread",
    },
    credit_score: { ...proposal.credit_score, status: "Provisional", scored_count: 9 },
  };
  render(<TrancheProposalRows proposals={[noTalk]} />);
  expect(screen.getByText("Provisional · 9 of 17 factors scored")).toBeVisible();
  expect(
    screen.getByText(
      "Valuation withheld: No usable price talk or spread was supplied for this tranche.",
    ),
  ).toBeVisible();
});
