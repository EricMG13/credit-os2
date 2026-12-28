// T-WRP1-017-I02 (D-WRP1-003). Synthetic CP-1B handoff in the shape of the retained T4.4 table
// (fixtures/cp1b_tdg_fy2024.json: the unit sentence, then `Line Item | FY…` columns), with no
// Headline results and no chart table, and one ratio row written as a bare number.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { entry, table } from "../overview/rows.fixture";
import { modulePage } from "./lead.page";

afterEach(cleanup);

const statement = (sentence: string) => ({
  heading: "T4.4 Financial performance",
  level: 3,
  line: 1,
  blocks: [
    { type: "text" as const, line: 2, end: 2, text: sentence },
    table(
      4,
      ["Line Item", "FY2023", "FY2024"],
      [
        ["Revenue", "100", "120"],
        ["Net leverage", "5.2", "4.8"],
      ],
    ),
  ],
});

const draw = (sentence: string) =>
  render(modulePage(entry("CP-1B", [], [statement(sentence)]), "CP-1B", "Earnings"));

/** The Results table's row for a measure, as the cells it reads (the measure first). */
function resultRow(measure: string) {
  const results = screen.getByRole("region", { name: "Results table" });
  const row = within(results)
    .getAllByRole("row")
    .find((one) => one.textContent.startsWith(measure));
  if (!row) throw new Error(`no ${measure} row`);
  return [...row.querySelectorAll("th, td")].map((cell) => cell.textContent.trim());
}

function expectBareRatio() {
  const ratio = resultRow("Net leverage");
  expect(ratio.join(" | ")).not.toMatch(/[$£€]|USD|million|\d\s?m\b/);
  expect(ratio.slice(1, 3)).toEqual(["5.2", "4.8"]);
}

const moneyRow = () => resultRow("Revenue").slice(1, 3);

describe("F-WRP1-017 defect", () => {
  // The case's own sentence.
  it("bare ratio row gets no currency", () => {
    draw("All money amounts are in USD millions.");
    expectBareRatio();
    expect(moneyRow()).toEqual(["$100m", "$120m"]);
  });

  // The retained handoff's wording, which the page reads as the money unit.
  it("bare ratio row gets no currency under the retained unit sentence", () => {
    draw("All money amounts are USD millions.");
    expect(moneyRow()).toEqual(["$100m", "$120m"]);
    expectBareRatio();
  });
});
