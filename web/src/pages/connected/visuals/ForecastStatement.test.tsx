import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { ForecastStatement } from "./ForecastStatement";
import {
  forecastTraceContext,
  type ForecastModel,
  type ForecastSelection,
} from "../report/ForecastRecord";

function model(columns: { label: string; group: string; start?: string; end?: string }[]) {
  return {
    cashflow: {
      units: "USD millions",
      columns,
      rows: [
        {
          label: "Revenue",
          band: "Operating",
          kind: "money",
          total: false,
          cells: columns.map(({ label, group }) =>
            group === "Downside case" && label === "Downside"
              ? {
                  status: "na",
                  exact: null,
                  display: "n.a.",
                  reason: "no downside case was computed in this run",
                }
              : { status: "value", exact: "10", display: "10" },
          ),
        },
      ],
    },
  };
}

const grid = () => within(screen.getByRole("table", { name: "Forecast grid" }));
const columnsSwitch = () => screen.queryByRole("group", { name: "Grid columns" });
const showColumns = (name: string) => {
  const group = columnsSwitch();
  if (!group) throw new Error("No Grid columns switch");
  fireEvent.click(within(group).getByRole("button", { name }));
};
const yearButtons = () =>
  within(screen.getByRole("group", { name: "Year" })).getAllByRole("button");

it("keeps an unavailable downside selectable without offering a false comparison", () => {
  render(
    <ForecastStatement
      model={model([
        { label: "FY2027E", group: "Base case" },
        { label: "Downside", group: "Downside case" },
      ])}
      selectedCase="Downside case"
    />,
  );

  expect(screen.queryByRole("button", { name: "Compare one year" })).toBeNull();
  expect(screen.queryByRole("group", { name: "Year" })).toBeNull();
  expect(grid().getByRole("cell", { name: /n\.a\./ })).toBeInTheDocument();
});

it("offers comparison only when scenarios share a dated period and compatible recorded spans", () => {
  const statement = render(
    <ForecastStatement
      model={model([
        { label: "FY2027E", group: "Base case", start: "2026-01-01", end: "2026-12-31" },
        { label: "FY2027E", group: "Downside case", start: "2026-01-01", end: "2026-12-31" },
      ])}
    />,
  );
  expect(screen.getByRole("button", { name: "Compare one year" })).toBeInTheDocument();

  statement.rerender(
    <ForecastStatement
      model={model([
        { label: "FY2027E", group: "Base case", start: "2026-01-01", end: "2026-12-31" },
        { label: "FY2027E", group: "Downside case", start: "2026-01-01", end: "2026-06-30" },
      ])}
    />,
  );
  expect(screen.queryByRole("button", { name: "Compare one year" })).toBeNull();
  expect(screen.getByRole("status")).toHaveTextContent(/start and end dates do not match/i);
});

it("retains label-based comparison for older grids where all candidate endpoints are absent", () => {
  render(
    <ForecastStatement
      model={model([
        { label: "FY2027E", group: "Base case" },
        { label: "FY2027E", group: "Downside case" },
      ])}
    />,
  );
  showColumns("Compare one year");
  const pressed = yearButtons().filter((button) => button.getAttribute("aria-pressed") === "true");
  expect(pressed.map((button) => button.textContent)).toEqual(["FY2027E"]);
});

function tracedStatement(
  columns: Parameters<typeof model>[0],
  props: { selectedCase?: string; selectedRawGroup?: string } = {},
) {
  const published = model(columns);
  const calls: { name: string; selection?: ForecastSelection }[] = [];
  render(
    <ForecastStatement
      model={published}
      {...props}
      source={(name, selection) => {
        calls.push({ name, selection });
        return null;
      }}
    />,
  );
  return () => {
    const selection = calls.filter(({ name }) => name === "Revenue").at(-1)?.selection;
    if (!selection) throw new Error("The Revenue row asked for no source");
    return forecastTraceContext(published, {}, "Revenue", selection);
  };
}

it("traces every displayed column, with a date span in the heading only when comparing", () => {
  const revenueTrace = tracedStatement(
    [
      { label: "FY2025A", group: "Reported", start: "2025-01-01", end: "2025-12-31" },
      { label: "FY2026E", group: "Base case", start: "2026-01-01", end: "2026-12-31" },
      { label: "FY2027E", group: "Base case", start: "2027-01-01", end: "2027-12-31" },
      { label: "FY2026E", group: "Downside case", start: "2026-01-01", end: "2026-12-31" },
      { label: "FY2027E", group: "Downside case", start: "2027-01-01", end: "2027-12-31" },
    ],
    { selectedCase: "Base case" },
  );

  const selected = revenueTrace();
  expect(selected.statement).toContain("Base case · FY2026E (2026-01-01 to 2026-12-31): 10");
  expect(selected.statement).toContain("Base case · FY2027E (2027-01-01 to 2027-12-31): 10");
  // The latest actual year leads the selected case's columns, so its trace covers it too.
  expect(selected.statement).toContain("Reported · FY2025A (2025-01-01 to 2025-12-31): 10");
  expect(selected.statement).not.toContain("Downside case");
  expect(selected.heading).toBe("Revenue · Base case");

  showColumns("History");
  const history = revenueTrace();
  expect(history.statement).toContain("Reported · FY2025A (2025-01-01 to 2025-12-31): 10");
  expect(history.statement).not.toContain("FY2027E");
  expect(history.heading).not.toContain(" to ");

  showColumns("Compare one year");
  const compared = revenueTrace();
  expect(compared.heading).toContain("(2027-01-01 to 2027-12-31)");
  expect(compared.statement).toContain("Base case · FY2027E");
  expect(compared.statement).toContain("Downside case · FY2027E");
  expect(compared.statement).not.toContain("FY2026E");
});

it("offers for comparison only the periods at least two cases publish", () => {
  render(
    <ForecastStatement
      model={model([
        { label: "FY2026E", group: "Base case" },
        { label: "FY2027E", group: "Base case" },
        { label: "FY2026E", group: "Downside case" },
      ])}
    />,
  );
  showColumns("Compare one year");
  expect(yearButtons()).toHaveLength(1);
  expect(yearButtons()[0]).toHaveTextContent("FY2026E");
  expect(yearButtons()[0]).toHaveAttribute("aria-pressed", "true");
});

it("shows the selected raw group's own columns when two groups share one label", () => {
  const columns = [
    { label: "FY2027E", group: "Base case" },
    { label: "FY2027E", group: "Upside" },
    { label: "FY2028E", group: "Upside" },
    { label: "FY2029E", group: "Upside case" },
  ];
  const first = tracedStatement(columns, {
    selectedCase: "Upside case",
    selectedRawGroup: "Upside case",
  });
  expect(grid().getByRole("columnheader", { name: /FY2029E/ })).toBeInTheDocument();
  expect(grid().queryByRole("columnheader", { name: /FY2027E/ })).toBeNull();
  expect(grid().queryByRole("columnheader", { name: /FY2028E/ })).toBeNull();
  expect(first().statement).toContain("FY2029E");
  expect(first().statement).not.toContain("FY2028E");
});

