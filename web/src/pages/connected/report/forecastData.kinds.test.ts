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

it("a grid with an empty cell is unreadable before and after the restriction", () => {
  const columns = [
    { label: "FY2026E", group: "Base case", start: "2026-01-01", end: "2026-12-31" },
    { label: "Q1 2026E", group: "Base case", start: "2026-01-01", end: "2026-03-31" },
  ];
  const row = (id: string, cells: unknown[]) => ({
    id,
    label: id,
    band: "P&L",
    kind: "money",
    cells,
  });
  const model = {
    cashflow: {
      units: "USD millions",
      columns,
      rows: [row("revenue", [cell("1"), cell("2")])],
      other: {
        units: "USD millions",
        columns,
        rows: [row("capex", [cell("3"), { status: "na", display: "" }])],
      },
    },
  };
  const other = (m: unknown) => gridOf((m as typeof model).cashflow.other);
  expect(other(model)).toBeNull();
  expect(other(modelOfKind(model, "FY"))).toBeNull();
  expect(other(modelOfKind(model, "Quarter"))).toBeNull();
});
