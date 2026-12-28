// E-RP-08 (redo D-1): the Forecast header span draws compactly ("FY25 → FY28E"); the written
// periods stay the axis keys. S8.1 round 3: each end of the span compacts on its own, so an end
// with no parsable date ("LTM", "Thereafter") keeps its label.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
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

describe("each end of the span compacts on its own", () => {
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
});
