import { expect, it } from "vitest";
import { forecastTraceContext, type ForecastModel } from "./ForecastRecord";

const CASH_PROXY = "Cash proxy (not issuer free cash flow)";

it("keeps a written period with neither a value nor a reason as an explicit missing detail", () => {
  const columns = [
    {
      label: "FY2027E",
      group: "Base case",
      case: "REFERENCE",
      start: "2027-04-01",
      end: "2028-03-31",
    },
  ];
  const model = {
    cashflow: {
      units: "USD millions",
      columns,
      rows: [],
      written: {
        units: "USD millions",
        columns,
        rows: [
          {
            id: "dividends",
            label: "Dividends",
            band: "Cash",
            cells: [{ status: "na", exact: null, display: "n.a." }],
          },
        ],
      },
    },
  } as unknown as ForecastModel;
  const trace = forecastTraceContext(model, { years: [] }, "Dividends", {
    writtenRowId: "dividends",
  });
  expect(trace.details).toEqual([
    { label: "Base case · FY2027E (2027-04-01 to 2028-03-31)", value: null },
  ]);
});

it("gives a calculated row with no reasons no notes, so its control keeps its plain name", () => {
  const model = {
    cashflow: {
      units: "USD millions",
      columns: [{ label: "FY2027E", group: "Base case" }],
      rows: [
        {
          label: CASH_PROXY,
          band: "Cash",
          total: true,
          cells: [{ status: "value", exact: "10", display: "10" }],
        },
      ],
    },
  } as unknown as ForecastModel;
  const trace = forecastTraceContext(model, { years: [] }, "Cash proxy", {
    row: CASH_PROXY,
    case: "",
  });
  expect(trace.notes).toBeUndefined();
});
