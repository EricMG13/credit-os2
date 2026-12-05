import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { statedNetProForma } from "./creditGaugeData";
import { OverviewCreditGauges } from "./OverviewCreditGauges";
import type { Point } from "./read";
import { entry, rowProps, section, table } from "./rows.fixture";

afterEach(cleanup);

type Missing = { gross?: boolean; cash?: boolean; undrawn?: boolean };

const foundation = ({ gross, cash, undrawn }: Missing = {}) =>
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
              gross ? "Not supplied: not stated" : "6.27",
              "5.17",
              "x",
              "Reported EBITDA; net figure before dividend (pro forma 6.02)",
            ],
            [
              "FY2024",
              gross ? "Not supplied: not stated" : "6.53",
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
          [
            [
              "FY2024",
              cash ? "Not supplied: not stated" : "0",
              undrawn ? "Not supplied: not stated" : "1006",
              "US$m",
              "Reported",
            ],
          ],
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

// G-3: the gauges are kit tiles, not a definition list; a gauge is the tile that holds its label.
function gauge(label: string) {
  const parent = screen.getByText(label).closest("[data-covenant], .grid > *");
  if (!(parent instanceof HTMLElement)) throw new Error(`No gauge for ${label}`);
  return within(parent);
}

it("pairs reported net and explicitly written PF with gross leverage, shows the exact-period movement, and keeps real zero", () => {
  render(<OverviewCreditGauges {...rowProps([foundation()])} />);
  const leverage = gauge("Gross leverage");
  expect(leverage.getByText("6.53x")).toBeVisible();
  // G-3: temperature is a dot, never a word or a tint.
  expect(
    leverage.getByText("6.53x").parentElement?.querySelector('[data-temperature="warm"]'),
  ).not.toBeNull();
  // G-7: the change is a badge; its colour role is the badge's tone.
  expect(leverage.getByText("+0.26x YoY").closest("[data-tone]")).toHaveAttribute(
    "data-tone",
    "worse",
  );
  expect(gauge("Interest cover").getByText("3.29x")).toBeVisible();
  expect(gauge("Liquidity").getByText("$0m")).toBeVisible();
  expect(gauge("Undrawn facilities").getByText("$1,006m")).toBeVisible();
});

it("draws net leverage with its PF as its own tile when gross leverage is not supplied", () => {
  render(<OverviewCreditGauges {...rowProps([foundation({ gross: true })])} />);
  expect(screen.queryByText("Gross leverage")).toBeNull();
  const net = gauge("Net leverage");
  expect(net.getByText("4.88x")).toBeVisible();
  expect(net.getByText(/PF 6\.02x/)).toBeVisible();
});

it("draws net leverage in its own tile beside gross leverage, with the PF on the net tile", () => {
  render(<OverviewCreditGauges {...rowProps([foundation()])} />);
  expect(gauge("Gross leverage").queryByText(/4\.88x|PF/)).toBeNull();
  expect(gauge("Net leverage").getByText("4.88x")).toBeVisible();
});

it("draws undrawn facilities as their own tile, with no Liquidity tile when cash is not supplied", () => {
  render(<OverviewCreditGauges {...rowProps([foundation({ cash: true })])} />);
  expect(screen.queryByText("Liquidity")).toBeNull();
  expect(gauge("Undrawn facilities").getByText("$1,006m")).toBeVisible();
});

it("draws no undrawn text and no Liquidity tile when neither is supplied", () => {
  render(<OverviewCreditGauges {...rowProps([foundation({ cash: true, undrawn: true })])} />);
  expect(screen.queryByText("Liquidity")).toBeNull();
  expect(screen.queryByText(/Undrawn/)).toBeNull();
});

it("draws no covenant element when no covenant test is written (§1.9.6)", () => {
  const { container } = render(<OverviewCreditGauges {...rowProps([foundation()])} />);
  expect(container.querySelector("[data-covenant]")).toBeNull();
  expect(screen.queryByText("Covenant test")).toBeNull();
});

it.each([
  ["only a percent row", [["Liquidity", "20", "25", "5%", "Passes at or above", "%", ""]]],
  [
    "no threshold written",
    [["Net leverage", "Not supplied: not stated", "4.70", "", "Passes at or below", "x", ""]],
  ],
])("draws no covenant element when the table has no drawable test: %s (§1.9.6)", (_name, rows) => {
  const { container } = render(<OverviewCreditGauges {...rowProps([legal(rows)])} />);
  expect(container.querySelector("[data-covenant]")).toBeNull();
  expect(screen.queryByText("Covenant test")).toBeNull();
});

it("names the covenant dot as the tile dots are named, from the exact headroom, in the kit tooltip", () => {
  // Headroom 0.30x on a 5.00x limit is 6% of the limit: warm, band 5%-15% (hand-worked).
  render(
    <OverviewCreditGauges
      {...rowProps([
        legal([["Net leverage", "5.00", "4.70", "0.30x", "Passes at or below", "x", ""]]),
      ])}
    />,
  );
  const dot = gauge("Covenant test").getByLabelText("warm: 5% to 15% band");
  expect(dot).toHaveAttribute("data-temperature", "warm");
  expect(dot).not.toHaveAttribute("title");
});

it("keeps a covenant headroom of one third exact: 1.0x on a 3.0x limit is 33.3%, no dot", () => {
  render(
    <OverviewCreditGauges
      {...rowProps([
        legal([["Net leverage", "3.00", "2.00", "1.00x", "Passes at or below", "x", ""]]),
      ])}
    />,
  );
  expect(gauge("Covenant test").queryByLabelText(/^(?:warm|hot): /)).toBeNull();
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
  expect(test.getByLabelText(/^hot: /)).toHaveAttribute("data-temperature", "hot");
  expect(test.getByText(/Net leverage · level 5\.00x/)).toBeVisible();
});

it("uses unrounded written covenant cushions at the five-percent boundary", () => {
  const handoff = (room: string) =>
    legal([["Net leverage", "5.00", "4.75", room, "Passes at or below", "x", ""]]);
  const { rerender } = render(<OverviewCreditGauges {...rowProps([handoff("0.25x")])} />);
  expect(gauge("Covenant test").getByLabelText(/^warm: /)).toBeVisible();
  rerender(<OverviewCreditGauges {...rowProps([handoff("0.2499999999999999x")])} />);
  expect(gauge("Covenant test").getByLabelText(/^hot: /)).toBeVisible();
});

it("keeps every covenant test's written basis and limitation in the gauge's trace, naming its tests", async () => {
  render(
    <OverviewCreditGauges
      {...rowProps([
        legal([
          [
            "Net leverage",
            "5.00",
            "4.80",
            "0.20x",
            "Passes at or below",
            "x",
            "Not the tested ratio",
          ],
          [
            "Incurrence leverage",
            "7.25",
            "Not supplied",
            "",
            "Passes at or below",
            "x",
            "Conditional on new debt",
          ],
          [
            "Cash level",
            "100",
            "150",
            "50%",
            "Passes at or above",
            "US$m",
            "Conditional on new debt",
          ],
        ]),
      ])}
    />,
  );
  const test = gauge("Covenant test");
  expect(test.queryByText(/Not the tested ratio|Conditional on new debt/)).toBeNull();
  fireEvent.click(test.getByRole("button", { name: /2 limitations/i }));
  const pane = within(await screen.findByRole("dialog"));
  const limitations = within(pane.getByRole("region", { name: "Limitations" }));
  expect(limitations.getByText("Net leverage: Not the tested ratio")).toBeVisible();
  expect(
    limitations.getByText("Incurrence leverage, Cash level: Conditional on new debt"),
  ).toBeVisible();
});

const netPoint = (basis: string) => ({ figure: "4.88", basis }) as Point;

it.each([
  "Net debt excludes leases; gross pro forma 5.10x",
  "Net debt as reported; pro forma 2024.",
  "Net debt as reported; pro forma 6.02",
  "Net figure before dividend; gross pro forma 5.10x",
  "Net figure before dividend, gross (pro forma 5.10)",
  "Net figure before dividend (gross pro forma 5.10)",
  "Pro forma net leverage not stated; pro forma 2024.",
  "Pro forma net leverage 2024.",
  "Pro forma net debt 22967.",
  "Pro forma net debt 23.1bn",
  "Pro forma net leverage 5.50x; net pro forma 6.02x",
])("draws no PF net from a figure not labelled net pro forma: %s", (basis) => {
  expect(statedNetProForma(netPoint(basis))).toBeNull();
});

it.each([
  ["Carrying debt; net pro forma 6.02x after the dividend", "6.02"],
  ["Pro forma net leverage of 5.50x.", "5.50"],
  ["Pro forma net debt / EBITDA 6.02; reported EBITDA", "6.02"],
  ["Net leverage pro forma: 5.55x", "5.55"],
  ["Carrying debt; net figure before the 2024-10-18 dividend payment (pro forma 6.02)", "6.02"],
])("reads a value labelled net pro forma: %s", (basis, expected) => {
  expect(statedNetProForma(netPoint(basis))).toBe(expected);
});

it("marks covenant headroom by the desk's band: 6% is hot where hot is below 10%", () => {
  const props = rowProps([
    legal([["Net leverage", "5.00", "4.70", "0.30x", "Passes at or below", "x", ""]]),
  ]);
  const snapshot = { ...props.snapshot, creditBands: { covenant_headroom: [25, 10] } };
  const { container } = render(<OverviewCreditGauges {...props} snapshot={snapshot} />);
  expect(container.querySelector("[data-covenant] [data-temperature]")).toHaveAttribute(
    "data-band",
    "below 10%: hot band",
  );
});
