import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { Explainer } from "../explainer/Explainer";
import copy from "./explainer-copy.json";

const STEP = "Approve the run summary";
const APPROVAL =
  "A person reviews the pathway and modules, approves the summary, and selects Submit to start the run.";

it.each([false, true])("keeps the rendered approval step verbatim (narrow=%s)", (narrow) => {
  render(<Explainer narrow={narrow} onSignIn={() => undefined} onPicture={() => undefined} />);

  const step = screen.getByRole(narrow ? "heading" : "button", { name: STEP });
  // The narrow list puts an actor label (p.step-actor) before the step's description.
  const description = step.closest("li")?.querySelector("p:not(.step-actor)");
  expect(description?.textContent).toBe(APPROVAL);
});

it.each([false, true])(
  "describes reviewing the run's scope before submitting (narrow=%s)",
  (narrow) => {
    render(<Explainer narrow={narrow} onSignIn={() => undefined} onPicture={() => undefined} />);

    const runs = screen.getByRole(narrow ? "heading" : "button", { name: "Runs" });
    const sentence = runs.closest("li")?.querySelector("p")?.textContent ?? "";
    expect(sentence).toMatch(/\b(?:review|see|check|confirm|read|preview|look over)\b/i);
    expect(sentence).toMatch(
      /\b(?:scope|pathway|modules|(?:what|which)\s+[^.!?]*\b(?:assessment|run)\b)/i,
    );
    expect(sentence).toMatch(/\b(?:before|prior to|then)\b[^.!?]*\b(?:submit\w*|submission)\b/i);
  },
);

it("has no explainer key values that promise viewing or approving run prices", () => {
  const userAction =
    /\b(?:see|view|show\w*|display\w*|review\w*|approv\w*|confirm\w*|preview|set\w*|choos\w*|enter\w*|agree\w*)\b/i;
  const money =
    /\b(?:caps?|limits?|budgets?|costs?|prices?|pricing|spend\w*|spent|charg\w*|fees?|amounts?|money|dollars?|usd)\b|\$\s*\d/i;
  const values: string[] = Object.values(copy).flat(3);
  expect(values.every((v) => typeof v === "string")).toBe(true);
  // A negative sentence that names a price alongside a user action is flagged too.
  const promises = values.filter((value) =>
    value.split(/[.!?;]\s+/).some((sentence) => {
      // This opening describes when the review happens.
      const claim = sentence.replace(/^before anything is spent,\s*/i, "");
      return userAction.test(claim) && money.test(claim);
    }),
  );

  expect(promises).toEqual([]);
});
