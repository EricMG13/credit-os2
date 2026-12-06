/**
 * A basis-point change the module wrote with no sign and a direction in words, or with several
 * figures, stays as written with no sign. Scope: synthetic cells; expected values typed here.
 */
import { expect, it } from "vitest";
import { entry, table } from "../overview/rows.fixture";
import { earningsDelta } from "./earningsDeltaData";

function change(cell: string) {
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
            [["Gross margin", "58.8%", "58.3%", cell]],
          ),
        ],
      },
    ],
  );
  const { kpis } = earningsDelta(output);
  if (kpis.kind !== "ready") throw new Error(`not ready: ${kpis.kind}`);
  const row = kpis.groups[0]?.rows[0] as { change: { text: string; sign: number | null } };
  return row.change;
}

it.each([
  "50 bps (decline)",
  "50 bps contraction vs. 2023",
  "50 bps; margin fell",
  "50 bps to 58.3%",
  "50 bps lower",
  "50 basis points of compression",
  "+50 bps / -20 bps",
  "50bps",
])("keeps %s as written with no sign", (cell) => {
  expect(change(cell)).toMatchObject({ text: cell, sign: null });
});

it("still signs a written sign and a bare figure with a unit", () => {
  expect(change("+50 bps YoY")).toMatchObject({ text: "+50 bps YoY", sign: 1 });
  expect(change("-50 bps")).toMatchObject({ text: "\u221250 bps", sign: -1 });
});
