import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { Block } from "../../publishedReport";
import { JudgementRow } from "./JudgementRow";
import { entry, rowProps, section, table } from "./rows.fixture";

// Ruling docs/rulings/2026-12-01-lead-less-prose.md. The expected state of each paragraph is
// written by hand from the ruling: it is collapsed only when it repeats a figure, same value and
// unit, that a structured part of the Overview draws.
afterEach(cleanup);

const CONTRARY = "Contrary evidence and what would change the view";
const words = (line: number, text: string): Block => ({ type: "text", line, end: line, text });

function view(findings: string[], contrary: string[] = []) {
  const lead = entry(
    "CP-2",
    [],
    [
      { heading: "Findings", level: 2, line: 2, blocks: [] },
      {
        heading: "Key findings",
        level: 3,
        line: 3,
        blocks: findings.map((text, at) => words(10 + at, text)),
      },
      {
        heading: CONTRARY,
        level: 3,
        line: 40,
        blocks: contrary.map((text, at) => words(41 + at, text)),
      },
    ],
  );
  // Draws, on the covenant gauge: current 5.20x and level 6.00x.
  const legal = entry(
    "CP-4",
    [
      {
        title: "Covenant headroom",
        table: 51,
        label: [0],
        threshold: 1,
        current: 2,
        headroom: 3,
        direction: 4,
      },
    ],
    [
      section(
        "Chart data: covenant headroom",
        50,
        table(
          51,
          [
            "Test",
            "Threshold",
            "Current",
            "Headroom",
            "Direction",
            "Reporting unit",
            "Basis and limitation",
          ],
          [["Net leverage", "6.00", "5.20", "0.80x", "Passes at or below", "x", ""]],
        ),
      ),
    ],
  );
  // Draws, on the maturity wall: 1,250 in USD millions.
  const foundation = entry(
    "CP-1",
    [{ title: "Debt maturities", table: 61, columns: [1], unit: "USD millions" }],
    [section("Chart data: maturities", 60, table(61, ["Period", "Amount"], [["FY2027", "1,250"]]))],
  );
  const props = rowProps([legal, foundation]);
  return { ...props, view: { ...props.view, lead } };
}

const OPEN = [
  "Leverage rose to 6.5x after the dividend.",
  "Margins fell 120 bps on input costs.",
  "Liquidity is ample.",
  // Same value as a drawn figure, another unit.
  "The coupon stepped up to 5.2%.",
  "About 1,250 sites are leased.",
  "The sterling notes are £1,250m.",
  // Another scale is not compared: unsure stays open.
  "The wall is $1.25bn.",
  // Another sign is another value.
  "Leverage moved -5.2x on the restatement.",
];

it.each(OPEN)("keeps open a lead-less paragraph repeating no drawn figure: %s", (text) => {
  render(<JudgementRow {...view([text])} />);
  const findings = within(screen.getByRole("region", { name: "Key findings" }));
  expect(findings.getByText(text)).toBeVisible();
  expect(findings.getByText(text).closest("details")).toBeNull();
});

// Ruling docs/rulings/2026-12-08-shaped-credit-narrative.md supersedes 2026-12-01-lead-less-prose.md:
// prose in JudgementRow is rendered open as claim-first shaped narrative cards with zero
// figure-repeat collapsing and zero <details> summary hiding.
it.each([
  "Net leverage reached 5.2x at the test date.",
  "The test is set at 6.00x.",
  "The wall is $1,250m.",
  "The wall is USD 1,250 million.",
  "The wall is US$1,250m in one year.",
])("keeps open a paragraph even when it repeats a drawn figure: %s", (text) => {
  render(<JudgementRow {...view([text])} />);
  const findings = within(screen.getByRole("region", { name: "Key findings" }));
  const shown = findings.getByText(text);
  expect(shown).toBeVisible();
  expect(shown.closest("details")).toBeNull();
  expect(screen.queryByText("Key findings", { selector: "summary" })).toBeNull();
  expect(screen.queryByText("Read the module's text")).toBeNull();
});

it("renders a combined contrary passage open under its combined heading without collapsing", () => {
  const text = "Headroom returns if leverage falls from 5.20x.";
  render(<JudgementRow {...view([], [text])} />);
  const against = within(screen.getByRole("region", { name: CONTRARY }));
  const shown = against.getByText(text);
  expect(shown).toBeVisible();
  expect(shown.closest("details")).toBeNull();
  expect(against.queryByText(CONTRARY, { selector: "summary" })).toBeNull();
});

it("renders a paragraph with a Lead line open with both headline and body visible", () => {
  render(<JudgementRow {...view(["Lead: Cash cover holds\nCash covers interest twice."])} />);
  const headline = screen.getByText("Cash cover holds");
  const body = screen.getByText("Cash covers interest twice.");
  expect(headline).toBeVisible();
  expect(body).toBeVisible();
  expect(headline.closest("details")).toBeNull();
  expect(body.closest("details")).toBeNull();
});
