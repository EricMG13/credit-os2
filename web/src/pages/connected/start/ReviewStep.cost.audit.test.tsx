/** S3.2 answer key (SPEC-targets.md ST-062): E-ST-05, the cost line follows Submit's state. */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Answers, Summary } from "../api";
import type { Review } from "./intake";
import { pricesDrawn } from "../../run/noPrice.testkit";
import { ReviewConfirmation } from "./ReviewStep";

afterEach(cleanup);

const answers = {
  context: {
    run: { as_of: "2025-03-31", pathway: "credit_snapshot", case_kind: "private" },
    identity: { issuer_name: "Northbridge", issuer_id: "northbridge" },
  },
  modules: [],
  max_turns: 32,
  level: "basic",
  model: "gpt",
  effort: "balanced",
  submitted_by: "Ana L",
} as Answers;
const summary = {
  error: "",
  digest: "d",
  cap: "30",
  documents: [],
  ignored: [],
  modules: ["CP-0"],
  items: [],
  omitted: [],
  changes: "first run",
  web_search: true,
  model: "gpt",
  effort: "balanced",
} as Summary;
const review: Review = { id: "sub-1", answers, summary, attachmentNames: {} };

function show(over: { modelVerified?: boolean; approved?: boolean }) {
  const { modelVerified = true, approved = true } = over;
  render(
    <ReviewConfirmation
      modelVerified={modelVerified}
      idNote=""
      review={review}
      accepted={new Set()}
      approved={approved}
      checksComplete
      error=""
      submitUncertain={false}
      synthetic={false}
      ready="ready"
      onAccept={vi.fn()}
      onApprove={vi.fn()}
      onEdit={vi.fn()}
      onModules={vi.fn()}
      onSubmit={vi.fn()}
    />,
  );
  return {
    submit: screen.getByRole("button", { name: "Submit run" }),
    cost: document.getElementById("run-submit-cost")?.textContent ?? "",
  };
}

describe("E-ST-05 cost line", () => {
  it("states why Submit is unavailable for an unverified model and effort", () => {
    const { submit, cost } = show({ modelVerified: false });
    expect(submit).toBeDisabled();
    expect(cost).not.toContain("Submit opens a confirmation");
    expect(cost).toContain(
      "Submit is unavailable: this model and effort are not verified for this service.",
    );
  });

  it("does not promise a confirmation while Submit waits for approval", () => {
    const { submit, cost } = show({ approved: false });
    expect(submit).toBeDisabled();
    expect(cost).not.toContain("Submit opens a confirmation");
  });

  it("keeps the confirmation sentence without USD figures when Submit is enabled", () => {
    const { submit, cost } = show({});
    expect(submit).toBeEnabled();
    expect(cost).toContain("Submit opens a confirmation.");
    expect(cost).toMatch(
      /\b(?:can|may) (?:stop|end)\b[^.!?]*\blimit\b|\bif\b[^.!?]*\blimit\b[^.!?]*\b(?:stop|stops|end|ends)\b|\b(?:stop|stops|end|ends)\b[^.!?]*\bif\b[^.!?]*\blimit\b/iu,
    );
    expect(cost).not.toMatch(/starts and stops at its run limit/iu);
    expect(cost).not.toMatch(/USD/);
  });

  it("draws no price, spend or cap anywhere on the connected Review sheet before Submit", () => {
    const { submit } = show({});
    expect(submit).toBeEnabled();
    // The review's own copy says "paid run" / "Paid Submit" (ReviewStep.tsx): a label for a run that
    // calls a provider, not a figure. Any other price word, currency figure or cap is a failure.
    expect(pricesDrawn().filter((match) => match.toLowerCase() !== "paid")).toEqual([]);
  });
});
