// E-RP-08 (redo D-1): the Forecast header span draws compactly ("FY25 → FY28E"); the written
// periods stay the axis keys.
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

it("draws the header span as FY25 → FY28E, and FY25E–FY28E when both ends are forecast", () => {
  const { rerender } = render(
    <LeveragePath
      measure={measure([
        { label: "FY2025", group: "Fiscal year" },
        ...["FY2026E", "FY2027E", "FY2028E"].map((label) => ({ label, group: "Base case" })),
      ])}
      group="Base case"
      caseName="Base case"
      schedule={{ years: [], offAxis: [] }}
    />,
  );
  const tile = within(screen.getByRole("region", { name: "Net leverage path" }));
  expect(tile.getByText("FY25 → FY28E")).toBeVisible();
  rerender(
    <LeveragePath
      measure={measure(
        ["FY2026E", "FY2027E", "FY2028E"].map((label) => ({ label, group: "Base case" })),
      )}
      group="Base case"
      caseName="Base case"
      schedule={{ years: [], offAxis: [] }}
    />,
  );
  expect(tile.getByText("FY26E–FY28E")).toBeVisible();
});
