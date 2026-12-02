// OI-1 (C-S2-OI1) caller evidence: what each caller of `changeBetween` / `comparisonOf` draws for two
// consecutive actual quarters. Quarterly inputs are the retained TransDigm CP-1 and CP-1B handoffs
// (outdated evidence: shape and scope only) with FY2023 / FY2024 rewritten to Q3 2024 / Q4 2024 by
// string replacement; the shortSnapshot and earnings-delta inputs are built from the same row helper
// their own tests use. Expected values are written by hand from the handoff figures: revenue 6,585 ->
// 7,940 (+1,355, +20.6%), gross debt 19,750 -> 24,880 (+5,130, +26.0%), leverage 6.27x -> 6.53x (+0.26x).
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry } from "../../../publishedReport";
import { entry, section, table } from "../../overview/rows.fixture";
import { cp1Entry, leadProps } from "../fixtures/load";
import { EarningsDebtTile } from "../foundation/EarningsDebt";
import {
  cashLadder,
  earningsAgainstDebt,
  interestCover,
  netDebtView,
  segmentView,
} from "../foundation/foundationData";
import { periodStrip } from "../foundation/periodsData";
import { gaugeChange } from "../foundation/Gauges";
import { earningsDelta } from "../earningsDeltaData";
import { readKeyFigures } from "../shortSnapshotData";

afterEach(cleanup);

const PAIR = { from: "Q3 2024", to: "Q4 2024" };

/** The retained CP-1 with its two fiscal years rewritten as two consecutive quarters (a mutated entry, not a real handoff). */
const quarterly = (input: OutputEntry): OutputEntry =>
  JSON.parse(
    JSON.stringify(input).replaceAll("FY2023", "Q3 2024").replaceAll("FY2024", "Q4 2024"),
  ) as OutputEntry;

describe("Earnings and debt (foundationData, earningsDebtGeometry)", () => {
  it("draws the QoQ change of each measure between Q3 and Q4 2024", () => {
    const read = earningsAgainstDebt(quarterly(cp1Entry()));
    expect(read?.comparison).toEqual(PAIR);
    const change = (label: string) =>
      read?.measures.find((measure) => measure.label === label)?.change;
    expect(change("Revenue")).toBe("1355");
    expect(change("Gross debt")).toBe("5130");
  });

  it("names the badge's comparator QoQ in the rendered card", () => {
    render(<EarningsDebtTile lead={leadProps(quarterly(cp1Entry()))} />);
    const tile = screen.getByRole("region", { name: "Earnings and debt" });
    const labels = [...tile.querySelectorAll("[aria-label]")].map(
      (node) => node.getAttribute("aria-label") ?? "",
    );
    expect(labels).toContain("rose 20.6% quarter on quarter, better");
    expect(labels).toContain("rose 26.0% quarter on quarter, worse");
    expect(labels).toContain("rose 0.26x quarter on quarter, worse");
    expect(tile.textContent).toContain("+20.6% QoQ");
    expect(tile.textContent).toContain("+0.26x QoQ");
    expect(tile.textContent).not.toMatch(/year on year|YoY/);
  });

  it("is unchanged for the annual pair: year on year", () => {
    render(<EarningsDebtTile lead={leadProps(cp1Entry())} />);
    const tile = screen.getByRole("region", { name: "Earnings and debt" });
    expect(tile.textContent).toContain("+20.6% YoY");
    expect(tile.textContent).not.toContain("QoQ");
  });
});

describe("the comparisonOf consumers (foundationData, periodsData)", () => {
  it("pair Q3 and Q4 2024 for the cash ladder, net debt, segments and the period strip", () => {
    const input = quarterly(cp1Entry());
    expect(cashLadder(input)?.comparison).toEqual(PAIR);
    expect(netDebtView(input)?.comparison).toEqual(PAIR);
    expect(segmentView(input)?.comparison).toEqual(PAIR);
    expect(periodStrip(input).comparison).toEqual(PAIR);
  });
});

