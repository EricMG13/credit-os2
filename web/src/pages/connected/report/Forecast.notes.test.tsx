import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { PublishedRun } from "../publishedReport";
import type { buildReportView } from "../reportView";
import { Forecast } from "./Forecast";

type View = ReturnType<typeof buildReportView>;
const NET = "Net leverage (net debt / Adj EBITDA)";
const NOTE = "Before the forecast, FY2022: EBITDA is not positive.";
const value = (exact: string) => ({ status: "value", exact, display: `${exact}x` });

function page() {
  const columns = [
    { label: "FY2022", group: "Fiscal year" },
    { label: "FY2023", group: "Fiscal year" },
    ...["Base case", "Downside case"].flatMap((group) =>
      ["FY2025E", "FY2026E"].map((label) => ({ label, group })),
    ),
  ];
  const model = {
    id: "model",
    issuerKey: "issuer",
    runId: "current",
    runFolder: "current",
    href: "",
    download: "",
    sources: [],
    cashflow: {
      units: "USD millions",
      limits: [],
      columns,
      rows: [
        {
          label: NET,
          band: "Leverage",
          kind: "multiple",
          total: false,
          cells: [
            { status: "unavailable", display: "n.a.", reason: "EBITDA is not positive" },
            ...["6.10", "4.60", "4.10", "5.00", "5.30"].map(value),
          ],
        },
      ],
    },
  };
  const view = {
    catalogue: undefined,
    lead: undefined,
    entries: [],
    modules: [],
    models: [model],
  } as unknown as View;
  return render(<Forecast view={view} run={{ folder: "current" } as PublishedRun} />);
}

// G-8: the chart's caveat and gap sentences are not page text; its trace control reaches them.
it("draws the net leverage notes in the chart's trace pane, not on the page", () => {
  page();
  expect(screen.queryByText(NOTE)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^Sources · 1 limitation/ }));
  expect(screen.getByRole("dialog")).toHaveTextContent(NOTE);
});

// C-S2-21: one case control on the page, the one in the control bar.
it("draws one case control", () => {
  page();
  expect(screen.getAllByRole("radiogroup", { name: "Case" })).toHaveLength(1);
  expect(screen.queryByRole("group", { name: "Assumption cases" })).toBeNull();
});
