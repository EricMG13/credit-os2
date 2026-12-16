import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ResourcesRail } from "../report/overview/OverviewCockpit";
import { CreditSnapshotReview } from "./recommendationReview";

// AK-62 (web half, S7 contract): the review is the JSON form of `deploy_workflow.recommendation_review.Review`.
type Review = {
  label: string;
  ran: boolean;
  contradictions: { factor: string; level: number; figures: [string, string] }[];
};
const LABEL = "proposed · to review";
const FIGURES: [string, string] = ["CP-2 Liquidity level 2", "CP-2D Months to Empty 11"];
const tripped: Review = {
  label: LABEL,
  ran: true,
  contradictions: [{ factor: "Liquidity", level: 2, figures: FIGURES }],
};
const clean: Review = { label: "proposed", ran: true, contradictions: [] };
const notRun: Review = { label: "proposed", ran: false, contradictions: [] };
const options = [{ id: "purpose", name: "Purpose report" }];

afterEach(cleanup);

const rail = (review?: Review) =>
  render(<ResourcesRail workbookAvailable options={options} recommendationReview={review} />);
const tile = (review?: Review) => render(<CreditSnapshotReview review={review} />);
const marked = (c: HTMLElement) => c.querySelectorAll('[data-recommendation-review="to-review"]');

describe.each([
  ["Overview ResourcesRail", rail],
  ["Deliverables Credit Snapshot tile", tile],
])("%s", (_name, draw) => {
  it("draws the label and both figures in full when a contradiction is found", () => {
    const { container } = draw(tripped);
    expect(marked(container).length).toBeGreaterThan(0);
    expect(screen.getByText(LABEL)).toBeVisible();
    for (const figure of FIGURES) expect(screen.getByText(figure)).toBeVisible();
  });

  it.each([
    ["has no contradiction", clean],
    ["did not run", notRun],
    ["is absent", undefined],
  ])("draws nothing new when the review %s", (_why, review) => {
    const { container } = draw(review);
    expect(marked(container)).toHaveLength(0);
    expect(container.textContent).not.toContain("to review");
    for (const figure of FIGURES) expect(container.textContent).not.toContain(figure);
  });
});

it("keeps the rail's existing Credit Snapshot entry beside the review", () => {
  rail(tripped);
  const entry = screen.getByRole("link", { name: /Credit Snapshot/ });
  expect(entry).toHaveAttribute("href", "#deliverables");
  expect(entry).toHaveTextContent("HTML");
  expect(entry).not.toHaveTextContent("XLSX");
});
