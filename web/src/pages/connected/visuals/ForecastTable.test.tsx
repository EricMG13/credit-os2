import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ForecastTable } from "./ForecastTable";
import type { Grid } from "./LegacyForecast";

const period =
  "Base period is the twelve months to 30 June 2026; Financial foundation prints these twelve-month figures in the H1 2026 column of its credit-metrics table.";
const interest =
  "Base interest is cash interest paid on debt only (USD 776 million); forecast interest_rate is all-in and includes VICI and GLPI cash rent recorded as interest, so forecast interest is not comparable with the base-period cell and coverage on forecast interest is all-in cover.";
function fixture(): Grid {
  return {
    columns: [
      { label: "YTD (H1 2026)", group: "Year to date", start: "2026-01-01", end: "2026-06-30" },
      { label: "FY2027E", group: "Base case", start: "2027-01-01", end: "2027-12-31" },
    ],
    rows: [
      {
        label: "Revenue",
        band: "Operating",
        total: false,
        cells: [
          { status: "value", exact: "11648", display: "11,648" },
          { status: "value", exact: "11812.2368", display: "11,812.24" },
        ],
      },
      {
        label: "Interest",
        band: "Cash",
        total: false,
        cells: [
          { status: "value", exact: "776", display: "776" },
          { status: "value", exact: "2141", display: "2,141" },
        ],
      },
      {
        label: "Zero cash",
        band: "Cash",
        total: false,
        cells: [
          { status: "value", exact: "0", display: "0.00" },
          { status: "value", exact: "0", display: "0.00" },
        ],
      },
      {
        label: "Gross profit",
        band: "Operating",
        total: false,
        cells: [
          {
            status: "na",
            exact: null,
            display: "n.a.",
            reason: "The input does not record gross profit.",
          },
          { status: "nm", exact: null, display: "n.m.", reason: "This line is not projected." },
        ],
      },
    ],
  };
}

it("keeps exact period labels, dates and values with the period and interest qualifications under the table", () => {
  render(
    <ForecastTable
      grid={fixture()}
      title="Model"
      limits={[period, interest]}
      source={(name) => <a href="#inputs">{name} source</a>}
    />,
  );
  const header = screen.getByRole("columnheader", { name: "YTD (H1 2026)" });
  expect(header).toHaveAttribute("title", "2026-01-01 to 2026-06-30");
  expect(header).not.toHaveTextContent(period);
  expect(screen.getByRole("list", { name: "Qualifications" })).toHaveTextContent(period);
  const row = screen.getByRole("row", { name: /^Interest/ });
  expect(row).not.toHaveTextContent(interest);
  expect(screen.getByRole("list", { name: "Qualifications" })).toHaveTextContent(interest);
  expect(within(row).getByRole("cell", { name: "776" })).toBeInTheDocument();
  expect(within(row).getByRole("cell", { name: "2,141" })).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "11,812.24" })).toHaveAttribute("title", "11812.2368");
});