it("shows the other same-label raw group's columns when that one is selected", () => {
  render(
    <ForecastStatement
      model={model([
        { label: "FY2027E", group: "Base case" },
        { label: "FY2027E", group: "Upside" },
        { label: "FY2028E", group: "Upside" },
        { label: "FY2029E", group: "Upside case" },
      ])}
      selectedCase="Upside case"
      selectedRawGroup="Upside"
    />,
  );
  expect(grid().getByRole("columnheader", { name: /FY2027E/ })).toBeInTheDocument();
  expect(grid().getByRole("columnheader", { name: /FY2028E/ })).toBeInTheDocument();
  expect(grid().queryByRole("columnheader", { name: /FY2029E/ })).toBeNull();
});

// The redesigned grid: one flat measure × year table for the selected case.

const value = (display: string) => ({ status: "value", exact: display, display });

it("leaves LTM A blank in both forecast bases when only Prior LTM is recorded", () => {
  const forecast = { label: "FY2026E", group: "Base case" };
  const columns = [{ label: "Prior LTM", group: "Last twelve months" }, forecast];
  const revenue = { id: "revenue", label: "Revenue", band: "Operating", kind: "money" };
  const writtenRows = [{ ...revenue, cells: [value("900")] }];
  const units = "USD millions";
  const cashflow = {
    units,
    columns,
    rows: [{ ...revenue, cells: ["800", "900"].map(value) }],
    written: { units, columns: [forecast], rows: writtenRows },
  };
  render(<ForecastStatement model={{ cashflow }} caseMode="one" selectedRawGroup="Base case" />);
  for (const basis of ["Written forecast", "Calculated model"]) {
    fireEvent.click(screen.getByRole("button", { name: basis }));
    expect(grid().getByRole("columnheader", { name: "LTM A" })).toBeVisible();
    expect(grid().getAllByRole("cell")[0]).toHaveTextContent("–");
  }
  showColumns("History");
  expect(grid().getByRole("columnheader", { name: "Prior LTM" })).toBeVisible();
  expect(grid().getByText("$800m")).toBeVisible();
});
const gap = (reason?: string) => ({
  status: "na",
  exact: null,
  display: "n.a.",
  ...(reason ? { reason } : {}),
});

function gridModel(
  rows: { label: string; band: string; kind: string; cells: Record<string, unknown>[] }[],
  columns: { label: string; group: string; start?: string; end?: string }[] = [
    "FY2026E",
    "FY2027E",
    "FY2028E",
  ].map((label) => ({ label, group: "Base case" })),
  limits: string[] = [],
) {
  return {
    cashflow: {
      units: "USD millions",
      limits,
      columns,
      rows: rows.map((row) => ({ total: false, ...row })),
    },
  };
}

const NOT_WRITTEN = "the forward model did not write this year";

function renderGrid(...args: Parameters<typeof gridModel>) {
  const calls: { name: string; selection?: ForecastSelection }[] = [];
  render(
    <ForecastStatement
      model={gridModel(...args)}
      selectedCase="Base case"
      source={(name, selection) => {
        calls.push({ name, selection });
        return <button type="button">{`Show sources for ${name}`}</button>;
      }}
    />,
  );
  return calls;
}

const rowOf = (label: string) => {
  const row = grid().getByRole("rowheader", { name: label }).closest("tr");
  if (!row) throw new Error(`No row for ${label}`);
  return row;
};

