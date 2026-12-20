import { expect, it } from "vitest";
import type { OutputEntry } from "../publishedReport";
import { writtenLiquidityFromForward } from "./forecastData";
import { table } from "./overview/rows.fixture";

const cp2g = (rows: string[][]): OutputEntry => ({
  selected: true,
  output: {
    id: "cp2g",
    sha256: "e".repeat(64),
    module: "CP-2G",
    label: "",
    href: "",
    state: { established: true, declared: null },
  },
  sections: [
    {
      heading: "T2H.5 Liquidity roll-forward",
      level: 3,
      line: 70,
      blocks: [table(72, ["Period", "Case", "Accessible liquidity (USD millions)"], rows)],
    },
  ],
});

// REPORTS-Q-006: a period published more than once with different figures is not guessed.
it("leaves out a period and case the table publishes twice with different figures", () => {
  const written = writtenLiquidityFromForward(
    [
      cp2g([
        ["FY2026E", "Base case", "100"],
        ["FY2026E", "Base", "999"],
        ["FY2026E", "Base case", "555"],
        ["FY2027E", "Base case", "300"],
      ]),
    ],
    "USD millions",
  );
  expect([...written.values()].map((cell) => `${cell.period} ${cell.exact}`)).toEqual([
    "FY2027E 300",
  ]);
});

it("keeps a period published twice with the same figure", () => {
  const written = writtenLiquidityFromForward(
    [
      cp2g([
        ["FY2026E", "Base case", "100"],
        ["FY2026E", "Base case", "100"],
      ]),
    ],
    "USD millions",
  );
  expect([...written.values()].map((cell) => cell.exact)).toEqual(["100"]);
});

it("keeps a period published twice with numerically equivalent figures (100 vs 100.00)", () => {
  const written = writtenLiquidityFromForward(
    [
      cp2g([
        ["FY2026E", "Base case", "100"],
        ["FY2026E", "Base case", "100.00"],
      ]),
    ],
    "USD millions",
  );
  expect([...written.values()].map((cell) => `${cell.period} ${cell.exact}`)).toEqual([
    "FY2026E 100",
  ]);
});

it("does not fall through past an all-conflicted T2H.5 table to a secondary table", () => {
  const entry: OutputEntry = {
    selected: true,
    output: {
      id: "cp2g-conflict",
      sha256: "e".repeat(64),
      module: "CP-2G",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      {
        heading: "T2H.5 Liquidity roll-forward",
        level: 3,
        line: 70,
        blocks: [
          table(
            72,
            ["Period", "Case", "Accessible liquidity (USD millions)"],
            [
              ["FY2026E", "Base case", "100"],
              ["FY2026E", "Base case", "200"],
            ],
          ),
        ],
      },
      {
        heading: "Secondary liquidity summary",
        level: 3,
        line: 90,
        blocks: [
          table(
            92,
            ["Period", "Case", "Accessible liquidity (USD millions)"],
            [["FY2026E", "Base case", "350"]],
          ),
        ],
      },
    ],
  };
  expect(writtenLiquidityFromForward([entry], "USD millions").size).toBe(0);
});
