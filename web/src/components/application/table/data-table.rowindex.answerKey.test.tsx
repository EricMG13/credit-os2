import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { DataTable } from "./data-table";
import type { DataTableColumn } from "./data-table";

afterEach(cleanup);

type Row = { id: string; index: number; name: string };
const windowRows: Row[] = [
  { id: "r500", index: 501, name: "Alpha" },
  { id: "r501", index: 502, name: "Beta" },
];
const columns: DataTableColumn<Row>[] = [
  { key: "name", header: "Measure", cell: (r: Row) => r.name },
];

const findTable = () =>
  screen.queryByRole("grid", { name: "Results" }) ?? screen.getByRole("table", { name: "Results" });

it("sets aria-rowcount and 1-based aria-rowindex on a windowed table", () => {
  render(
    <DataTable
      rowId={(r: Row) => r.id}
      label="Results"
      rows={windowRows}
      columns={columns}
      rowCount={1002}
      rowIndex={(r: Row) => r.index}
    />,
  );
  expect(findTable()).toHaveAttribute("aria-rowcount", "1002");
  const rendered = screen.getAllByRole("row");
  expect(rendered[0]).toHaveAttribute("aria-rowindex", "1");
  expect(rendered[1]).toHaveAttribute("aria-rowindex", "501");
  expect(rendered[2]).toHaveAttribute("aria-rowindex", "502");
});

it("leaves rowcount and rowindex alone when the props are omitted", () => {
  render(
    <DataTable rowId={(r: Row) => r.id} label="Results" rows={windowRows} columns={columns} />,
  );
  const count = findTable().getAttribute("aria-rowcount");
  expect(count === null || count === String(windowRows.length + 1)).toBe(true);
  for (const row of screen.getAllByRole("row")) {
    expect(row.getAttribute("aria-rowindex")).not.toBe("501");
  }
});
