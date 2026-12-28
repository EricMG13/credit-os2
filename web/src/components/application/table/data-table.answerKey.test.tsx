import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DataTable } from "./data-table";
import type { DataTableColumn } from "./data-table";

afterEach(cleanup);

type Row = { id: string; name: string; v: string | null };
const rows: Row[] = [
  { id: "a", name: "Revenue", v: "2,250" },
  { id: "b", name: "EBITDA", v: null },
];
const nameColumn: DataTableColumn<Row> = {
  key: "name",
  header: "Measure",
  cell: (r: Row) => r.name,
};
const valueColumn: DataTableColumn<Row> = {
  key: "v",
  header: "FY24",
  numeric: true,
  sortable: true,
  cell: (r: Row) => r.v,
};
const columns = [nameColumn, valueColumn];

it("names the table", () => {
  render(<DataTable rowId={(r: Row) => r.id} label="Results" rows={rows} columns={columns} />);
  expect(
    screen.queryByRole("grid", { name: "Results" }) ??
      screen.getByRole("table", { name: "Results" }),
  ).toBeInTheDocument();
});

it("draws a missing cell as a dash, never n.a.", () => {
  render(<DataTable rowId={(r: Row) => r.id} label="Results" rows={rows} columns={columns} />);
  expect(screen.getByText("–")).toBeInTheDocument();
  expect(screen.queryByText(/n\.a\./i)).toBeNull();
});

it("draws nothing without rows", () => {
  const { container } = render(
    <DataTable rowId={(r: Row) => r.id} label="Results" rows={[]} columns={columns} />,
  );
  expect(container.firstChild).toBeNull();
});

it("asks for ascending then descending order on the sortable heading", () => {
  const onSortChange = vi.fn();
  const { rerender } = render(
    <DataTable
      rowId={(r: Row) => r.id}
      label="Results"
      rows={rows}
      columns={columns}
      sort={null}
      onSortChange={onSortChange}
    />,
  );
  fireEvent.click(screen.getByText("FY24"));
  expect(onSortChange).toHaveBeenLastCalledWith({ column: "v", direction: "ascending" });
  rerender(
    <DataTable
      rowId={(r: Row) => r.id}
      label="Results"
      rows={rows}
      columns={columns}
      sort={{ column: "v", direction: "ascending" }}
      onSortChange={onSortChange}
    />,
  );
  fireEvent.click(screen.getByText("FY24"));
  expect(onSortChange).toHaveBeenLastCalledWith({ column: "v", direction: "descending" });
});

it("draws a full-width row in place of its cells", () => {
  const cell = vi.fn((r: Row) => r.v);
  render(
    <DataTable
      rowId={(r: Row) => r.id}
      label="Results"
      rows={rows}
      columns={[nameColumn, { ...valueColumn, cell }]}
      fullRow={(r: Row) => (r.id === "b" ? <span>Group B</span> : null)}
    />,
  );
  expect(screen.getByText("Group B")).toBeInTheDocument();
  expect(cell.mock.calls.map(([r]) => r.id)).not.toContain("b");
});
