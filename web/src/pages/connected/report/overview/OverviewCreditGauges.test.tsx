import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { OverviewCreditGauges } from "./OverviewCreditGauges";
import { entry, rowProps, section, table } from "./rows.fixture";

afterEach(cleanup);

const foundation = () =>
  entry(
    "CP-1",
    [],
    [
      section(
        "Period table",
        10,
        table(
          11,
          ["Period", "Start", "End"],
          [
            ["FY2023", "2022-10-01", "2023-09-30"],
            ["FY2024", "2023-10-01", "2024-09-30"],
          ],
        ),
      ),
      section(
        "Chart data: leverage",
        20,
        table(
          21,
          [
            "Period",
            "Total debt / EBITDA",
            "Net debt / EBITDA",
            "Reporting unit",
            "Basis and limitation",
          ],
          [
            [
              "FY2023",
              "6.27",
              "5.17",
              "x",
              "Reported EBITDA; net figure before dividend (pro forma 6.02)",
            ],
            [
              "FY2024",
              "6.53",
              "4.88",
              "x",
              "Reported EBITDA; net figure before dividend (pro forma 6.02)",
            ],
          ],
        ),
      ),
      section(
        "Chart data: interest cover",
        30,
        table(
          31,
          ["Period", "EBITDA / cash interest", "Reporting unit", "Basis"],
          [["FY2024", "3.29", "x", "Reported"]],
        ),
      ),
      section(
        "Chart data: liquidity",
        40,
        table(
          41,
          ["Period", "Cash", "Undrawn committed facilities", "Reporting unit", "Basis"],
          [["FY2024", "0", "1006", "US$m", "Reported"]],
        ),
      ),
    ],
  );

const legal = (rows: string[][]) =>
  entry(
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
          rows,
        ),
      ),
    ],
  );

function gauge(label: string) {
  const parent = screen.getByText(label, { selector: "dt" }).parentElement;
  if (!parent) throw new Error(`No gauge for ${label}`);
  return within(parent);
}

it("pairs reported net and explicitly written PF with gross leverage, shows the exact-period movement, and keeps real zero", () => {
  render(<OverviewCreditGauges {...rowProps([foundation()])} />);
  const leverage = gauge("Gross leverage");
  expect(leverage.getByText("6.53x")).toBeVisible();
  expect(leverage.getByText("6.53x").closest("[data-temperature]")).toHaveAttribute(
    "data-temperature",
    "warm",
  );
  expect(leverage.getByText(/Net 4\.88x · PF net 6\.02x/)).toBeVisible();
  expect(leverage.getByText("+0.26x YoY")).toHaveClass("text-worse-mark");
  expect(gauge("Interest cover").getByText("3.29x")).toBeVisible();
  expect(gauge("Liquidity").getByText("$0m")).toBeVisible();
  expect(gauge("Liquidity").getByText(/Undrawn \$1,006m/)).toBeVisible();
});

it("marks the ordinary maintenance level and leaves the tested current value missing", () => {
  render(
    <OverviewCreditGauges
      {...rowProps([
        foundation(),
        legal([
          [
            "Incremental leverage",
            "5.00",
            "Not supplied",
            "",
            "Passes at or below",
            "x",
            "Conditional",
          ],
          [
            "Ordinary springing maintenance",
            "7.50",
            "Not supplied: certified ratio",
            "",
            "Passes at or below",
            "x",
            "Current",
          ],
        ]),
      ])}
    />,
  );
  const test = gauge("Covenant test");
  expect(test.getByText("–")).toBeVisible();
  expect(test.getByText(/Ordinary springing maintenance · level 7\.50x/)).toBeVisible();
  expect(test.queryByText(/5\.00x|4\.88x/)).toBeNull();
});

it("ranks written cushions relative to their own thresholds and omits a cash-denominated test", () => {
  render(
    <OverviewCreditGauges
      {...rowProps([
        legal([
          ["Interest cover", "2.00", "2.60", "0.60x", "Passes at or above", "x", ""],
          ["Cash level", "100", "101", "1%", "Passes at or above", "US$m", ""],
          ["Net leverage", "5.00", "4.80", "0.20x", "Passes at or below", "x", ""],
        ]),
      ])}
    />,
  );
  const test = gauge("Covenant test");
  expect(test.getByText("4.80x")).toBeVisible();
  expect(test.getByText("Hot")).toBeVisible();
  expect(test.getByText(/Net leverage · level 5\.00x/)).toBeVisible();
});

it("uses unrounded written covenant cushions at the five-percent boundary", () => {
  const handoff = (room: string) =>
    legal([["Net leverage", "5.00", "4.75", room, "Passes at or below", "x", ""]]);
  const { rerender } = render(<OverviewCreditGauges {...rowProps([handoff("0.25x")])} />);
  expect(gauge("Covenant test").getByText("Warm")).toBeVisible();
  rerender(<OverviewCreditGauges {...rowProps([handoff("0.2499999999999999x")])} />);
  expect(gauge("Covenant test").getByText("Hot")).toBeVisible();
});