it("draws a missing cell in place as the gap cell, with its reason reachable", () => {
  renderGrid([
    {
      label: "Revenue",
      band: "Operating",
      kind: "money",
      cells: [value("100"), gap(NOT_WRITTEN), value("120")],
    },
  ]);
  const cells = within(rowOf("Revenue")).getAllByRole("cell");
  expect(cells.map((cell) => cell.textContent)).toEqual([
    "$100m",
    "n.a.",
    "$120m",
    "Show sources for Revenue",
  ]);
  expect(cells[0]?.className).toContain("font-mono");
  expect(cells[0]?.className).toContain("tabular-nums");
  const missing = cells[1];
  if (!missing) throw new Error("No gap cell");
  expect(missing.querySelector(".gap-hatch")).not.toBeNull();
  expect(missing.querySelector(".border-dashed")).not.toBeNull();
  // The reason is the cell's title and accessible name, and the row's trace carries it; it is
  // never page text, since a cell reason can be the model's ledger, drawn only on Evidence.
  expect(missing).toHaveAttribute("title", NOT_WRITTEN);
  expect(grid().getByRole("cell", { name: `n.a. ${NOT_WRITTEN}` })).toBe(missing);
  expect(document.body.textContent).not.toContain(NOT_WRITTEN);
  const key = screen.getByRole("list", { name: "Gap key" });
  expect(key).toHaveTextContent(/^n\.a\.: the model wrote no figure here; none is interpolated/);
  expect(key).toHaveTextContent("open the row's trace for the recorded reason");
  expect(
    screen.getByRole("table").compareDocumentPosition(key) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});

it("merges consecutive gap cells with one display and reason into one spanning cell", () => {
  renderGrid(
    [
      {
        label: "Revenue",
        band: "Operating",
        kind: "money",
        cells: [value("100"), gap(NOT_WRITTEN), gap(NOT_WRITTEN), value("130"), gap()],
      },
    ],
    ["FY2026E", "FY2027E", "FY2028E", "FY2029E", "FY2030E"].map((label) => ({
      label,
      group: "Base case",
    })),
  );
  const cells = within(rowOf("Revenue")).getAllByRole("cell");
  expect(cells.map((cell) => cell.getAttribute("colspan"))).toEqual([null, "2", null, null, null]);
  expect(cells[3]).toHaveTextContent("n.a.");
  expect(cells[1]).toHaveAccessibleName(`n.a. ${NOT_WRITTEN}`);
  expect(cells[3]).toHaveAccessibleName("n.a.");
  // One gap word, listed once.
  const key = within(screen.getByRole("list", { name: "Gap key" })).getAllByRole("listitem");
  expect(key).toHaveLength(1);
});

it("shows a row whose every cell is a gap as one merged gap cell, with no row disclosure", () => {
  renderGrid([
    { label: "Revenue", band: "Operating", kind: "money", cells: ["1", "2", "3"].map(value) },
    {
      label: "Capex",
      band: "Operating",
      kind: "money",
      cells: [gap(NOT_WRITTEN), gap(NOT_WRITTEN), gap(NOT_WRITTEN)],
    },
  ]);
  const cells = within(rowOf("Capex")).getAllByRole("cell");
  expect(cells).toHaveLength(2);
  expect(cells[0]).toHaveAttribute("colspan", "3");
  expect(cells[0]).toHaveAccessibleName(`n.a. ${NOT_WRITTEN}`);
  expect(screen.queryByRole("button", { name: /unavailable rows/ })).toBeNull();
  expect(screen.queryByRole("button", { name: /columns with no values/ })).toBeNull();
});

it("puts one trace per row in the row's last cell, never under the row label", () => {
  const calls = renderGrid([
    { label: "Revenue", band: "Operating", kind: "money", cells: ["1", "2", "3"].map(value) },
    { label: "EBITDA", band: "Operating", kind: "money", cells: ["4", "5", "6"].map(value) },
  ]);
  // The Trace header spans both header rows at the table's right edge.
  const trace = grid().getByRole("columnheader", { name: "Trace" });
  expect(trace).toHaveAttribute("rowspan", "2");
  expect(trace.parentElement?.lastElementChild).toBe(trace);
  for (const label of ["Revenue", "EBITDA"]) {
    const row = rowOf(label);
    expect(within(row).getAllByRole("button")).toHaveLength(1);
    expect(within(row).getAllByRole("cell").at(-1)).toContainElement(
      within(row).getByRole("button", { name: `Show sources for ${label}` }),
    );
    expect(within(within(row).getByRole("rowheader")).queryByRole("button")).toBeNull();
  }
  const revenue = calls.filter(({ name }) => name === "Revenue").at(-1)?.selection;
  expect(revenue).toMatchObject({
    case: "Base case",
    row: "Revenue",
    rawGroups: ["Base case"],
    periods: ["FY2026E", "FY2027E", "FY2028E"],
  });
});

it("groups the rows by their bands, with ratios and growth in the same table as revenue", () => {
  renderGrid([
    { label: "Revenue", band: "Operating", kind: "money", cells: ["1", "2", "3"].map(value) },
    {
      label: "Revenue YoY growth",
      band: "Operating",
      kind: "percent",
      cells: ["5.0%", "4.0%", "3.0%"].map(value),
    },
    {
      label: "Net leverage",
      band: "Credit metrics",
      kind: "multiple",
      cells: ["5.50x", "5.65x", "3.05x"].map(value),
    },
    {
      label: "Interest cover",
      band: "Credit metrics",
      kind: "multiple",
      cells: [value("3.01x"), gap(NOT_WRITTEN), gap(NOT_WRITTEN)],
    },
  ]);
  const table = screen.getByRole("table", { name: "Forecast grid" });
  const bodies = table.querySelectorAll("tbody");
  expect(bodies).toHaveLength(2);
  const [operating, credit] = [...bodies];
  if (!operating || !credit) throw new Error("Missing band groups");
  expect(
    within(operating).getByRole("rowheader", { name: "Operating Accounts and growth rates" }),
  ).toBeInTheDocument();
  expect(within(operating).getByRole("rowheader", { name: "Revenue" })).toBeInTheDocument();
  expect(within(operating).getByRole("rowheader", { name: "Revenue YoY growth" })).toBeVisible();
  expect(within(credit).getByRole("rowheader", { name: /^Credit metrics/ })).toHaveTextContent(
    "Ratios",
  );
  expect(within(credit).getByRole("cell", { name: "5.65x" })).toBeInTheDocument();
  expect(within(credit).getByRole("rowheader", { name: "Interest cover" })).toBeInTheDocument();
  expect(screen.queryByRole("radiogroup")).toBeNull();
  expect(screen.queryByRole("group", { name: /figure or table/u })).toBeNull();
  expect(screen.queryByRole("combobox")).toBeNull();
  expect(screen.queryByText("USD millions")).toBeNull();
});

it("leads the selected case with the latest actual year under an Actual band and names the case", () => {
  renderGrid(
    [
      {
        label: "Revenue",
        band: "Operating",
        kind: "money",
        cells: ["90", "95", "100", "110"].map(value),
      },
    ],
    [
      { label: "FY2024", group: "Fiscal year" },
      { label: "FY2025", group: "Fiscal year" },
      { label: "FY2026E", group: "Base case" },
      { label: "FY2027E", group: "Base case" },
    ],
  );
  const headers = grid()
    .getAllByRole("columnheader")
    .map((header) => header.textContent);
  expect(headers).toEqual([
    "Measure",
    "Actual",
    "Forecast · Base case",
    "Trace",
    "FY2025",
    "FY2026E",
    "FY2027E",
  ]);
  expect(within(rowOf("Revenue")).queryByRole("cell", { name: "90" })).toBeNull();
  showColumns("History");
  expect(grid().getByRole("columnheader", { name: "FY2024" })).toBeInTheDocument();
  expect(grid().queryByRole("columnheader", { name: "FY2026E" })).toBeNull();
});

it("keeps the latest reported period visible but trends only the selected case's fiscal years", () => {
  renderGrid(revenueRow(["90", "100", "110", "120"]), [
    { label: "LTM FY2024", group: "Last twelve months" },
    { label: "FY2025E", group: "Base case" },
    { label: "FY2026E", group: "Base case" },
    { label: "FY2027E", group: "Base case" },
  ]);

  expect(grid().getByRole("columnheader", { name: "LTM FY2024" })).toBeInTheDocument();
  const sparkline = within(rowOf("Revenue")).getByRole("img", {
    name: "Revenue, FY2025E to FY2027E",
  });
  expect(sparkline.querySelector("path")).toHaveAttribute("data-values", "100 110 120");
});

it("keeps a history trend on its one written fiscal-year group", () => {
  renderGrid(revenueRow(["90", "100", "110"]), [
    { label: "FY2024", group: "Fiscal year" },
    { label: "FY2025", group: "Fiscal year" },
    { label: "FY2026", group: "Fiscal year" },
  ]);
  expect(
    within(rowOf("Revenue")).getByRole("img", { name: "Revenue, FY2024 to FY2026" }),
  ).toBeInTheDocument();
});

it("does not join history columns from separate written groups", () => {
  renderGrid(revenueRow(["90", "100", "110"]), [
    { label: "FY2024", group: "Earlier filing" },
    { label: "FY2025", group: "Latest filing" },
    { label: "FY2026", group: "Latest filing" },
  ]);
  expect(within(rowOf("Revenue")).queryByRole("img")).toBeNull();
});

it("reads Not published for a case that does not publish the compared year", () => {
  renderGrid(
    [
      {
        label: "Revenue",
        band: "Operating",
        kind: "money",
        cells: ["100", "101", "80", "81", "120"].map(value),
      },
    ],
    [
      { label: "FY2026E", group: "Base case" },
      { label: "FY2027E", group: "Base case" },
      { label: "FY2026E", group: "Downside case" },
      { label: "FY2027E", group: "Downside case" },
      { label: "FY2026E", group: "Upside case" },
    ],
  );
  showColumns("Compare one year");
  expect(yearButtons().map((button) => button.textContent)).toEqual(["FY2026E", "FY2027E"]);
  expect(
    grid()
      .getAllByRole("columnheader")
      .map((header) => header.textContent),
  ).toEqual([
    "Measure",
    "Forecast · FY2027E",
    "Trace",
    "Base case",
    "Downside case",
    "Upside case",
  ]);
  const cells = within(rowOf("Revenue")).getAllByRole("cell");
  expect(cells[0]).toHaveTextContent("101");
  expect(cells[1]).toHaveTextContent("81");
  expect(cells[2]).toHaveTextContent(/^Not published/);
  expect(cells[2]).toHaveAttribute("title", "This case publishes no FY2027E column.");
  expect(screen.getByRole("list", { name: "Gap key" })).toHaveTextContent(
    "Not published: the case publishes no column for this year.",
  );
  fireEvent.click(within(screen.getByRole("group", { name: "Year" })).getByText("FY2026E"));
  expect(within(rowOf("Revenue")).getAllByRole("cell")[2]).toHaveTextContent("120");
  expect(screen.queryByRole("list", { name: "Gap key" })).toBeNull();
});

it("draws the interest basis once, under the table, with its trace", () => {
  const basis = "Base interest is the cash coupon on the drawn facilities.";
  const calls = renderGrid(
    [
      { label: "Interest", band: "Cash", kind: "money", cells: ["7", "8", "9"].map(value) },
      {
        label: "Interest coverage",
        band: "Credit metrics",
        kind: "multiple",
        cells: ["4.0x", "4.1x", "4.2x"].map(value),
      },
    ],
    undefined,
    [basis],
  );
  expect(screen.getAllByText(basis)).toHaveLength(1);
  const item = screen.getByText(basis).closest("li");
  if (!item) throw new Error("The interest basis is not in a list");
  expect(within(item).getByText("Interest basis qualification")).toBeInTheDocument();
  expect(within(item).getByRole("button")).toBeInTheDocument();
  expect(
    screen.getByRole("table").compareDocumentPosition(item) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(calls.some(({ selection }) => selection?.recordedQualification === basis)).toBe(true);
});

it("scrolls both ways in a named focusable region of its own height", () => {
  renderGrid([
    { label: "Revenue", band: "Operating", kind: "money", cells: ["1", "2", "3"].map(value) },
  ]);
  const region = screen.getByRole("region", { name: "Forecast grid table" });
  expect(region).toHaveAttribute("tabindex", "0");
  expect(region.className).toContain("overflow-auto");
  expect(region.className).toContain("max-h-[50vh]");
  expect(within(region).getByRole("rowheader", { name: "Revenue" }).className).toContain("sticky");
});

it("opens a long statement on its totals and the exact rows the page charts, no keyword", () => {
  const line = (label: string, kind = "money", total = false) => ({
    label,
    band: kind === "money" ? "Operating" : "Credit metrics",
    kind,
    total,
    cells: ["1", "2", "3"].map(value),
  });
  const totals = [line("Revenue", "money", true), line("Closing cash", "money", true)];
  // The rows the page's own measure reading chose for the lead and the stats, by row identity.
  const charted = [line("Net debt / Adj EBITDA", "multiple"), line("Interest cover", "multiple")];
  const other = [
    "COGS",
    "Opex",
    "D&A",
    "Cash interest",
    "Capex",
    "Distributions",
    "Opening cash",
    "Opening debt",
    "Leverage-neutral buybacks",
    "Accessible liquidity (incl. RCF)",
  ].map((label) => line(label));
  const rows = [
    ...totals,
    ...other,
    ...charted,
    line("Total leverage (debt / Adj EBITDA)", "multiple"),
  ];
  render(
    <ForecastStatement
      model={gridModel(rows)}
      selectedCase="Base case"
      chartedRows={charted.map(({ label }) => label)}
    />,
  );
  for (const { label } of [...totals, ...charted])
    expect(grid().getByRole("rowheader", { name: label })).toBeVisible();
  for (const { label } of other)
    expect(grid().queryByRole("rowheader", { name: label })).toBeNull();
  // A row named like a measure is not a key row unless the page charts it.
  expect(
    grid().queryByRole("rowheader", { name: "Total leverage (debt / Adj EBITDA)" }),
  ).toBeNull();
  expect(
    screen.getByText("Totals and the leverage, cover and liquidity rows read above: 4 of 15 rows."),
  ).toBeInTheDocument();
  fireEvent.click(
    within(screen.getByRole("group", { name: "Grid rows" })).getByRole("button", {
      name: "All rows",
    }),
  );
  for (const { label } of other)
    expect(grid().getByRole("rowheader", { name: label })).toBeVisible();
});

it("names a history band once where its placeholder column carries the band's name", () => {
  renderGrid(
    [{ label: "Revenue", band: "Operating", kind: "money", cells: [gap(NOT_WRITTEN), value("5")] }],
    [
      { label: "Quarter", group: "Quarter" },
      { label: "FY2026E", group: "Base case" },
    ],
  );
  showColumns("History");
  expect(grid().getAllByRole("columnheader", { name: "Quarter" })).toHaveLength(1);
  expect(grid().queryByRole("columnheader", { name: "FY2026E" })).toBeNull();
  expect(within(rowOf("Revenue")).getAllByRole("cell")[0]).toHaveAccessibleName(
    `n.a. ${NOT_WRITTEN}`,
  );
});

it("merges no gaps with different reasons, nor across the Actual and Forecast bands", () => {
  renderGrid(
    [
      {
        label: "Revenue",
        band: "Operating",
        kind: "money",
        cells: [gap(NOT_WRITTEN), gap(NOT_WRITTEN), gap("another reason"), value("130")],
      },
    ],
    [
      { label: "FY2025", group: "Fiscal year" },
      { label: "FY2026E", group: "Base case" },
      { label: "FY2027E", group: "Base case" },
      { label: "FY2028E", group: "Base case" },
    ],
  );
  const cells = within(rowOf("Revenue")).getAllByRole("cell");
  expect(cells.map((cell) => cell.getAttribute("colspan"))).toEqual([null, null, null, null, null]);
  expect(cells.slice(0, 3).map((cell) => cell.getAttribute("title"))).toEqual([
    NOT_WRITTEN,
    NOT_WRITTEN,
    "another reason",
  ]);
});

it("draws a year missing inside the selected case's span as Not published, in place", () => {
  render(
    <ForecastStatement
      model={{
        cashflow: {
          units: "USD millions",
          columns: [
            { label: "FY2025E", group: "Base case" },
            { label: "FY2027E", group: "Base case" },
          ],
          rows: [
            {
              label: "Revenue",
              band: "Revenue",
              kind: "money",
              total: false,
              cells: [
                { status: "value", exact: "100", display: "100" },
                { status: "value", exact: "120", display: "120" },
              ],
            },
          ],
        },
      }}
      selectedCase="Base case"
      selectedRawGroup="Base case"
    />,
  );
  const table = within(screen.getByRole("table", { name: "Forecast grid" }));
  expect(table.getByRole("columnheader", { name: /FY2026E/ })).toBeInTheDocument();
  const cells = within(
    table.getByRole("rowheader", { name: "Revenue" }).closest("tr") as HTMLElement,
  )
    .getAllByRole("cell")
    .map((cell) => cell.getAttribute("aria-label") ?? cell.textContent);
  expect(cells.slice(0, 3)).toEqual([
    "$100m",
    "Not published This case publishes no FY26E column.", // C-P3
    "$120m",
  ]);
});

// Review of 2026-11-25: the grid reads actual and forecast columns by the one period rule, and
// its leading actual column is the latest reported period. Expected values are written by hand.
const revenueRow = (cells: string[]) => [
  { label: "Revenue", band: "Operating", kind: "money", cells: cells.map(value) },
];
const headersOf = () =>
  grid()
    .getAllByRole("columnheader")
    .map((header) => header.textContent);

it("leads the selected case with the latest reported period, never a pro forma one", () => {
  renderGrid(revenueRow(["98", "95", "99", "90", "100", "110"]), [
    { label: "LTM Jun 2025", group: "Last twelve months" },
    { label: "FY2024", group: "Fiscal year" },
    { label: "PF LTM Jun 2025", group: "Pro forma" },
    { label: "2023", group: "Fiscal year" },
    { label: "FY2026E", group: "Base case" },
    { label: "FY2027E", group: "Base case" },
  ]);
  expect(headersOf()).toEqual([
    "Measure",
    "Actual",
    "Forecast · Base case",
    "Trace",
    "LTM Jun 2025",
    "FY2026E",
    "FY2027E",
  ]);
  expect(within(rowOf("Revenue")).getByRole("cell", { name: "$98m" })).toBeInTheDocument();
});

it("reads an actual year the rule reads, whatever its spelling", () => {
  renderGrid(revenueRow(["90", "95", "100", "110"]), [
    { label: "FY24", group: "Fiscal year" },
    { label: "2023", group: "Fiscal year" },
    { label: "FY2026E", group: "Base case" },
    { label: "FY2027E", group: "Base case" },
  ]);
  expect(headersOf().slice(4)).toEqual(["FY24", "FY2026E", "FY2027E"]);
});

it("draws a row-end sparkline from its exact comparable fiscal-year cells, keeping a gap", () => {
  const columns = ["FY2025E", "FY2026E", "FY2027E", "FY2028E"].map((label) => ({
    label,
    group: "Base case",
  }));
  renderGrid(
    [
      {
        label: "Revenue",
        band: "Operating",
        kind: "money",
        cells: [
          value("9007199254740992"),
          gap(NOT_WRITTEN),
          value("9007199254740994"),
          value("9007199254740995"),
        ],
      },
    ],
    columns,
  );

  const row = rowOf("Revenue");
  const sparkline = within(row).getByRole("img", {
    name: "Revenue, FY2025E to FY2028E",
  });
  expect(sparkline).toBeInTheDocument();
  expect(sparkline.querySelectorAll("path")).toHaveLength(1);
  expect(sparkline.querySelector("path")).toHaveAttribute(
    "data-values",
    "9007199254740994 9007199254740995",
  );
  expect(sparkline.querySelectorAll("line[data-gap]")).toHaveLength(1);
  expect(sparkline.querySelector("circle[data-end]")).toHaveAttribute(
    "data-value",
    "9007199254740995",
  );
});

it("does not draw a row trend across a missing year or a changed annual basis", () => {
  renderGrid(revenueRow(["10", "20", "30"]), [
    { label: "FY2025E", group: "Base case" },
    { label: "FY2027E", group: "Base case" },
    { label: "FY2028E", group: "Base case" },
  ]);
  expect(within(rowOf("Revenue")).queryByRole("img")).toBeNull();

  cleanup();
  renderGrid(revenueRow(["10", "20", "30"]), [
    {
      label: "FY2025E",
      group: "Base case",
      start: "2024-07-01",
      end: "2025-06-30",
    },
    {
      label: "FY2026E",
      group: "Base case",
      start: "2025-07-01",
      end: "2026-06-30",
    },
    {
      label: "FY2027E",
      group: "Base case",
      start: "2026-10-01",
      end: "2027-06-30",
    },
  ]);
  expect(within(rowOf("Revenue")).queryByRole("img")).toBeNull();
});

it("draws dated fiscal years when their recorded annual basis matches", () => {
  renderGrid(revenueRow(["10", "20", "30"]), [
    { label: "FY2025E", group: "Base case", start: "2024-07-01", end: "2025-06-30" },
    { label: "FY2026E", group: "Base case", start: "2025-07-01", end: "2026-06-30" },
    { label: "FY2027E", group: "Base case", start: "2026-07-01", end: "2027-06-30" },
  ]);
  expect(
    within(rowOf("Revenue")).getByRole("img", { name: "Revenue, FY2025E to FY2027E" }),
  ).toBeInTheDocument();
});

it("keeps the grid renderable without a sparkline when fewer than three cells have figures", () => {
  renderGrid(
    [
      {
        label: "Revenue",
        band: "Operating",
        kind: "money",
        cells: [value("10"), gap(NOT_WRITTEN), value("30")],
      },
    ],
    ["FY2025E", "FY2026E", "FY2027E"].map((label) => ({ label, group: "Base case" })),
  );
  expect(within(rowOf("Revenue")).queryByRole("img")).toBeNull();
});

it("keeps non-finite exact figures in the grid without sending them to pixel placement", () => {
  const tooLarge = "9".repeat(400);
  renderGrid(revenueRow([tooLarge, tooLarge, tooLarge]));
  expect(within(rowOf("Revenue")).queryByRole("img")).toBeNull();
  expect(within(rowOf("Revenue")).getAllByRole("cell", { name: tooLarge })).toHaveLength(3);
});

it("does not join the same row across separate forecast cases", () => {
  renderGrid(revenueRow(["10", "20", "30", "11", "21", "31"]), [
    { label: "FY2025E", group: "Base case" },
    { label: "FY2026E", group: "Base case" },
    { label: "FY2027E", group: "Base case" },
    { label: "FY2025E", group: "Downside case" },
    { label: "FY2026E", group: "Downside case" },
    { label: "FY2027E", group: "Downside case" },
  ]);
  showColumns("All cases");
  expect(within(rowOf("Revenue")).queryByRole("img")).toBeNull();
});

it("leads with no actual column where a fiscal year stands beside a dated period", () => {
  renderGrid(revenueRow(["90", "95", "100", "110"]), [
    { label: "FY2025", group: "Fiscal year" },
    { label: "2025-06-30", group: "Interim" },
    { label: "FY2026E", group: "Base case" },
    { label: "FY2027E", group: "Base case" },
  ]);
  expect(headersOf()).toEqual(["Measure", "Forecast · Base case", "Trace", "FY2026E", "FY2027E"]);
  showColumns("History");
  expect(headersOf().slice(-2)).toEqual(["FY2025", "2025-06-30"]);
});

it("finds a year missing inside a case's span from the years the rule reads", () => {
  renderGrid(revenueRow(["100", "120"]), [
    { label: "2026F", group: "Base case" },
    { label: "FY28E", group: "Base case" },
  ]);
  expect(headersOf().slice(3)).toEqual(["2026F", "FY2027E", "FY28E"]);
  expect(
    within(rowOf("Revenue"))
      .getAllByRole("cell")
      .slice(0, 3)
      .map((cell) => cell.getAttribute("aria-label") ?? cell.textContent),
  ).toEqual(["$100m", "Not published This case publishes no FY27E column.", "$120m"]); // C-P3
});

it("lays out the lender model with exact endpoints, credit marks and a separate trend column", () => {
  const columns = [
    { label: "LTM FY2025", group: "Last twelve months", start: "2024-04-01", end: "2025-03-31" },
    ...[2026, 2027, 2028].map((year) => ({
      label: `FY${String(year)}E`,
      group: "Base case",
      start: `${String(year)}-04-01`,
      end: `${String(year + 1)}-03-31`,
    })),
  ];
  const rows = [
    { label: "Revenue", band: "Revenue", kind: "money", values: ["300", "310", "350", "375"] },
    {
      label: "Revenue YoY growth",
      band: "Revenue",
      kind: "percent",
      values: ["0", "-0.02", "0", "0.025"],
    },
    {
      label: "Distributions",
      band: "Cash and liquidity",
      kind: "money",
      values: ["1", "0", "0", "0"],
    },
    {
      label: "Closing cash",
      band: "Cash and liquidity",
      kind: "money",
      values: ["9", "12", "15", "18"],
    },
    {
      label: "Net leverage (net debt / EBITDA)",
      band: "Credit metrics",
      kind: "multiple",
      values: ["2", "5.4999", "5.5", "7"],
    },
    {
      label: "Cash proxy / closing debt",
      band: "Credit metrics",
      kind: "percent",
      values: ["0", "0", "0.01", "-0.03"],
    },
    {
      label: "FCF / debt",
      band: "Credit metrics",
      kind: "percent",
      values: ["0.1", "0", "0.01", "-0.03"],
    },
  ];
  render(
    <ForecastStatement
      caseMode="one"
      selectedRawGroup="Base case"
      model={{
        cashflow: {
          units: "USD millions",
          columns,
          rows: rows.map(({ values, ...row }) => ({ ...row, cells: values.map(value) })),
        },
      }}
    />,
  );

  expect(
    grid()
      .getAllByRole("columnheader")
      .map((cell) => cell.textContent),
  ).toEqual([
    "Measure",
    "Actual",
    "Forecast · Base case",
    "Δ computed",
    "Trend",
    "LTM A",
    "FY26E",
    "FY27E",
    "FY28E",
  ]);
  expect(grid().getByRole("columnheader", { name: "LTM A" })).toHaveAttribute(
    "title",
    "LTM FY2025 · 2024-04-01 to 2025-03-31",
  );
  for (const group of ["P&L", "Cash flow", "Balance sheet", "Credit stats"])
    expect(grid().getByRole("rowheader", { name: group })).toBeVisible();
  const scoped = (name: string) =>
    within(grid().getByRole("rowheader", { name }).closest("tr") as HTMLElement);
  const revenue = scoped("Revenue");
  expect(revenue.getByRole("cell", { name: /\+\$65m/u })).toHaveAttribute(
    "title",
    "Computed · FY2028E 375 less FY2026E 310",
  );
  expect(revenue.getByRole("img", { name: "Revenue, FY2026E to FY2028E" }).closest("td")).toBe(
    revenue.getAllByRole("cell")[5],
  );
  expect(scoped("Revenue YoY growth").getByText("(2.0%)").closest("td")).toHaveClass(
    "text-worse-mark",
  );
  expect(scoped("Revenue YoY growth").getByRole("cell", { name: /\+450bps/u })).toHaveClass(
    "text-pastel-blue-ink", // O-25
  );
  const leverage = scoped("Net leverage (net debt / EBITDA)");
  expect(leverage.getByRole("cell", { name: "5.50x" })).toBeInTheDocument();
  expect(leverage.getByText("Warm").parentElement).toHaveAttribute("data-temperature", "warm");
  expect(leverage.getByText("Hot").parentElement).toHaveAttribute("data-temperature", "hot");
  expect(scoped("Cash proxy / closing debt").queryByText("Warm")).toBeNull();
  expect(scoped("FCF / debt").getAllByText("Warm")).toHaveLength(2);
});

it("withholds change and trend when the prior forecast has a repeated short-period basis", () => {
  const columns = [2026, 2027, 2028].map((year) => ({
    label: `FY${String(year)}E`,
    group: "Base case",
    start: `${String(year)}-07-01`,
    end: `${String(year)}-12-31`,
  }));
  render(<ForecastStatement model={model(columns)} caseMode="one" selectedRawGroup="Base case" />);
  expect(grid().getByText("Trend")).toBeVisible();
  expect(grid().queryByRole("img")).toBeNull();
  expect(grid().queryByRole("cell", { name: /Computed/ })).toBeNull();
});

function publishedModel(cashflow: object): ForecastModel {
  return {
    id: "model",
    issuerKey: "issuer",
    runId: "current",
    runFolder: "current",
    href: "",
    download: "",
    sources: [],
    cashflow: { limits: [], ...cashflow },
  };
}

it("shows authored lines in their own basis and traces exact amounts, bounds and written gaps", () => {
  const cols = [
    { label: "FY2026E", group: "Base case", start: "2025-07-01", end: "2026-06-30" },
    { label: "FY2027E", group: "Base case", start: "2026-07-01", end: "2027-06-30" },
  ];
  const current = { label: "LTM FY2025", group: "Last twelve months" };
  const typed = (id: string, label: string, band: string, cells: Record<string, unknown>[]) => ({
    id,
    label,
    band,
    kind: "money",
    total: true,
    cells,
  });
  const cashflow = {
    units: "GBP millions",
    columns: [current, ...cols],
    rows: [
      typed("calc_revenue", "Revenue", "Revenue", ["90", "100", "110"].map(value)),
      {
        label: "Net leverage (net debt / EBITDA)",
        band: "Credit metrics",
        kind: "multiple",
        cells: ["2.5", "5.75", "7.1"].map(value),
      },
    ],
    written: {
      units: "GBP thousands",
      columns: cols,
      rows: [
        typed("revenue", "Revenue", "Profit and loss", ["101500.001", "112500.001"].map(value)),
        typed("business_unit:Revenue", "Revenue", "Profit and loss", ["8000", "9000"].map(value)),
        typed("cost_of_sales", "Cost of sales or issuer cost line", "Profit and loss", [
          { ...value("-1000"), line: "Direct services" },
          { ...value("-5000"), line: "Materials cost" },
        ]),
        typed("fcf", "Free cash flow", "Cash flow", [
          { ...value("0.0000"), basis: "Cash fully allocated to capex." },
          gap("The analyst supplied no FY2027E FCF."),
        ]),
      ],
    },
  };
  const source = (name: string, selection: ForecastSelection = {}) => {
    const context = forecastTraceContext(publishedModel(cashflow), {}, name, selection);
    return <output>{JSON.stringify(context)}</output>;
  };
  render(
    <ForecastStatement
      model={{ cashflow }}
      caseMode="one"
      selectedRawGroup="Base case"
      source={source}
    />,
  );
  const [consolidated, unit] = grid().getAllByRole("rowheader", { name: "Revenue" });
  const revenue = within(consolidated?.closest("tr") as HTMLElement);
  expect(revenue.getByText("£90m")).toBeVisible();
  expect(revenue.getByText("£102m")).toBeVisible();
  expect(revenue.queryByText("£100m")).toBeNull();
  expect(revenue.getByText(/101500\.001 GBP thousands/, { selector: "output" })).toHaveTextContent(
    /90 GBP millions/,
  );
  expect(
    within(unit?.closest("tr") as HTMLElement).getByText(/8000 GBP thousands/, {
      selector: "output",
    }),
  ).toBeVisible();
  const cost = within(
    grid()
      .getByRole("rowheader", { name: "Cost of sales or issuer cost line" })
      .closest("tr") as HTMLElement,
  );
  expect(cost.getByText("(£1m)")).toBeVisible();
  expect(cost.getByText("(£5m)")).toBeVisible();
  expect(cost.queryByText(/^Computed/u)).toBeNull();
  expect(cost.getByText(/Materials cost/, { selector: "output" })).toHaveTextContent(
    /Direct services/,
  );
  const fcf = within(
    grid().getByRole("rowheader", { name: "Free cash flow" }).closest("tr") as HTMLElement,
  );
  expect(fcf.getByText("£0m")).toBeVisible();
  expect(
    fcf.getByRole("cell", { name: /^n\.a\. The analyst supplied no FY2027E FCF/ }),
  ).toBeVisible();
  expect(fcf.getByText(/0\.0000 GBP thousands/)).toHaveTextContent(/Cash fully allocated to capex/);
  expect(grid().getByText("5.75x").closest("[data-temperature]")).toHaveAttribute(
    "data-temperature",
    "warm",
  );

  fireEvent.click(screen.getByRole("button", { name: "Calculated model" }));
  expect(grid().getByText("£100m")).toBeVisible();
  expect(grid().queryByRole("rowheader", { name: "Free cash flow" })).toBeNull();
});

it("leaves an unaligned ratio unavailable and excludes its other-date value from the written trace", () => {
  const period = {
    label: "FY2026E",
    group: "Downside case",
    start: "2025-07-01",
    end: "2026-06-30",
  };
  const row = {
    id: "fcf",
    label: "Free cash flow",
    kind: "money",
    band: "Cash flow",
    cells: [value("0")],
  };
  const cashflow = {
    units: "USD millions",
    notes: ["Downside case is the stress case: a shock applied to the base-case drivers."],
    columns: [{ ...period, start: "2025-10-01" }],
    rows: [
      {
        label: "Net leverage (net debt / EBITDA)",
        kind: "multiple",
        band: "Credit metrics",
        cells: [value("7")],
      },
    ],
    written: {
      units: "USD millions",
      columns: [{ ...period, case: "DOWNSIDE", group: "Downside stress (shock on base drivers)" }],
      rows: [row],
    },
  };
  render(
    <ForecastStatement
      model={{ cashflow }}
      caseMode="one"
      selectedRawGroup="Downside case"
      source={(name, selection = {}) => (
        <output>
          {forecastTraceContext(publishedModel(cashflow), {}, name, selection).statement}
        </output>
      )}
    />,
  );
  expect(grid().getByText("$0m")).toBeVisible();
  expect(
    grid().getByRole("cell", { name: /no unique ratio for this case and recorded date span/ }),
  ).toBeVisible();
  expect(grid().queryByText("7.00x")).toBeNull();
  expect(grid().queryByText(/2025-10-01/)).toBeNull();
});

// Spec 1.1: `FY2025E` is drawn `FY25E`; the lender grid's Year buttons and its one-year column
// band read as its column headers do. The model keeps the written label.
it("draws the lender grid's compared year in compact notation", () => {
  render(
    <ForecastStatement
      model={model(
        ["Base case", "Downside case"].flatMap((group) =>
          ["FY2026E", "FY2027E"].map((label) => ({ label, group })),
        ),
      )}
      caseMode="all"
    />,
  );
  showColumns("Compare one year");
  expect(yearButtons().map((button) => button.textContent)).toEqual(["FY26E", "FY27E"]);
  expect(screen.getByRole("table", { name: "Forecast grid" })).not.toHaveTextContent("FY2026E");
});

// Owner ruling 2026-12-01: the grid opens on the written lines only when a forecast-year cell of a
// written row has a written value; the LTM column and the calculated ratio rows do not count.
function openingModel(writtenCells: Record<string, unknown>[], runId = "run-a") {
  const cols = [{ label: "FY2027E", group: "Base case", start: "2026-07-01", end: "2027-06-30" }];
  const ltm = { label: "LTM FY2026", group: "Last twelve months" };
  return {
    runId,
    cashflow: {
      units: "GBP millions",
      columns: [ltm, ...cols],
      rows: [
        {
          id: "calc_revenue",
          label: "Revenue",
          band: "Revenue",
          kind: "money",
          total: true,
          cells: ["90", "100"].map(value),
        },
        {
          label: "Net leverage (net debt / EBITDA)",
          band: "Credit metrics",
          kind: "multiple",
          cells: ["2.5", "5.75"].map(value),
        },
      ],
      written: {
        units: "GBP millions",
        columns: cols,
        rows: [
          {
            id: "revenue",
            label: "Revenue",
            band: "Profit and loss",
            kind: "money",
            total: true,
            cells: writtenCells,
          },
        ],
      },
    },
  };
}
const pressed = (name: string) => screen.getByRole("button", { name }).getAttribute("aria-pressed");
const openingStatement = (m: ReturnType<typeof openingModel>) => (
  <ForecastStatement model={m} caseMode="one" selectedRawGroup="Base case" />
);

it("opens on the calculated model when no forecast-year cell was written", () => {
  render(openingStatement(openingModel([gap("Not written.")])));
  expect(pressed("Calculated model")).toBe("true");
  expect(pressed("Written forecast")).toBe("false");
});

it("opens on the written forecast when one forecast-year cell was written", () => {
  render(openingStatement(openingModel([value("101")])));
  expect(pressed("Written forecast")).toBe("true");
  expect(pressed("Calculated model")).toBe("false");
});

it("keeps the analyst's view on a re-render and chooses again when the run changes", () => {
  const empty = (runId: string) => openingModel([gap("Not written.")], runId);
  const full = (runId: string) => openingModel([value("101")], runId);
  const shown = render(openingStatement(empty("run-a")));
  fireEvent.click(screen.getByRole("button", { name: "Written forecast" }));
  shown.rerender(openingStatement(empty("run-a")));
  expect(pressed("Written forecast")).toBe("true");

  // A run with written values: the opening view is Written, not the analyst's earlier pick.
  shown.rerender(openingStatement(full("run-b")));
  expect(pressed("Written forecast")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Calculated model" }));
  shown.rerender(openingStatement(full("run-b")));
  expect(pressed("Calculated model")).toBe("true");

  // Back to a run with none: Calculated, whichever view the analyst left.
  shown.rerender(openingStatement(empty("run-c")));
  expect(pressed("Calculated model")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Written forecast" }));
  shown.rerender(openingStatement(full("run-d")));
  expect(pressed("Written forecast")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Calculated model" }));
  shown.rerender(openingStatement(full("run-e")));
  expect(pressed("Written forecast")).toBe("true");
});

// Case change: the opening view is chosen again, including on return to an earlier case.
const noValue = () => ({ status: "na", exact: null, display: "n.a.", reason: "Not written." });
function twoCaseModel() {
  const cols = [
    { label: "FY2027E", group: "Base case", start: "2026-07-01", end: "2027-06-30" },
    { label: "FY2027E", group: "Downside case", start: "2026-07-01", end: "2027-06-30" },
  ];
  return {
    runId: "run-a",
    cashflow: {
      units: "GBP millions",
      columns: cols,
      rows: [
        {
          label: "Revenue",
          band: "Revenue",
          kind: "money",
          total: true,
          cells: ["100", "80"].map(value),
        },
      ],
      written: {
        units: "GBP millions",
        columns: cols,
        rows: [
          {
            id: "revenue",
            label: "Revenue",
            band: "Profit and loss",
            kind: "money",
            total: true,
            cells: [value("101"), noValue()],
          },
        ],
      },
    },
  };
}
const twoCases = twoCaseModel();
const caseView = (selectedCase: string, selectedRawGroup: string) => (
  <ForecastStatement
    model={twoCases}
    caseMode="one"
    selectedCase={selectedCase}
    selectedRawGroup={selectedRawGroup}
  />
);

it("a change of selectedRawGroup drops the analyst's pick", () => {
  const shown = render(caseView("Base", "Base case"));
  expect(pressed("Written forecast")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Calculated model" }));
  shown.rerender(caseView("Base", "Base case"));
  expect(pressed("Calculated model")).toBe("true");
  shown.rerender(caseView("Base", "Downside case"));
  // Owner 2026-12-02: Downside wrote nothing, so it opens on Calculated though Base wrote lines.
  expect(pressed("Calculated model")).toBe("true");
});

it("a change of selectedCase alone drops the analyst's pick", () => {
  const shown = render(caseView("Base", "Base case"));
  fireEvent.click(screen.getByRole("button", { name: "Calculated model" }));
  shown.rerender(caseView("Base renamed", "Base case"));
  expect(pressed("Written forecast")).toBe("true");
});

it("returning to an earlier case chooses the opening view again (A -> B -> A)", () => {
  const shown = render(caseView("Base", "Base case"));
  fireEvent.click(screen.getByRole("button", { name: "Calculated model" }));
  shown.rerender(caseView("Downside", "Downside case"));
  expect(pressed("Calculated model")).toBe("true");
  shown.rerender(caseView("Base", "Base case"));
  // Ruling: the case changed, so the default is recomputed; the stale pick must not return.
  expect(pressed("Written forecast")).toBe("true");
});

it("opens a single shown case on its own written lines only", () => {
  render(caseView("Base", "Base case"));
  expect(pressed("Written forecast")).toBe("true");
  cleanup();
  render(caseView("Downside", "Downside case"));
  expect(pressed("Calculated model")).toBe("true");
  expect(pressed("Written forecast")).toBe("false");
});

it("opens all shown cases on Written when any case wrote a value", () => {
  render(<ForecastStatement model={twoCases} caseMode="all" />);
  expect(pressed("Written forecast")).toBe("true");
});

it("D-18: rounds excessive Decimal precision in Δ computed basis while keeping trace exact and clean integers unchanged", () => {
  const columns = [2026, 2027, 2028].map((year) => ({
    label: `FY${String(year)}E`,
    group: "Base case",
    start: `${String(year)}-04-01`,
    end: `${String(year + 1)}-03-31`,
  }));
  const longFrom = "2.7837118230861642452708218124622743353";
  const longTo = "2.6756169003134988901103631415439007452";
  const cashflow = {
    units: "USD millions",
    limits: [],
    columns,
    rows: [
      {
        label: "Revenue",
        band: "Revenue",
        kind: "money",
        total: true,
        cells: ["310", "350", "375"].map(value),
      },
      {
        label: "EBITDA",
        band: "Revenue",
        kind: "money",
        total: false,
        cells: ["6100.12345678", "6200.5", "6268.67592624"].map(value),
      },
      {
        label: "Capex",
        band: "Cash and liquidity",
        kind: "money",
        total: false,
        cells: ["10.12345678", "11.5", "12.34567890"].map(value),
      },
      {
        label: "Revenue YoY growth",
        band: "Revenue",
        kind: "percent",
        total: false,
        cells: [
          "0.10123456789012345678901234567890123456",
          "0.11",
          "0.12345678901234567890123456789012345678",
        ].map(value),
      },
      {
        label: "Net leverage (net debt / EBITDA)",
        band: "Credit metrics",
        kind: "multiple",
        total: false,
        cells: [longFrom, "2.73", longTo].map(value),
      },
    ],
  };
  const traces: Record<string, string> = {};
  render(
    <ForecastStatement
      caseMode="one"
      selectedRawGroup="Base case"
      model={{ cashflow }}
      source={(name, selection = {}) => {
        traces[name] = forecastTraceContext(
          publishedModel(cashflow),
          {},
          name,
          selection,
        ).statement;
        return <button type="button">{`Trace ${name}`}</button>;
      }}
    />,
  );
  const scoped = (name: string) =>
    within(grid().getByRole("rowheader", { name }).closest("tr") as HTMLElement);

  expect(scoped("Revenue").getByRole("cell", { name: /\+\$65m/u })).toHaveAttribute(
    "title",
    "Computed · FY2028E 375 less FY2026E 310",
  );
  expect(scoped("EBITDA").getByRole("cell", { name: /\+\$169m/u })).toHaveAttribute(
    "title",
    "Computed · FY2028E 6,269 less FY2026E 6,100 (operands rounded; written in trace)",
  );
  expect(scoped("Capex").getByRole("cell", { name: /\+\$2m/u })).toHaveAttribute(
    "title",
    "Computed · FY2028E 12.35 less FY2026E 10.12 (operands rounded; written in trace)",
  );
  expect(scoped("Revenue YoY growth").getByRole("cell", { name: /\+222bps/u })).toHaveAttribute(
    "title",
    "Computed · FY2028E 0.123 less FY2026E 0.101 (operands rounded; written in trace)",
  );
  const leverageCell = scoped("Net leverage (net debt / EBITDA)").getByRole("cell", {
    name: /\(0\.11x\)/u,
  });
  expect(leverageCell).toHaveAttribute(
    "title",
    "Computed · FY2028E 2.68 less FY2026E 2.78 (operands rounded; written in trace)",
  );
  expect(leverageCell).not.toHaveTextContent(longFrom);
  expect(leverageCell).not.toHaveTextContent(longTo);

  // Full unrounded values stay in the trace drawer context.
  expect(traces["Net leverage (net debt / EBITDA)"]).toContain(longFrom);
  expect(traces["Net leverage (net debt / EBITDA)"]).toContain(longTo);
});

it("shows a quiet top marker legend above the table and routes remaining untyped/numeric decimals through displayNumber", () => {
  const cashflow = {
    units: "USD millions",
    columns: [{ label: "FY2027E", group: "Base case" }],
    rows: [
      {
        label: "Revenue",
        band: "P&L",
        kind: "money",
        total: true,
        cells: [{ status: "value", exact: 1234.5678, display: "1234.5678" }],
      },
      {
        label: "Legacy leverage",
        band: "Credit metrics",
        kind: "",
        total: false,
        cells: [{ status: "value", display: "1.460123x" }],
      },
      {
        label: "Legacy margin",
        band: "Credit metrics",
        kind: "",
        total: false,
        cells: [{ status: "value", exact: "0.34125", display: "34.125%" }],
      },
      {
        label: "Spread change",
        band: "Credit metrics",
        kind: "bps",
        total: false,
        cells: [{ status: "value", exact: "125.6", display: "125.6" }],
      },
      {
        label: "Tiny percentage",
        band: "Credit metrics",
        kind: "",
        total: false,
        cells: [{ status: "value", exact: "0.002", display: "0.002%" }],
      },
      {
        label: "Missing metric",
        band: "Credit metrics",
        kind: "multiple",
        total: false,
        cells: [{ status: "na", exact: null, display: "n.a.", reason: "Not calculated" }],
      },
    ],
  };
  render(<ForecastStatement model={{ cashflow }} />);
  const tableEl = screen.getByRole("table", { name: "Forecast grid" });
  const legend = screen.getByText(/no figure published or calculated/i);
  expect(legend).toHaveClass("max-w-prose");
  expect(legend.compareDocumentPosition(tableEl) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  const table = within(tableEl);
  expect(table.getByText("$1,235m")).toBeInTheDocument();
  expect(table.getByText("1.46x")).toBeInTheDocument();
  expect(table.getByText("34.1%")).toBeInTheDocument();
  expect(table.getByText("126bps")).toBeInTheDocument();
  expect(table.getByText("<0.1%")).toBeInTheDocument();
  expect(table.queryByText("0.2%")).toBeNull();
  expect(table.queryByText("1.460123x")).toBeNull();
  expect(table.queryByText("34.125%")).toBeNull();
  expect(table.getByText("1.46x").closest("td")).toHaveAttribute("title", "1.460123x");
});
