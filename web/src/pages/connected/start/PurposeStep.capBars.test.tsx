import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { PurposeFields } from "./PurposeStep";
import type { IntakeView } from "./intake";

afterEach(cleanup);

it("renders zero cap or depth bars and shows durations even when caps exist", () => {
  const view = {
    caps: { lite_credit_assessment: "20", credit_snapshot: "30", custom: "50" },
    profiles: {
      lite_credit_assessment: { typical_minutes: 25, depth: 2 },
      credit_snapshot: { typical_minutes: 85, depth: 4 },
    },
    modules: [],
    run: { pathway: "custom", run_type: "research", case_kind: "public" },
    synthetic: false,
    earnings: false,
    level: "advanced",
    busy: undefined,
    changePathway: () => undefined,
    changePurpose: () => undefined,
    changeRun: () => undefined,
    changeLevel: () => undefined,
  } as unknown as IntakeView;
  render(<PurposeFields view={view} />);
  expect(
    document.querySelectorAll("[data-part=cap-track], [data-part=cap-fill], [data-part=depth]"),
  ).toHaveLength(0);
  expect(document.body.textContent).not.toMatch(/USD|Cap|Spending cap/i);
  const card = (name: string) =>
    screen.getByRole("radio", { name }).closest("label") as HTMLElement;
  expect(within(card("Lite credit assessment")).getByText("~25 min")).toBeVisible();
  expect(within(card("Full credit assessment")).getByText("~1 h 25 min")).toBeVisible();
  expect(within(card("Credit screening")).getByText("Not yet timed")).toBeVisible();
  expect(within(card("Custom selection")).getByText("Time varies")).toBeVisible();
  expect(within(card("Custom selection")).getByText("Your own modules")).toBeVisible();
});
