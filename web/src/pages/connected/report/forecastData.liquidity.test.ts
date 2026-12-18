import { expect, it } from "vitest";
import type { OutputEntry } from "../publishedReport";
import { writtenLiquidityFromForward } from "./forecastData";

function cp2g(rows: string[][]): OutputEntry {
  return {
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
        blocks: [
          {
            type: "table",
            line: 72,
            headers: ["Period", "Case", "Accessible liquidity (USD millions)"],
            rows: rows.map((cells, at) => ({ line: 74 + at, cells })),
          },
        ],
      },
    ],
  } as unknown as OutputEntry;
}

it("reads no figure from a comma decimal or a mis-grouped number (REPORTS-Q-001)", () => {
  const out = writtenLiquidityFromForward(
    [
      cp2g([
        ["FY2026E", "Base case", "1,5"],
        ["FY2027E", "Base case", "12,34"],
        ["FY2028E", "Base case", "1,2,3"],
        ["FY2029E", "Base case", "1,250"],
        ["FY2030E", "Base case", "1,234.50"],
      ]),
    ],
    "USD millions",
  );
  const got: Record<string, string | undefined> = Object.fromEntries(
    [...out.entries()].map(([k, v]): [string, string | undefined] => [
      String(k.split("\0")[0]),
      v.exact,
    ]),
  );
  expect(got.FY2026E).toBeUndefined();
  expect(got.FY2027E).toBeUndefined();
  expect(got.FY2028E).toBeUndefined();
  expect(got.FY2029E).toBe("1250");
  expect(got.FY2030E).toBe("1234.50");
});
