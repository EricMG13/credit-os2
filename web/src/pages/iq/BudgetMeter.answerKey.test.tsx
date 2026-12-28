import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { SessionReply } from "./api";
import { BudgetMeter } from "./BudgetMeter";

type Budget = SessionReply["budget"];

const NO_SPEND_MONEY = /[$£€]|\bUSD\b/i;

const makeBudget = (over: Partial<Budget> = {}): Budget => ({
  percent: 0,
  state: "OK",
  cause: null,
  since: null,
  remedy: null,
  ...over,
});

afterEach(cleanup);

describe("BudgetMeter (1a-2, Q-17)", () => {
  it("1a-2 renders Stopped state, 90% progressbar, cause, raise remedy, and zero money", () => {
    const { container } = render(
      <BudgetMeter
        budget={makeBudget({
          percent: 90,
          state: "Stopped",
          cause: "monthly budget",
          since: null,
          remedy: "raise",
        })}
      />,
    );
    expect(screen.getByText("Stopped")).toBeVisible();
    expect(screen.getByText("90%")).toBeVisible();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "90");
    expect(screen.getByText("monthly budget")).toBeVisible();
    expect(screen.getByText("An Admin can raise the budget")).toBeVisible();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("renders Warning at 80% with no currency sign", () => {
    const { container } = render(
      <BudgetMeter budget={makeBudget({ percent: 80, state: "Warning" })} />,
    );
    expect(screen.getByText("Warning")).toBeVisible();
    expect(screen.getByText("80%")).toBeVisible();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "80");
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("clamps percent above 100 on the progressbar without throwing RangeError", () => {
    const { container } = render(
      <BudgetMeter
        budget={makeBudget({
          percent: 115,
          state: "Stopped",
          cause: "monthly budget",
          since: null,
          remedy: "raise",
        })}
      />,
    );
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
    expect(screen.getByText("115%")).toBeVisible();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });

  it("renders clear remedy and timestamp when present, and raise remedy otherwise", () => {
    const { rerender, container } = render(
      <BudgetMeter
        budget={makeBudget({
          percent: 100,
          state: "Stopped",
          cause: "charge above its hold",
          since: "2026-12-20T09:15:00Z",
          remedy: "clear",
        })}
      />,
    );
    expect(screen.getByText("charge above its hold")).toBeVisible();
    expect(screen.getByText("2026-12-20T09:15:00Z")).toBeVisible();
    expect(screen.getByText("An Admin can clear this")).toBeVisible();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);

    rerender(
      <BudgetMeter
        budget={makeBudget({
          percent: 95,
          state: "Stopped",
          cause: "monthly budget",
          since: null,
          remedy: "raise",
        })}
      />,
    );
    expect(screen.getByText("An Admin can raise the budget")).toBeVisible();
  });

  it("renders No budget set when budget or percent is null", () => {
    const { rerender, container } = render(<BudgetMeter budget={null} />);
    expect(screen.getByText("No budget set")).toBeVisible();
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);

    rerender(<BudgetMeter budget={makeBudget({ percent: null, state: "OK" })} />);
    expect(screen.getByText("No budget set")).toBeVisible();
    expect(screen.getByText("OK")).toBeVisible();
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);

    rerender(
      <BudgetMeter
        budget={makeBudget({
          percent: null,
          state: "Stopped",
          cause: "charge above its hold",
          since: "2026-12-20T09:15:00Z",
          remedy: "clear",
        })}
      />,
    );
    expect(screen.getByText("No budget set")).toBeVisible();
    expect(screen.getByText("Stopped")).toBeVisible();
    expect(screen.getByText("charge above its hold")).toBeVisible();
    expect(screen.getByText("2026-12-20T09:15:00Z")).toBeVisible();
    expect(screen.getByText("An Admin can clear this")).toBeVisible();
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(container.textContent).not.toMatch(NO_SPEND_MONEY);
  });
});