it("draws a period qualification once, under the table, not in a column header", () => {
  const grid = fixture();
  const second = grid.columns[1];
  if (!second) throw new Error("Missing fixture column");
  second.label = "YTD (FY2027)";
  render(
    <ForecastTable
      grid={grid}
      title="Model"
      limits={["Base period is FY2027; PQ-TEXT"]}
      source={(name) => <a href="#inputs">{name} source</a>}
    />,
  );
  for (const header of screen.getAllByRole("columnheader"))
    expect(header).not.toHaveTextContent("PQ-TEXT");
  const hits = screen.getAllByText(/PQ-TEXT/);
  expect(hits).toHaveLength(1);
  const item = hits[0]?.closest("li");
  expect(item).toHaveTextContent("YTD (FY2027)");
  expect(item).toContainElement(screen.getByRole("link", { name: /source$/ }));
  const table = screen.getByRole("table");
  expect(
    table.compareDocumentPosition(item as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});

it("keeps zero visible and restores each unavailable row and its exact reasons on request", () => {
  render(<ForecastTable grid={fixture()} title="Model" limits={[]} />);
  expect(screen.getAllByRole("cell", { name: "0.00" })).toHaveLength(2);
  expect(screen.queryByRole("rowheader", { name: "Gross profit" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Show 1 unavailable rows and reasons" }));
  expect(screen.getByRole("rowheader", { name: "Gross profit" })).toBeInTheDocument();
  expect(screen.getByText("The input does not record gross profit.")).toBeVisible();
  expect(screen.getByText("This line is not projected.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Hide unavailable rows" })).toHaveAttribute(
    "aria-expanded",
    "true",
  );
});

it("retains qualifications at table level when the period association is ambiguous or absent", () => {
  const grid = fixture();
  const first = grid.columns[0];
  if (!first) throw new Error("Missing fixture column");
  grid.columns[1] = { ...first };
  render(<ForecastTable grid={grid} title="Model" limits={[period]} />);
  expect(screen.getByText("Base-period qualification")).toBeInTheDocument();
  expect(screen.getByText(period)).toBeInTheDocument();
  expect(screen.queryByText("Period qualification — recorded label retained")).toBeNull();
});

it("never hides an unknown cell state or a numeric operand even when its status says unavailable", () => {
  const grid = fixture();
  grid.rows = [
    {
      label: "Unknown state",
      band: "",
      total: false,
      cells: [
        { status: "unknown", display: "?" },
        { status: "unknown", display: "?" },
      ],
    },
    {
      label: "Operand present",
      band: "",
      total: false,
      cells: [
        { status: "na", exact: "0", display: "n.a." },
        { status: "nm", exact: null, display: "n.m." },
      ],
    },
  ];
  render(<ForecastTable grid={grid} title="Model" limits={[]} />);
  expect(screen.getByRole("rowheader", { name: "Unknown state" })).toBeInTheDocument();
  expect(screen.getByRole("rowheader", { name: "Operand present" })).toBeInTheDocument();
  expect(screen.queryByRole("button")).toBeNull();
});

it("does not bind a shortened period token to a longer recorded period", () => {
  const grid = fixture();
  const first = grid.columns[0];
  if (!first) throw new Error("Missing fixture column");
  first.label = "YTD (H1 202)";
  render(<ForecastTable grid={grid} title="Model" limits={[period]} />);
  expect(screen.getByText("Base-period qualification")).toBeInTheDocument();
  expect(screen.getByText(period)).toBeInTheDocument();
  expect(screen.queryByText("Period qualification — recorded label retained")).toBeNull();
});

it("shows an entirely unavailable table and every reason without requiring expansion", () => {
  const grid = fixture();
  grid.rows = grid.rows.filter((row) => row.label === "Gross profit");
  render(<ForecastTable grid={grid} title="Model" limits={[]} />);
  expect(screen.getByRole("rowheader", { name: "Gross profit" })).toBeInTheDocument();
  expect(screen.getByText("The input does not record gross profit.")).toBeVisible();
  expect(screen.getByText("This line is not projected.")).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
});

it.each(["n.a.", "–"])(
  "collapses columns whose every cell is %s behind one disclosure and restores them on request",
  (display) => {
    const na = { status: "na", exact: null, display, reason: "Not recorded." }; // C-P3: the app writes "–"
    const grid: Grid = {
      columns: [
        { label: "A", group: "Base case", start: "", end: "" },
        { label: "B", group: "Base case", start: "", end: "" },
        { label: "FY2027E", group: "Base case", start: "", end: "" },
      ],
      rows: [
        {
          label: "Revenue",
          band: "",
          total: false,
          cells: [na, na, { status: "value", exact: "0", display: "0" }],
        },
      ],
    };
    render(<ForecastTable grid={grid} title="Model" limits={[]} />);
    expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Line item",
      "Base case",
      "FY2027E",
    ]);
    expect(screen.getAllByRole("cell")).toHaveLength(1);
    const button = screen.getByRole("button", { name: "Show 2 columns with no values" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(button);
    expect(screen.getByRole("columnheader", { name: "A" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "B" })).toBeInTheDocument();
    expect(screen.getAllByRole("cell")).toHaveLength(3);
    expect(screen.getByRole("button", { name: "Hide columns with no values" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  },
);

it("draws the interest-basis qualification once, under the table, not in the row header", () => {
  render(
    <ForecastTable
      grid={fixture()}
      title="Model"
      limits={["Base interest is IQ-TEXT"]}
      source={(name) => <a href="#inputs">{name} source</a>}
    />,
  );
  for (const header of screen.getAllByRole("rowheader", { name: /^Interest/ }))
    expect(header.textContent).toBe("Interest");
  const hits = screen.getAllByText(/IQ-TEXT/);
  expect(hits).toHaveLength(1);
  const item = hits[0]?.closest("li");
  expect(item).toHaveTextContent("Interest");
  expect(item).toContainElement(screen.getByRole("link", { name: /source$/ }));
  expect(
    screen.getByRole("table").compareDocumentPosition(item as Node) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});

it("draws period and interest qualifications in one list", () => {
  const grid = fixture();
  const second = grid.columns[1];
  if (!second) throw new Error("Missing fixture column");
  second.label = "YTD (FY2027)";
  render(
    <ForecastTable
      grid={grid}
      title="Model"
      limits={["Base period is FY2027; PQ-TEXT", "Base interest is IQ-TEXT"]}
    />,
  );
  const lists = screen.getAllByRole("list");
  expect(lists).toHaveLength(1);
  expect(screen.getAllByText(/PQ-TEXT/)).toHaveLength(1);
  expect(screen.getAllByText(/IQ-TEXT/)).toHaveLength(1);
  expect(lists[0]).toHaveTextContent("PQ-TEXT");
  expect(lists[0]).toHaveTextContent("IQ-TEXT");
});

it("places the retained interest qualification and its source beside both applicable report rows", () => {
  const grid = fixture();
  const interestRow = grid.rows.find((row) => row.label === "Interest");
  if (!interestRow) throw new Error("Missing Interest fixture");
  grid.rows.push({ ...interestRow, label: "Interest coverage (Adj EBITDA / interest)" });
  render(
    <ForecastTable
      grid={grid}
      title="Model"
      limits={[interest]}
      evidenceOnlyQualifications
      source={(name, selection) => (
        <a href="#record" title={selection?.recordedQualification}>
          {name}
        </a>
      )}
    />,
  );
  for (const label of ["Interest", "Interest coverage (Adj EBITDA / interest)"]) {
    const basis = screen.getByRole("rowheader", { name: label + " basis" }).closest("tr");
    if (!basis) throw new Error("Missing basis row");
    expect(basis.previousElementSibling?.querySelector("th")).toHaveTextContent(label);
    expect(within(basis).getByText(interest)).toBeInTheDocument();
    expect(within(basis).getByRole("link")).toHaveAttribute("title", interest);
  }
});

it("routes typed and suffixed unrounded floating-point cells through displayNumber while preserving exact titles", () => {
  const grid: Grid = {
    columns: [{ label: "FY2027E", group: "Base case", start: "2027-01-01", end: "2027-12-31" }],
    rows: [
      {
        label: "Net leverage",
        band: "Credit metrics",
        kind: "multiple",
        total: false,
        cells: [{ status: "value", exact: "2.899999", display: "2.899999" }],
      },
      {
        label: "EBITDA margin",
        band: "Operating",
        kind: "percent",
        total: false,
        cells: [{ status: "value", exact: "0.34125", display: "0.34125" }],
      },
      {
        label: "Numeric exact ratio",
        band: "Credit metrics",
        kind: "multiple",
        total: false,
        cells: [{ status: "value", exact: 4.1234, display: "4.1234" }],
      },
      {
        label: "Legacy ratio",
        band: "Credit metrics",
        total: false,
        cells: [{ status: "value", display: "1.460123x" }],
      },
      {
        label: "Legacy growth",
        band: "Operating",
        total: false,
        cells: [{ status: "value", display: "34.125%" }],
      },
      {
        label: "Tiny rate",
        band: "Operating",
        total: false,
        cells: [{ status: "value", exact: "0.002", display: "0.002%" }],
      },
      {
        label: "Non-finite guard",
        band: "Operating",
        kind: "money",
        total: false,
        cells: [{ status: "value", exact: "9".repeat(400), display: "9".repeat(400) }],
      },
    ],
  };
  render(<ForecastTable grid={grid} title="Model" limits={[]} />);
  expect(screen.getByRole("cell", { name: "2.90x" })).toHaveAttribute("title", "2.899999");
  expect(screen.getByRole("cell", { name: "4.12x" })).toHaveAttribute("title", "4.1234");
  const marginRow = screen.getByRole("row", { name: /EBITDA margin/ });
  expect(marginRow.querySelector("td")).toHaveTextContent("34.1%");
  expect(marginRow.querySelector("td")).toHaveAttribute("title", "0.34125");
  expect(screen.getByRole("cell", { name: "1.46x" })).toHaveAttribute("title", "1.460123x");
  expect(screen.getByRole("cell", { name: "<0.1%" })).toHaveAttribute("title", "0.002");
  expect(screen.queryByText("0.2%")).toBeNull();
  expect(screen.getByRole("cell", { name: "9".repeat(400) })).toBeInTheDocument();
  expect(screen.getAllByRole("cell", { name: "34.1%" })).toHaveLength(2);
  expect(screen.queryByText("2.899999")).toBeNull();
  expect(screen.queryByText("1.460123x")).toBeNull();
  expect(screen.queryByText("34.125%")).toBeNull();
});

it("keeps surviving column and row DOM nodes when toggling empty rows and columns", () => {
  const errors = vi.spyOn(console, "error").mockImplementation(() => undefined);
  try {
    const na = { status: "na", exact: null, display: "n.a.", reason: "Not recorded." };
    const ten = { status: "value", exact: "10", display: "10" };
    const grid: Grid = {
      columns: [
        { label: "A", group: "Base case", start: "", end: "" },
        { label: "FY2027E", group: "Base case", start: "", end: "" },
        { label: "FY2027E", group: "Base case", start: "", end: "" },
      ],
      rows: [
        { label: "Gross profit", band: "Operating", total: false, cells: [na, na, na] },
        { label: "Revenue", band: "Operating", total: false, cells: [na, ten, ten] },
        { label: "Revenue", band: "Operating", total: false, cells: [na, ten, ten] },
      ],
    };
    render(
      <ForecastTable
        grid={grid}
        title="Model"
        limits={["Base period is FY2026; dup", "Base period is FY2026; dup"]}
      />,
    );

    const groupBefore = screen.getByRole("columnheader", { name: "Base case" });
    const colsBefore = screen.getAllByRole("columnheader", { name: "FY2027E" });
    const rowsBefore = screen
      .getAllByRole("rowheader", { name: "Revenue" })
      .map((header) => header.closest("tr"));
    const firstRowCellsBefore = within(rowsBefore[0] as HTMLElement).getAllByRole("cell");

    fireEvent.click(screen.getByRole("button", { name: "Show 1 columns with no values" }));
    expect(screen.getByRole("columnheader", { name: "A" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Base case" })).toBe(groupBefore);
    const colsAfter = screen.getAllByRole("columnheader", { name: "FY2027E" });
    expect(colsAfter[0]).toBe(colsBefore[0]);
    expect(colsAfter[1]).toBe(colsBefore[1]);
    const rowsAfterCols = screen
      .getAllByRole("rowheader", { name: "Revenue" })
      .map((header) => header.closest("tr"));
    expect(rowsAfterCols[0]).toBe(rowsBefore[0]);
    expect(rowsAfterCols[1]).toBe(rowsBefore[1]);
    const firstRowCellsAfter = within(rowsAfterCols[0] as HTMLElement).getAllByRole("cell");
    expect(firstRowCellsAfter).toHaveLength(3);
    expect(firstRowCellsAfter[1]).toBe(firstRowCellsBefore[0]);
    expect(firstRowCellsAfter[2]).toBe(firstRowCellsBefore[1]);

    fireEvent.click(screen.getByRole("button", { name: "Show 1 unavailable rows and reasons" }));
    expect(screen.getByRole("rowheader", { name: "Gross profit" })).toBeInTheDocument();
    const rowsAfterExpand = screen
      .getAllByRole("rowheader", { name: "Revenue" })
      .map((header) => header.closest("tr"));
    expect(rowsAfterExpand[0]).toBe(rowsBefore[0]);
    expect(rowsAfterExpand[1]).toBe(rowsBefore[1]);
    expect(screen.getAllByRole("columnheader", { name: "FY2027E" })[0]).toBe(colsBefore[0]);

    fireEvent.click(screen.getByRole("button", { name: "Hide unavailable rows" }));
    fireEvent.click(screen.getByRole("button", { name: "Hide columns with no values" }));
    expect(errors).not.toHaveBeenCalled();
  } finally {
    errors.mockRestore();
  }
});
