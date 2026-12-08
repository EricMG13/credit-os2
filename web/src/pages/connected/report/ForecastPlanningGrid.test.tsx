import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ForecastPlanningGrid } from "./ForecastPlanningGrid";
import { planningGrid } from "./forecastDrivers";

const document = {
  currency: "USD",
  scale: 1,
  years: [
    { year: 2026, start: "2026-04-01", end: "2027-03-31" },
    { year: 2027, start: "2027-04-01", end: "2028-03-31" },
    { year: 2028, start: "2028-04-01", end: "2029-03-31" },
  ],
  base_drivers: {
    revenue_growth: { values: ["0.05", "0.04", "0.03"] },
    dividends: { values: ["4348", "0", "0"] },
    capex_pct_revenue: { values: ["0.04"] },
  },
  upside_drivers: { revenue_growth: { values: ["0.0500", "0.07", null] } },
  downside_shock: { ebitda_decline: "0.20", rate_increase: "0.3420" },
};

afterEach(cleanup);

it("uses the planning keys, preserves zero and shows an override only where its value differs", () => {
  render(<ForecastPlanningGrid document={document} />);
  const grid = within(screen.getByRole("region", { name: "Assumptions by case table" }));
  expect(grid.getByRole("columnheader", { name: "FY26E" })).toBeVisible();
  expect(grid.queryByRole("columnheader", { name: "FY29E" })).toBeNull();
  const growth = within(grid.getByRole("row", { name: /^Revenue growth/ })).getAllByRole("cell");
  expect(growth.map(({ textContent }) => textContent)).toEqual([
    "5.0%",
    "4.0%Upside7.0%",
    "3.0%Upside–",
    "",
  ]);
  expect(within(grid.getByRole("row", { name: /^Dividends/ })).getAllByText("$0m")).toHaveLength(2);
  expect(
    within(grid.getByRole("row", { name: /^Capital expenditure/ })).getAllByText("–"),
  ).toHaveLength(2);
  expect(
    within(grid.getByRole("row", { name: /^Downside cash-interest increase/ })).getAllByText(
      "34.2%",
    ),
  ).toHaveLength(3);
});

it("leaves an unavailable upside case in place and keeps downside shock paths distinct", () => {
  const inputs = { ...document, upside_drivers: null };
  render(<ForecastPlanningGrid document={inputs} />);
  const controls = within(screen.getByRole("group", { name: "Assumption cases" }));
  fireEvent.click(controls.getByRole("button", { name: "Upside" }));
  fireEvent.click(screen.getByRole("button", { name: /1 gap/ }));
  expect(within(screen.getByRole("dialog")).getByText("not in this run")).toBeVisible();

  const results = planningGrid(inputs, "downside");
  const shocks = results.groups.flatMap(({ rows }) => rows).filter((row) => row.shock);
  expect(shocks.map(({ inputs }) => inputs)).toEqual([
    [["downside_shock", "ebitda_decline"]],
    [["downside_shock", "rate_increase"]],
  ]);
});

it("traces standalone downside drivers separately from stress on the base case", () => {
  const inputs = {
    ...document,
    downside_drivers: { revenue_growth: { values: ["0.02", "0.01", "0"] } },
  };
  const paths = (downside: "drivers" | "shock" | "shock-own" | "unresolved") => {
    const grid = planningGrid(inputs, "downside", downside);
    return grid.groups.flatMap(({ rows }) => rows.flatMap((row) => row.inputs.map(([key]) => key)));
  };

  expect(paths("drivers")).toContain("downside_drivers");
  expect(paths("drivers")).not.toContain("downside_shock");
  expect(paths("shock")).toContain("downside_shock");
  expect(paths("shock")).not.toContain("downside_drivers");
  expect(paths("shock-own")).toEqual(
    expect.arrayContaining(["downside_drivers", "downside_shock"]),
  );
  expect(planningGrid(inputs, "downside", "unresolved").available).toBe(false);
});

it("adds a quiet top legend explaining missing dash markers and formats unrounded percent/multiple drivers", () => {
  const unrounded = {
    ...document,
    base_drivers: {
      ...document.base_drivers,
      custom_margin: { values: ["14.234%", "15.678%", "16.012%"] },
      target_leverage: { values: ["2.899999x", "2.4567x", "2.1001x"] },
    },
  };
  render(<ForecastPlanningGrid document={unrounded} />);
  const region = screen.getByRole("region", { name: "Assumptions by case table" });
  const legend = screen.getByText(/means the input does not state a value/i);
  expect(legend).toHaveClass("max-w-prose");
  expect(legend.compareDocumentPosition(region) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  const table = within(region);
  expect(table.getByText("14.2%")).toBeInTheDocument();
  expect(table.getByText("2.90x")).toBeInTheDocument();
  expect(table.queryByText("14.234%")).toBeNull();
  expect(table.queryByText("2.899999x")).toBeNull();
});
