// G-28: a grid whose row is not as wide as its columns stays unreadable after the restriction.
import { expect, it } from "vitest";
import { gridOf } from "../visuals/LegacyForecast";
import { modelOfKind } from "./forecastData";

const cell = (exact: string) => ({ exact, display: exact, status: "value" });

const malformed = {
  cashflow: {
    units: "USD millions",
    columns: [
      { label: "FY2026E", group: "Base case", start: "2026-01-01", end: "2026-12-31" },
      { label: "Q1 2026E", group: "Base case", start: "2026-01-01", end: "2026-03-31" },
    ],
    rows: [
      {
        id: "revenue",
        label: "Revenue",
        band: "P&L",
        kind: "money",
        cells: ["1", "2", "3"].map(cell),
      },
    ],
  },
};

const read = (model: unknown) => gridOf((model as { cashflow: unknown }).cashflow);

it("a row with more cells than columns is unreadable before and after the restriction", () => {
  expect(read(malformed)).toBeNull();
  expect(read(modelOfKind(malformed, "FY"))).toBeNull();
  expect(read(modelOfKind(malformed, "Quarter"))).toBeNull();
});
