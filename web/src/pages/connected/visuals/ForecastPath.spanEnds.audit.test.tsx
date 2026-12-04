// E-RP-08 (S8.1 round 3): each end of the Forecast span compacts on its own, so an end with no
// parsable date ("LTM", "Thereafter") keeps its label and the span still reads "<first> → <last>".
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { forecastMeasure } from "../report/forecastData";
import { LeveragePath } from "./ForecastPath";

afterEach(cleanup);

const value = (exact: string) => ({ status: "value", exact, display: `${exact}x` });
const measure = (columns: { label: string; group: string }[]) =>
  forecastMeasure(
    {
      cashflow: {
        columns,
        rows: [
          {
            label: "Net leverage (net debt / Adj EBITDA)",
            band: "Leverage",
            kind: "multiple",
            total: false,
            cells: columns.map(() => value("2")),
          },
        ],
      },
    },
    /^Net leverage\b/,
    /net debt \/ Adj EBITDA/,
  );

const forecastColumns = ["FY2026E", "FY2027E", "FY2028E"].map((label) => ({
  label,
  group: "Base case",
}));

const draw = (m: ReturnType<typeof measure>) => {
  render(
    <LeveragePath
      measure={m}
      group="Base case"
      caseName="Base case"
      schedule={{ years: [], offAxis: [] }}
    />,
  );
  return within(screen.getByRole("region", { name: "Net leverage path" }));
};

it("draws an LTM first slot as LTM → FY28E", () => {
  const tile = draw(measure([{ label: "LTM", group: "LTM" }, ...forecastColumns]));
  expect(tile.getByText("LTM → FY28E")).toBeVisible();
});

it("draws a dated LTM first slot as LTM Sep-25 → FY28E", () => {
  const tile = draw(measure([{ label: "LTM Sep-2025", group: "LTM" }, ...forecastColumns]));
  expect(tile.getByText("LTM Sep-25 → FY28E")).toBeVisible();
});

it("draws a Thereafter first slot as Thereafter → FY28E", () => {
  const m = measure([{ label: "LTM", group: "LTM" }, ...forecastColumns]);
  if (!m) throw new Error("the measure was not built");
  const tile = draw({ ...m, history: m.history.map((e) => ({ ...e, period: "Thereafter" })) });
  expect(tile.getByText("Thereafter → FY28E")).toBeVisible();
});
