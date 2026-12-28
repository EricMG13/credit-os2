import type { OutputEntry } from "../../publishedReport";

/** A module output with one chart, its figures table and a recorded chart gap. */
export function entry(
  module: string,
  title: string,
  options: { selected?: boolean; established?: boolean; value?: string } = {},
): OutputEntry {
  const { selected = true, established = true, value = "0.00" } = options;
  return {
    selected,
    output: {
      id: title,
      sha256: "d".repeat(64),
      module,
      label: "",
      href: "",
      state: { established, declared: null },
      charts: [{ title, table: 21, columns: [1], unit: "US$m" }],
      chartGaps: [{ title: "Recorded gap", table: 30, gap: "No dated proposal was evaluated" }],
      events: [{ lane: "Issuer dates", table: 21 }],
      maps: [{ name: "Operating model", table: 21 }],
    },
    sections: [
      {
        heading: "Chart data: figures",
        level: 3,
        line: 20,
        blocks: [
          {
            type: "table",
            line: 21,
            headers: ["Period", "Debt", "Reporting unit", "Basis and limitation"],
            rows: [
              { line: 23, cells: ["FY2026", value, "US$m", "Fiscal year end."] },
              { line: 24, cells: ["FY2027", "Not supplied: schedule ends", "US$m", "Filed."] },
            ],
          },
          { type: "text", line: 30, end: 30, text: "No dated proposal was evaluated" },
        ],
      },
    ],
  };
}
