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
  expect(step.closest("li")?.querySelector("p")?.textContent).toBe(APPROVAL);
});

it.each([false, true])(
  "describes reviewing the run's scope before submitting (narrow=%s)",
  (narrow) => {
    render(<Explainer narrow={narrow} onSignIn={() => undefined} onPicture={() => undefined} />);

    const runs = screen.getByRole(narrow ? "heading" : "button", { name: "Runs", exact: true });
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
    /\b(?:see|view|show\w*|display\w*|review\w*|approv\w*|confirm\w*|preview)\b/i;
  const money = /\b(?:caps?|limits?|budgets?|costs?|prices?|pricing|spend(?:ing)?|usd)\b|\$\s*\d/i;
  const promises = Object.values(copy)
    .flat(2)
    .filter((value) =>
      value.split(/[.!?;]\s+/).some((sentence) => userAction.test(sentence) && money.test(sentence)),
    );

  expect(promises).toEqual([]);
});
