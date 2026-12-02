import type { OutputEntry, Section } from "../../publishedReport";

/** A section holding one table block, its rows three lines below the heading. */
export function table(heading: string, headers: string[], rows: string[][], line: number): Section {
  return {
    heading,
    level: 3,
    line,
    blocks: [
      {
        type: "table",
        line: line + 1,
        headers,
        rows: rows.map((cells, i) => ({ line: line + 3 + i, cells })),
      },
    ],
  };
}

export const RATE_HEADS = [
  "Shock",
  "Rate shock",
  "Added annual interest before hedges",
  "Added annual interest after hedges",
  "Cash interest after the shock",
  "Interest coverage after the shock",
  "Change in interest coverage",
  "Free cash flow after the shock",
  "Added interest as share of EBITDA",
];

/** A CP-2E handoff with the sourced operands and an interest rate shock ladder. */
export function rateLadderEntry(currency: string, rows: string[][]): OutputEntry {
  return {
    output: { module: "CP-2E", id: "test", label: "Rates", sha256: "hash", href: "rates.md" },
    selected: true,
    sections: [
      table(
        "Sourced operands",
        ["Operand", "Value", "Basis"],
        [["Reporting currency", currency, "Filing p.1"]],
        1,
      ),
      table(
        "Interest rate shock",
        RATE_HEADS,
        rows.map((cells) => [...cells, "", "", "", "", ""]),
        10,
      ),
    ],
  };
}
