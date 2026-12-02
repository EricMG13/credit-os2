import { expect, it } from "vitest";
import { drawnFigures, repeatsDrawn } from "./drawnFigures";
import { entry, rowProps, section, table } from "./rows.fixture";

// Ruling docs/rulings/2026-12-01-lead-less-prose.md: expected matches are written by hand.
const stack = entry(
  "CP-1",
  [{ title: "Debt stack", table: 71, label: 0, amount: 1, leverage: 2, unit: "EUR millions" }],
  [
    section(
      "Chart data: debt stack",
      70,
      table(71, ["Facility", "Amount", "Cumulative leverage"], [["Term loan", "800", "3.4"]]),
    ),
  ],
);

const downside = entry(
  "CP-2A",
  [],
  [
    section(
      "T2DS.1 Scenarios",
      95,
      table(
        96,
        ["Scenario ID", "Name", "EBITDA decline s", "Cash-interest increase k"],
        [
          ["s00", "Control", "0", "0"],
          ["s01", "Cost shock", "0.1 (10%)", "0"],
        ],
      ),
    ),
    section(
      "T2DS.4 Stressed flows and metrics",
      105,
      table(106, ["Metric", "s00", "s01", "Source"], [["All-in cover (x)", "3.10", "2.00", "p"]]),
    ),
  ],
);

const cell = (display: string, exact: string) => ({ exact, display, status: "value" });
const year = (label: string, group: string) => ({
  label,
  group,
  start: "2025-04-01",
  end: "2026-03-31",
});
const model = {
  cashflow: {
    columns: [year("FY2025E", "Base case"), year("FY2025E", "Downside case")],
    rows: [{ label: "Net leverage (x)", cells: [cell("4.5x", "4.5"), cell("7.7x", "7.7")] }],
  },
};

const drawn = drawnFigures(rowProps([stack, downside], [model]).view);

it.each([
  ["the debt stack amount", "The term loan is €800m."],
  ["its cumulative leverage", "It sits at 3.4x."],
  ["a downside bar", "Cover falls to 2x under the cost shock."],
  ["the base case path", "Leverage reaches 4.50x."],
])("reads %s as drawn", (_, text) => {
  expect(repeatsDrawn(text, drawn)).toBe(true);
});

it.each([
  ["another currency", "The term loan is $800m."],
  ["another case, which the path does not label", "Leverage reaches 7.7x."],
  ["a shock the page does not draw as a figure", "EBITDA falls 10%."],
  ["no figure", "The term loan ranks first."],
])("does not read %s as a repeat", (_, text) => {
  expect(repeatsDrawn(text, drawn)).toBe(false);
});

// A money cell is drawn through displayNumber (-5.1250 in USD millions is –$5m): the set holds
// what the chart shows, not the written value.
const money = entry(
  "CP-2A",
  [],
  [
    section(
      "T2DS.1 Scenarios",
      95,
      table(
        96,
        ["Scenario ID", "Name", "EBITDA decline s", "Cash-interest increase k"],
        [
          ["s00", "Control", "0", "0"],
          ["s01", "Cost shock", "0.1 (10%)", "0"],
        ],
      ),
    ),
    section(
      "T2DS.4 Stressed flows and metrics",
      105,
      table(
        106,
        ["Metric", "s00", "s01", "Source"],
        [["Stressed FCF (USD millions)", "10.00", "-5.1250 (−USD 5.13 million)", "p"]],
      ),
    ),
  ],
);
const drawnMoney = drawnFigures(rowProps([money]).view);

it("reads a money bar as the figure the chart draws, not the written value", () => {
  expect(repeatsDrawn("Free cash flow falls to –$5m.", drawnMoney)).toBe(true);
  expect(repeatsDrawn("Free cash flow falls to −USD 5.13 million.", drawnMoney)).toBe(false);
});

it("does not record a figure after a less-than sign as a plain figure", () => {
  expect(repeatsDrawn("Cover is <0.1% of debt.", new Set(["0.1 %"]))).toBe(false);
  expect(repeatsDrawn("Cover is 0.1% of debt.", new Set(["0.1 %"]))).toBe(true);
});
