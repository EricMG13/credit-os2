import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { entry, section, table } from "../../overview/rows.fixture";
import { leadProps } from "../fixtures/load";
import { FoundationLead } from "./Foundation";

afterEach(cleanup);

function withMargins(headers: string[], rows: string[][]) {
  return entry("CP-1", [], [section("T4.10 KPI dashboard", 40, table(41, headers, rows))]);
}

it("draws only margins in period order and computes basis points from the written values", () => {
  const input = withMargins(
    ["KPI Category", "Metric Name", "FY2024", "FY2023", "Analyst Note"],
    [
      ["Growth", "Revenue growth", "20.58%", "17.8%", "Excluded from this slot."],
      ["Margin", "Reported EBITDA margin", "48.022670%", "47.805619%", "Reported EBITDA."],
      ["Margin", "Gross margin", "60.00%", "40.00%", "Definition held."],
      ["Margin", "Operating margin", "0%", "Not supplied: prior not disclosed.", ""],
    ],
  );
  render(<FoundationLead {...leadProps(input)} />);
  const scope = within(screen.getByRole("region", { name: "Margins and KPIs" }));
  expect(scope.getAllByRole("columnheader").map((item) => item.textContent.trim())).toEqual([
    "Metric",
    "FY23",
    "FY24",
    "Δ YoY",
    "Sources",
  ]);
  const report = within(scope.getByRole("row", { name: /Reported EBITDA margin/ }));
  expect(report.getByText("47.8%")).toBeVisible();
  expect(report.getByText("48.0%")).toBeVisible();
  // G-7: the change is the kit badge; the margin dumbbell and change bar are retired.
  expect(report.getByText("+22bps YoY")).toBeVisible();
  // O-10: the EBITDA margin is in the owner's direction table (higher is better), so the badge says so.
  expect(report.getByRole("img", { name: "rose 22bps year on year, better" })).toBeVisible();

  const gross = within(scope.getByRole("row", { name: /Gross margin/ }));
  expect(gross.getByRole("img", { name: "rose 2,000bps year on year" })).toBeVisible();
  const missing = within(scope.getByRole("row", { name: /Operating margin/ }));
  expect(missing.getByText("0.0%")).toBeVisible();
  expect(missing.getAllByText("–")).toHaveLength(2);
  expect(scope.queryByText("Revenue growth")).toBeNull();
  expect(scope.queryByText(/prior not disclosed/)).toBeNull();
});

it("shows fiscal levels without deriving a YoY change across a skipped year", () => {
  const input = withMargins(
    ["KPI Category", "Metric Name", "FY2022", "FY2024"],
    [["Margin", "Gross margin", "40.00%", "60.00%"]],
  );
  render(<FoundationLead {...leadProps(input)} />);
  const scope = within(screen.getByRole("region", { name: "Margins and KPIs" }));
  expect(scope.getByRole("columnheader", { name: "FY22" })).toBeVisible();
  expect(scope.getByRole("columnheader", { name: "FY24" })).toBeVisible();
  expect(scope.getByText("–")).toBeVisible();
  expect(scope.queryByRole("img")).toBeNull();
});

it("retains an accounting negative and distinguishes it from an unstated percentage", () => {
  const input = withMargins(
    ["KPI Category", "Metric Name", "FY2023", "FY2024"],
    [
      ["Margin", "Operating margin", "(2.50%)", "0.0%"],
      ["Margin", "Gross margin", "4.0%", "Not supplied: current year withheld."],
    ],
  );
  render(<FoundationLead {...leadProps(input)} />);
  const scope = within(screen.getByRole("region", { name: "Margins and KPIs" }));
  const operating = within(scope.getByRole("row", { name: /Operating margin/ }));
  expect(operating.getByText("(2.5%)")).toBeVisible();
  expect(operating.getByText("+250bps YoY")).toBeVisible();
  const gross = within(scope.getByRole("row", { name: /Gross margin/ }));
  expect(gross.getAllByText("–")).toHaveLength(2);
});

it("collapses wholly absent margin rows and preserves their table on demand", () => {
  const input = withMargins(
    ["KPI Category", "Metric Name", "FY2023", "FY2024"],
    [["Margin", "Operating margin", "Not supplied: prior unavailable.", ""]],
  );
  render(<FoundationLead {...leadProps(input)} />);
  const scope = within(screen.getByRole("region", { name: "Margins and KPIs" }));
  const summary = scope.getByText("1 margin · no percentages supplied");
  const disclosure = summary.closest("details");
  expect(disclosure).not.toHaveAttribute("open");
  fireEvent.click(summary);
  expect(disclosure).toHaveAttribute("open");
  expect(scope.getByRole("row", { name: /Operating margin/ })).toBeVisible();
});

// G-28 fix round 1: a chosen kind keeps every column of that kind, and the change compares only
// the two latest that are adjacent for it. Expected values are written by hand.
import { readMargins } from "./Margins";

