import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { forecastMeasure } from "../report/forecastData";
import { LeveragePath, type PathNote, type PathSchedule } from "./ForecastPath";

const NET = "Net leverage (net debt / Adj EBITDA)";
const value = (exact: string) => ({ status: "value", exact, display: `${exact}x` });
const notCalculated = (reason: string) => ({ status: "unavailable", display: "n.a.", reason });
const NOTE = "Before the forecast, FY2022: EBITDA is not positive.";
const LEGEND = /^Bars under the axis: debt maturing in the year/;

const measure = forecastMeasure(
  {
    cashflow: {
      columns: [
        { label: "FY2022", group: "Fiscal year" },
        { label: "FY2023", group: "Fiscal year" },
        { label: "FY2025E", group: "Base case" },
        { label: "FY2026E", group: "Base case" },
      ],
      rows: [
        {
          label: NET,
          band: "Leverage",
          kind: "multiple",
          total: false,
          cells: [
            notCalculated("EBITDA is not positive"),
            value("6.10"),
            value("4.60"),
            value("4.10"),
          ],
        },
      ],
    },
  },
  /^Net leverage\b/,
  /net debt \/ Adj EBITDA/,
);
const schedule: PathSchedule = { years: [], offAxis: [] };

// G-8: caveat and gap sentences come off the page and are carried by the figure's trace control.
it("hands the chart's notes to its trace control and does not draw them", () => {
  const seen: PathNote[][] = [];
  render(
    <LeveragePath
      measure={measure}
      group="Base case"
      caseName="Base case"
      schedule={schedule}
      noteTrace={(notes) => {
        seen.push(notes);
        return <button type="button">Show sources for Net leverage path</button>;
      }}
    />,
  );
  expect(screen.queryByText(NOTE)).toBeNull();
  // G-8: a missing value is a gap, carrying the recorded fact it describes (raw reason, row, period)
  expect(seen.at(-1)).toContainEqual({
    text: NOTE,
    gap: true,
    fact: { row: NET, period: "FY2022", reason: "EBITDA is not positive" },
  });
  expect(screen.getByRole("button", { name: "Show sources for Net leverage path" })).toBeVisible();
});

it("keeps the notes drawn where no trace control is supplied, so none is hidden", () => {
  render(
    <LeveragePath measure={measure} group="Base case" caseName="Base case" schedule={schedule} />,
  );
  expect(screen.getByText(NOTE)).toBeVisible();
});

// The sentence under the axis explains what the bars are: a legend, so it stays on the page.
it("keeps the debt-maturity bar legend on the page", () => {
  render(
    <LeveragePath
      measure={measure}
      group="Base case"
      caseName="Base case"
      schedule={{
        years: [
          {
            year: 2025,
            label: "FY2025",
            key: "FY2025",
            cell: { text: "100", value: 100, reason: null },
          },
        ],
        offAxis: [],
        unit: "US$m",
      }}
      noteTrace={() => <button type="button">trace</button>}
    />,
  );
  expect(screen.getByText(LEGEND)).toBeVisible();
});
