// Synthetic CP-1B chart-table handoffs. All cells and expected values are written independently.
import { describe, expect, it } from "vitest";
import { entry, section, table } from "../overview/rows.fixture";
import { earningsDelta } from "./earningsDeltaData";

function revenue(priorPeriod: string, currentPeriod: string, unit: string) {
  const title = "Chart data: prior and current results";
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
        title,
        1,
        table(3, headers, [["Revenue", priorPeriod, "100", currentPeriod, "150", unit]]),
      ),
    ],
  );
  const { movers } = earningsDelta(output);
  if (movers.kind !== "ready") throw new Error("expected prior and current figures");
  return movers.groups[0]?.rows[0];
}

describe("earnings chart pair fidelity", () => {
  it("keeps bare annual labels where the header names the cells as periods", () => {
    expect(revenue("2023", "2024", "US$m")).toMatchObject({
      priorPeriod: "2023",
      currentPeriod: "2024",
      change: { text: "+50", basis: "computed" },
    });
  });

  it.each([
    "",
    "Not supplied: the table omits the unit",
    "—",
    "N/A",
    "Not stated",
    "n.a.",
    "0",
    "issuer.pdf page 9",
  ])(
    "keeps both figures without calculating or judging a change with an unknown reporting unit %s",
    (unit) => {
      expect(revenue("2023", "2024", unit)).toMatchObject({
        prior: { text: "100", value: 100 },
        current: { text: "150", value: 150 },
        change: null,
        tone: "none",
      });
    },
  );
});

function marginChange(statedChange: string, label = "Gross margin") {
  const output = entry(
    "CP-1B",
    [],
    [
      {
        heading: "T4.4 Earnings",
        level: 3,
        line: 1,
        blocks: [
          { type: "text" as const, line: 2, end: 2, text: "All money amounts are USD millions." },
          table(
            4,
            ["Line Item", "FY2023", "FY2024", "YoY Change (Abs)"],
            [[label, "58.3%", "58.8%", statedChange]],
          ),
        ],
      },
    ],
  );
  const { kpis } = earningsDelta(output);
  if (kpis.kind !== "ready") throw new Error("expected margin row");
  return kpis.groups[0]?.rows[0]?.change;
}

describe("stated basis-point change fidelity", () => {
  it.each([
    ["+1 basis point", "+1 basis point", 1],
    ["+50 bps YoY", "+50 bps YoY", 1],
    ["+50 bps, reported", "+50 bps, reported", 1],
    ["+50 basis pts", "+50 basis pts", 1],
    ["+1 basis pt", "+1 basis pt", 1],
    ["-25 bp", "−25 bp", -1],
    ["−25 BP, YoY", "−25 BP, YoY", -1],
    ["100 Basis Points", "+100 Basis Points", 1],
    ["+1,250 bps", "+1,250 bps", 1],
    ["+12.5 bps (adjusted)", "+12.5 bps (adjusted)", 1],
    ["+50bps", "+50bps", 1],
    ["0 bps", "0 bps", 0],
  ] as const)(
    "preserves %s verbatim without scaling it as percentage points",
    (stated, expectedText, expectedSign) => {
      const change = marginChange(stated);
      expect(change).toMatchObject({
        text: expectedText,
        basis: "stated",
        sign: expectedSign,
      });
      expect(change?.text).not.toMatch(/percentage points/);
    },
  );

  it("strips a source-naming qualifier from a stated basis-point change while keeping the figure", () => {
    expect(marginChange("+50 bps, from issuer.pdf page 4")).toMatchObject({
      text: "+50 bps",
      basis: "stated",
      sign: 1,
    });
  });

  it.each([
    ["+50 pp", "+50 percentage points", 1],
    ["+0.5 percentage points", "+0.5 percentage points", 1],
    ["+0.5%", "+0.5%", null],
  ] as const)(
    "does not misclassify percentage-point or percent change %s as basis points",
    (stated, expectedText, expectedSign) => {
      expect(marginChange(stated)).toMatchObject({
        text: expectedText,
        basis: "stated",
        sign: expectedSign,
      });
    },
  );

  it("does not treat a non-bps word starting with bp or an oversized digit run as basis points", () => {
    expect(marginChange("+50 bpd")?.text).toBe("+50 percentage points bpd");
    const huge = `${"9".repeat(400)} bps`;
    expect(marginChange(huge)).toMatchObject({ text: huge, basis: "stated", sign: null });
  });

  it("preserves grouped numbers and qualifiers on stated money amounts", () => {
    const output = entry(
      "CP-1B",
      [],
      [
        {
          heading: "T4.4 Earnings",
          level: 3,
          line: 1,
          blocks: [
            { type: "text", line: 2, end: 2, text: "All money amounts are USD millions." },
            table(
              4,
              ["Line Item", "FY2023", "FY2024", "YoY Change (Abs)"],
              [
                ["Revenue", "6,585", "7,940", "+1,355 reported"],
                ["COGS", "3,000", "1,800", "-1,200"],
                ["EBIT", "1,000", "1,000", "0"],
              ],
            ),
          ],
        },
      ],
    );
    const { movers } = earningsDelta(output);
    if (movers.kind !== "ready") throw new Error("expected money rows");
    const rows = movers.groups.flatMap((group) => group.rows);
    expect(rows.map((row) => [row.label, row.change?.text, row.change?.sign])).toEqual([
      ["Revenue", "+1,355 reported", 1],
      ["COGS", "−1,200", -1],
      ["EBIT", "0", 0],
    ]);
  });
});
