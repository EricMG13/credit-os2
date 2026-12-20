import { expect, it } from "vitest";
import type { OutputEntry } from "../publishedReport";
import { writtenLiquidityFromForward } from "./forecastData";
import { entry, section, table } from "./overview/rows.fixture";

const HEADERS = ["Period", "Case", "Accessible liquidity (USD millions)"];
const cp2gSection = (heading: string, line: number, rows: string[][]) =>
  section(heading, line, table(line + 2, HEADERS, rows));
const cp2gEntry = (sections: OutputEntry["sections"]) => entry("CP-2G", [], sections);
const cp2g = (rows: string[][]) =>
  cp2gEntry([cp2gSection("T2H.5 Liquidity roll-forward", 70, rows)]);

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
  const conflicted = cp2gEntry([
    cp2gSection("T2H.5 Liquidity roll-forward", 70, [
      ["FY2026E", "Base case", "100"],
      ["FY2026E", "Base case", "200"],
    ]),
    cp2gSection("Secondary liquidity summary", 90, [["FY2026E", "Base case", "350"]]),
  ]);
  expect(writtenLiquidityFromForward([conflicted], "USD millions").size).toBe(0);
});
