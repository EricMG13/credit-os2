// D-WRP1-003, at the reader surface (ruling D156, fail closed): a non-margin row of the earnings
// table takes the heading's money unit only where its label is a money line item. Synthetic CP-1B
// handoff; the rows are ratios and a count written as bare numbers, and the key is written by hand.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { entry, table } from "../overview/rows.fixture";
import { modulePage } from "./lead.page";

afterEach(cleanup);

it.each([
  "FFO/Debt",
  "FCF/Debt",
  "FCF conversion",
  "Gearing",
  "Capex % of revenue",
  "Book-to-bill",
  "Subscribers (000s)",
  // A money word in a label that is no money amount.
  "Weighted average cost of debt",
  "Cost of debt",
  "Liquidity runway (months)",
  "Cash runway",
  "Debt maturity (years)",
  "Average debt maturity",
  "Debt tenor (years)",
  "Sales volume (kt)",
  "Sales volumes",
  "Revenue CAGR",
])("draws %s as written, with no money unit", (label) => {
  const section = {
    heading: "T4.4 Financial performance",
    level: 3,
    line: 1,
    blocks: [
      { type: "text" as const, line: 2, end: 2, text: "All money amounts are USD millions." },
      table(
        4,
        ["Line Item", "FY2023", "FY2024"],
        [
          ["Revenue", "100", "120"],
          [label, "0.18", "0.21"],
        ],
      ),
    ],
  };
  render(modulePage(entry("CP-1B", [], [section]), "CP-1B", "Earnings"));
  const rows = within(screen.getByRole("region", { name: "Results table" })).getAllByRole("row");
  const cellsOf = (measure: string) =>
    [...(rows.find((row) => row.textContent.startsWith(measure))?.querySelectorAll("th, td") ?? [])]
      .slice(1, 3)
      .map((cell) => cell.textContent.trim());
  expect(cellsOf(label)).toEqual(["0.18", "0.21"]);
  expect(cellsOf("Revenue")).toEqual(["$100m", "$120m"]);
});
