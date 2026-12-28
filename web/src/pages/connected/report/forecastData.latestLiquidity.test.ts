import { expect, it } from "vitest";
import type { OutputEntry } from "../publishedReport";
import { cp1LiquidityFallback } from "./forecastData";

function cp1(heading: string, headers: string[], rows: string[][]): OutputEntry {
  return {
    selected: true,
    output: {
      id: "cp1",
      sha256: "a".repeat(64),
      module: "CP-1",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      {
        heading,
        level: 3,
        line: 10,
        blocks: [
          {
            type: "table",
            line: 12,
            headers,
            rows: rows.map((cells, at) => ({ line: 14 + at, cells })),
          },
        ],
      },
    ],
  } as unknown as OutputEntry;
}

const chart = (rows: string[][]) =>
  cp1("Chart data: liquidity", ["Period", "Accessible liquidity (USD millions)"], rows);

it.each([
  [
    "blank latest period",
    [
      ["FY2023", "500"],
      ["FY2024", ""],
    ],
  ],
  [
    "forecast-only periods",
    [
      ["FY2026E", "100"],
      ["FY2027E", "200"],
    ],
  ],
  [
    "period written twice",
    [
      ["FY2025", "100"],
      ["FY2025", "300"],
    ],
  ],
  [
    "mixed period formats",
    [
      ["FY2025", "100"],
      ["2025-06-30", "300"],
    ],
  ],
  [
    "unreadable period label",
    [
      ["FY2025", "100"],
      ["Latest", "75"],
    ],
  ],
])("chart: no latest liquidity for %s (REPORTS-Q-002)", (_name, rows) => {
  expect(cp1LiquidityFallback([chart(rows)])).toBeNull();
});

it("coverage: forecast-only accessible liquidity rows draw nothing (REPORTS-Q-002)", () => {
  const entry = cp1(
    "Coverage data",
    ["Field", "Period", "Value", "Unit"],
    [
      ["Accessible liquidity", "FY2026E", "100", "USD millions"],
      ["Accessible liquidity", "FY2027E", "200", "USD millions"],
    ],
  );
  expect(cp1LiquidityFallback([entry])).toBeNull();
});

it("chart controls still return the latest reported value", () => {
  const a = cp1LiquidityFallback([
    chart([
      ["FY2024", "400"],
      ["FY2025", "500"],
      ["FY2026E", ""],
    ]),
  ]);
  expect([a?.period, a?.accessible]).toEqual(["FY2025", "500"]);
  const b = cp1LiquidityFallback([
    chart([
      ["FY2023", "500"],
      ["FY2024", "1,250"],
    ]),
  ]);
  expect([b?.period, b?.accessible]).toEqual(["FY2024", "1250"]);
});
