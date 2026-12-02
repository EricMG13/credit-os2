import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { PublishedRun } from "../publishedReport";
import type { buildReportView } from "../reportView";
import { FORECAST_INPUTS, type OutputEntry } from "../publishedReport";
import { Forecast, ForwardForecast } from "./Forecast";

type View = ReturnType<typeof buildReportView>;
const NET = "Net leverage (net debt / Adj EBITDA)";
const NOTE = "Before the forecast, FY2022: EBITDA is not positive.";
const value = (exact: string) => ({ status: "value", exact, display: `${exact}x` });

function page(withInput = false) {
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
    sources: withInput ? [{ output: "forward", sha256: "a".repeat(64), role: "forecast" }] : [],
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
  const entry: OutputEntry = {
    output: {
      id: "forward",
      sha256: "a".repeat(64),
      module: "CP-2G",
      label: "Forward model",
      href: "",
    },
    selected: true,
    sections: [
      {
        heading: FORECAST_INPUTS,
        level: 2,
        line: 10,
        blocks: [{ type: "text", line: 12, end: 12, text: "```json\n{}\n```" }],
      },
    ],
  };
  const view = {
    catalogue: undefined,
    lead: undefined,
    entries: withInput ? [entry] : [],
    modules: [],
    models: [model],
  } as unknown as View;
  return {
    view,
    entry,
    ...render(<Forecast view={view} run={{ folder: "current" } as PublishedRun} />),
  };
}

// G-8: the chart's caveat and gap sentences are not page text; its trace control reaches them.
it("draws the net leverage notes in the chart's trace pane, not on the page", () => {
  page();
  expect(screen.queryByText(NOTE)).toBeNull();
  // G-8: the missing-value sentence is a gap, not a limitation
  fireEvent.click(screen.getByRole("button", { name: /^Sources · 1 gap/ }));
  expect(screen.getByRole("dialog")).toHaveTextContent(NOTE);
});

// C-S2-21: one case control on the page, the one in the control bar.
it("draws one case control", () => {
  page();
  expect(screen.getAllByRole("radiogroup", { name: "Case" })).toHaveLength(1);
  expect(screen.queryByRole("group", { name: "Assumption cases" })).toBeNull();
});

// G-8: with a forecast input the pane already lists the recorded gap; the page's sentence for the
// same fact is not added a second time.
it("lists each missing-value fact once in the pane when a forecast input exists", () => {
  page(true);
  expect(screen.queryByText(NOTE)).toBeNull();
  const region = screen.getByRole("region", { name: "Net leverage path" });
  fireEvent.click(within(region).getByRole("button", { name: /^Sources/ }));
  const pane = screen.getByRole("dialog").textContent;
  expect(pane.split("EBITDA is not positive")).toHaveLength(2);
});

// C-S2-21: the Forward model page keeps one case control too.
it("draws one case control on the Forward model page", () => {
  const { view, entry } = page(true);
  cleanup();
  render(<ForwardForecast entry={entry} view={view} run={{ folder: "current" } as PublishedRun} />);
  expect(screen.getAllByRole("radiogroup", { name: "Case" })).toHaveLength(1);
  expect(screen.queryByRole("group", { name: "Assumption cases" })).toBeNull();
});