describe("gaugeChange (Financial foundation gauge and Overview strip)", () => {
  const point = (period: string, written: string) => ({
    period,
    written,
    unit: "x",
    basis: "Total debt / EBITDA",
    line: 1,
    tableLine: 1,
  });

  it("draws a QoQ change for consecutive quarters", () => {
    const change = gaugeChange(
      point("Q4 2024", "6.53x"),
      point("Q3 2024", "6.27x"),
      "leverage",
      true,
    );
    expect(change?.sign).toBe(1);
    expect(change?.text).toBe("+0.26x QoQ");
  });

  it("draws no change for quarters that are not consecutive", () => {
    expect(
      gaugeChange(point("Q4 2024", "6.53x"), point("Q2 2024", "6.27x"), "leverage", true),
    ).toBeNull();
  });
});

describe("earningsDeltaData", () => {
  const revenue = (priorPeriod: string, currentPeriod: string) => {
    const headers = [
      "Measure",
      "Prior period",
      "Prior",
      "Current period",
      "Current",
      "Reporting unit",
    ];
    const output = entry(
      "CP-1B",
      [],
      [
        section(
          "Chart data: prior and current results",
          1,
          table(3, headers, [["Revenue", priorPeriod, "100", currentPeriod, "150", "US$m"]]),
        ),
      ],
    );
    const { movers } = earningsDelta(output);
    if (movers.kind !== "ready") throw new Error("expected prior and current figures");
    return movers.groups[0]?.rows[0];
  };

  it("computes the change between consecutive quarters", () => {
    expect(revenue("Q3 2024", "Q4 2024")?.change).toMatchObject({ text: "+50", basis: "computed" });
  });

  it("computes none between quarters two apart", () => {
    expect(revenue("Q2 2024", "Q4 2024")?.change ?? null).toBeNull();
  });
});

describe("shortSnapshotData stays year-only", () => {
  const figures = (first: string, second: string) => {
    const input = entry(
      "CP-L10",
      [],
      [
        section(
          "Key figures",
          10,
          table(
            11,
            ["Measure", "Value", "Period", "Source"],
            [
              ["Revenue", "USD 100m", first, "Canonical data foundation (CP-1)"],
              ["Revenue", "USD 120m", second, "Canonical data foundation (CP-1)"],
            ],
          ),
        ),
      ],
    );
    const read = readKeyFigures(input);
    if (read.state !== "ready") throw new Error(read.reason);
    return read.figures.map(({ change }) => change);
  };

  it("prints no change between consecutive quarters", () => {
    expect(figures("Q3 2024", "Q4 2024").every((change) => change === null)).toBe(true);
  });

  it("still prints the change between fiscal years a year apart", () => {
    expect(figures("FY2023", "FY2024").some((change) => change !== null)).toBe(true);
  });
});

describe("the CP-1 cover and the periods strip (C-S2-OI1: the cover's QoQ change stays)", () => {
  // Cover 2.71x (FY2023) -> 3.29x (FY2024) in the retained table: 3.29 - 2.71 = 0.58.
  it("draws the QoQ change 0.58 between Q3 and Q4 2024", () => {
    const cover = interestCover(quarterly(cp1Entry()));
    expect(cover?.comparison).toEqual(PAIR);
    expect(cover?.change).toMatchObject({ text: "0.58", stated: false, sign: 1 });
  });

  it("is unchanged for the annual pair: FY2023 to FY2024", () => {
    const cover = interestCover(cp1Entry());
    expect(cover?.comparison).toEqual({ from: "FY2023", to: "FY2024" });
    expect(cover?.change).toMatchObject({ text: "0.58", stated: false, sign: 1 });
  });

  it("marks Q3 and Q4 2024 as the compared pair on the periods strip", () => {
    const strip = periodStrip(quarterly(cp1Entry()));
    expect(strip.comparison).toEqual(PAIR);
    expect(strip.axis.map(({ label, compared }) => [label, compared])).toEqual([
      ["Q3 2024", "from"],
      ["Q4 2024", "to"],
    ]);
  });
});
