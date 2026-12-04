/** S3.2 answer key (SPEC-targets.md ST-062): E-ST-05, the cost line follows Submit's state. */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Answers, Summary } from "../api";
import type { Review } from "./intake";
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
const review: Review = { id: "sub-1", answers, summary, cap: "30", attachmentNames: {} };

function show(over: { modelVerified?: boolean; capText?: string | null; approved?: boolean }) {
  const { modelVerified = true, capText = "USD 30.00", approved = true } = over;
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
      capText={capText}
      capAvailable={capText !== null}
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
    submit: screen.getByRole("button", { name: /^Submit,/ }),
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

  it("keeps the existing sentences when Submit is enabled", () => {
    const { submit, cost } = show({});
    expect(submit).toBeEnabled();
    expect(cost).toContain("Submit opens a confirmation. Once confirmed, this run can spend up to");
  });

  it("keeps the cap-unavailable sentence", () => {
    const { cost } = show({ capText: null });
    expect(cost).toContain(
      "The spending cap is unavailable. Reopen the form to load it before submitting.",
    );
  });

  it("gives both reasons when the cap is unavailable and the pair is unverified", () => {
    const { cost } = show({ capText: null, modelVerified: false });
    const cap = "The spending cap is unavailable. Reopen the form to load it before submitting.";
    const pair = "Submit is unavailable: this model and effort are not verified for this service.";
    expect(cost).toContain(cap);
    expect(cost).toContain(pair);
    expect(cost.indexOf(cap)).toBeLessThan(cost.indexOf(pair));
  });
});
