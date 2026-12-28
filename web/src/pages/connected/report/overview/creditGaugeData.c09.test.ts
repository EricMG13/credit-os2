import { describe, expect, it } from "vitest";
import { overviewCovenant } from "./creditGaugeData";
import { entry, rowProps, section, table } from "./rows.fixture";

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

describe("overviewCovenant (C-09)", () => {
  it("prioritizes ordinary financial maintenance covenant over a tighter ratio-based incurrence basket", () => {
    const view = rowProps([
      legal([
        [
          "Restricted Payment Incurrence Test",
          "4.50",
          "2.90",
          "1.60x",
          "Passes at or below",
          "x",
          "Incurrence basket for restricted payments.",
        ],
        [
          "RCF Springing Financial Maintenance — Consolidated First Lien Net Leverage",
          "5.50",
          "2.90",
          "2.60x",
          "Passes at or below",
          "x",
          "Tested when RCF drawn > 35%.",
        ],
      ]),
    ]).view;

    const result = overviewCovenant(view);
    expect(result.test?.label).toBe(
      "RCF Springing Financial Maintenance — Consolidated First Lien Net Leverage",
    );
    expect(result.test?.threshold.text).toBe("5.50");
    expect(result.test?.current.text).toBe("2.90");
  });

  it("keeps the ordinary maintenance covenant even when its current ratio is missing instead of substituting an incurrence test", () => {
    const view = rowProps([
      legal([
        [
          "Incremental Ratio Debt Incurrence Test",
          "4.50",
          "2.90",
          "1.60x",
          "Passes at or below",
          "x",
          "Incurrence only.",
        ],
        [
          "RCF Springing Maintenance Covenant",
          "5.50",
          "Not supplied: not certified",
          "",
          "Passes at or below",
          "x",
          "Springing at 35% drawn.",
        ],
      ]),
    ]).view;

    const result = overviewCovenant(view);
    expect(result.test?.label).toBe("RCF Springing Maintenance Covenant");
    expect(result.test?.threshold.text).toBe("5.50");
    expect(result.test?.current.value).toBeNull();
  });

  it("excludes incurrence baskets when general covenants have no maintenance keyword", () => {
    const view = rowProps([
      legal([
        [
          "RP Basket Leverage Test",
          "4.00",
          "3.50",
          "0.50x",
          "Passes at or below",
          "x",
          "Restricted payment basket.",
        ],
        [
          "Consolidated Net Leverage",
          "5.00",
          "4.20",
          "0.80x",
          "Passes at or below",
          "x",
          "Primary test.",
        ],
      ]),
    ]).view;

    const result = overviewCovenant(view);
    expect(result.test?.label).toBe("Consolidated Net Leverage");
    expect(result.test?.threshold.text).toBe("5.00");
  });

  it("falls back to incurrence tests when only incurrence tests exist", () => {
    const view = rowProps([
      legal([
        [
          "Restricted Payment Incurrence Test",
          "4.50",
          "2.90",
          "1.60x",
          "Passes at or below",
          "x",
          "Incurrence only.",
        ],
      ]),
    ]).view;

    const result = overviewCovenant(view);
    expect(result.test?.label).toBe("Restricted Payment Incurrence Test");
    expect(result.test?.threshold.text).toBe("4.50");
  });

  it("excludes alternative/acquisition maintenance covenants when an ordinary maintenance covenant exists", () => {
    const view = rowProps([
      legal([
        [
          "Alternative Acquisition Maintenance Covenant",
          "4.50",
          "4.20",
          "0.30x",
          "Passes at or below",
          "x",
          "Acquisition spike.",
        ],
        [
          "RCF Springing Maintenance Covenant",
          "5.50",
          "2.90",
          "2.60x",
          "Passes at or below",
          "x",
          "Ordinary maintenance.",
        ],
      ]),
    ]).view;

    const result = overviewCovenant(view);
    expect(result.test?.label).toBe("RCF Springing Maintenance Covenant");
    expect(result.test?.threshold.text).toBe("5.50");
  });
});
