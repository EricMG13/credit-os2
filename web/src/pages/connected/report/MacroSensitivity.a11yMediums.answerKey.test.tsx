// Answer key M1 (MacroSensitivity) of the 2026-12-19 a11y Mediums (spec v2): a gap cell draws its dash
// aria-hidden and its reason as sr-only text; no role-less span carries aria-label.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { Table } from "../publishedReport";
import { HedgeTermsTile } from "./MacroSensitivity";
import type { HedgeTerm } from "./leads/rateShockData";
import { table } from "./fixtures/rateLadder";

afterEach(cleanup);

const register = (): Table => {
  const block = table(
    "Hedge register",
    ["Instrument", "Notional", "Covered", "Rate / Strike", "Maturity"],
    [["Interest-rate swap", "", "Term Loan B", "4.15%", "2027-09-30"]],
    40,
  ).blocks[0];
  if (block?.type !== "table") throw new Error("hedge table missing");
  return block;
};

const term = (notional: HedgeTerm["notional"]): HedgeTerm => ({
  instrument: "Interest-rate swap",
  notional,
  covered: "Term Loan B",
  rateStrike: "4.15%",
  maturity: "2027-09-30",
  line: 43,
});

function gridOf(notional: HedgeTerm["notional"]) {
  render(
    <HedgeTermsTile hedges={register()} terms={[term(notional)]} href={() => "#evidence/1"} />,
  );
  return screen.getByRole("grid", { name: "Hedge terms" });
}

const dashesIn = (root: HTMLElement) =>
  [...root.querySelectorAll("span")].filter((span) => span.textContent === "–");

it("M1 a hedge notional gap with a reason draws an aria-hidden dash and Not supplied: <reason> as sr-only text", () => {
  const grid = gridOf({
    text: "Not supplied: no notional stated",
    value: null,
    reason: "no notional stated",
  });
  expect(within(grid).getByText("Not supplied: no notional stated")).toHaveClass("sr-only");
  const [dash, ...rest] = dashesIn(grid);
  expect(rest).toHaveLength(0);
  expect(dash).toHaveAttribute("aria-hidden", "true");
  expect(grid.querySelectorAll("span[aria-label]:not([role])")).toHaveLength(0);
});

it("M1 a hedge notional gap with no reason draws the dash aria-hidden and Value not available as sr-only text", () => {
  const grid = gridOf({ text: "", value: null, reason: null });
  expect(within(grid).getByText("Value not available")).toHaveClass("sr-only");
  const [dash, ...rest] = dashesIn(grid);
  expect(rest).toHaveLength(0);
  expect(dash).toHaveAttribute("aria-hidden", "true");
  expect(grid.querySelectorAll("span[aria-label]:not([role])")).toHaveLength(0);
});
