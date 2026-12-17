import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { PurposeFields } from "./PurposeStep";
import type { IntakeView } from "./intake";

afterEach(cleanup);

it("offers credit screening with its question, duration, modules and no cap or code", () => {
  const view = {
    caps: { credit_screening: "10" },
    run: { pathway: "credit_screening", run_type: "research", case_kind: "public" },
    synthetic: false,
    earnings: false,
    level: "basic",
    busy: undefined,
    changePathway: () => undefined,
    changePurpose: () => undefined,
    changeRun: () => undefined,
    changeLevel: () => undefined,
  } as unknown as IntakeView;
  render(<PurposeFields view={view} />);
  const card = screen
    .getByRole("radio", { name: "Credit screening" })
    .closest("label") as HTMLElement;
  expect(within(card).getByRole("radio")).toBeChecked();
  expect(card).toHaveTextContent(
    "Which financial, credit, liquidity, market and legal points matter most, and where is a full assessment needed?",
  );
  const duration = within(card).getByText("Not yet timed");
  expect(duration).toHaveClass("text-text-small-strong", "tabular-nums");
  expect(duration.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  expect(within(card).getByText("5 base modules")).toBeInTheDocument();
  expect(card.textContent).not.toMatch(/CP-|USD|Cap/i);
  expect(card.querySelector("[data-part=cap-track], [data-part=depth]")).toBeNull();
});