const KPI = ["KPI Category", "Metric Name"];

it("Quarter keeps both consecutive quarters and draws their change as QoQ", () => {
  const input = withMargins(
    [...KPI, "Q2 2025", "Q3 2025"],
    [["Margin", "Gross margin", "40.00%", "60.00%"]],
  );
  const data = readMargins({ entry: input }, "Quarter");
  expect(data?.periods).toEqual(["Q2 2025", "Q3 2025"]);
  expect(data?.comparator).toBe("QoQ");
  expect(data?.rows[0]?.exact).toBe("20.00");
});

it("Quarter spans the year end: Q4 2024 to Q1 2025 is a QoQ change", () => {
  const input = withMargins(
    [...KPI, "Q4 2024", "Q1 2025"],
    [["Margin", "Gross margin", "50.00%", "55.00%"]],
  );
  const data = readMargins({ entry: input }, "Quarter");
  expect(data?.periods).toEqual(["Q4 2024", "Q1 2025"]);
  expect(data?.comparator).toBe("QoQ");
  expect(data?.rows[0]?.exact).toBe("5.00");
});

it("Quarter with the same quarter a year apart draws both columns and labels the change YoY", () => {
  const input = withMargins(
    [...KPI, "Q3 2024", "Q3 2025"],
    [["Margin", "Gross margin", "40.00%", "60.00%"]],
  );
  const data = readMargins({ entry: input }, "Quarter");
  expect(data?.periods).toEqual(["Q3 2024", "Q3 2025"]);
  expect(data?.comparator).toBe("YoY");
  expect(data?.rows[0]?.exact).toBe("20.00");
});

it("Quarter with quarters neither adjacent nor a year apart draws both and no change column", () => {
  const input = withMargins(
    [...KPI, "Q1 2025", "Q3 2025"],
    [["Margin", "Gross margin", "40.00%", "60.00%"]],
  );
  const data = readMargins({ entry: input }, "Quarter");
  expect(data?.periods).toEqual(["Q1 2025", "Q3 2025"]);
  expect(data?.comparator).toBeNull();
  expect(data?.rows[0]?.exact).toBeNull();
});

it("FY and LTM stay year on year, one kind each", () => {
  const input = withMargins(
    [...KPI, "FY2023", "FY2024", "LTM Dec-2024"],
    [["Margin", "Gross margin", "40.00%", "60.00%", "62.00%"]],
  );
  const fy = readMargins({ entry: input }, "FY");
  expect(fy?.periods).toEqual(["FY2023", "FY2024"]);
  expect(fy?.comparator).toBe("YoY");
  const ltm = readMargins({ entry: input }, "LTM");
  expect(ltm?.periods).toEqual(["LTM Dec-2024"]);
  expect(ltm?.comparator).toBe("YoY");
  expect(ltm?.rows[0]?.exact).toBeNull();
});

it("S3-T9b: a chosen FY keeps the latest period form only, as the annual view does", () => {
  const input = withMargins(
    [...KPI, "FY2023", "FY2024", "CY2024"],
    [["Margin", "Gross margin", "40.00%", "60.00%", "61.00%"]],
  );
  const fy = readMargins({ entry: input }, "FY");
  // The latest column is CY2024, so its form is the one kept: FY2023 and FY2024 are not set beside it.
  expect(fy?.periods).toEqual(["CY2024"]);
});

it("reads bare decimal margin cells when the Metric Name declares a percent unit like (rate, %)", () => {
  const input = withMargins(
    [...KPI, "FY2024", "FY2025", "Analyst Note"],
    [
      [
        "Margin",
        "Adjusted EBITDA margin, issuer-reported (rate, %)",
        "36.1",
        "37.5",
        "Issuer rates.",
      ],
      ["Margin", "Reported EBITDA margin (%)", "34.33", "33.89", "Reported."],
      ["Margin", "Unannotated margin without percent", "12.5", "14.0", "No unit in name or cell."],
    ],
  );
  render(<FoundationLead {...leadProps(input)} />);
  const scope = within(screen.getByRole("region", { name: "Margins and KPIs" }));
  const adjusted = within(scope.getByRole("row", { name: /Adjusted EBITDA margin/ }));
  expect(adjusted.getByText("36.1%")).toBeVisible();
  expect(adjusted.getByText("37.5%")).toBeVisible();
  expect(adjusted.getByText("+140bps YoY")).toBeVisible();

  const reported = within(scope.getByRole("row", { name: /Reported EBITDA margin/ }));
  expect(reported.getByText("34.3%")).toBeVisible();
  expect(reported.getByText("33.9%")).toBeVisible();
  expect(reported.getByText("–44bps YoY")).toBeVisible();

  const unannotated = within(scope.getByRole("row", { name: /Unannotated margin/ }));
  expect(unannotated.getAllByText("–")).toHaveLength(3);
});
