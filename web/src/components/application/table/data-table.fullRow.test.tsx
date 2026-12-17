import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { DataTable } from "./data-table";
import type { DataTableColumn } from "./data-table";

afterEach(cleanup);

type Row = { id: string; kind: "group" | "detail" };
const columns: DataTableColumn<Row>[] = [{ key: "id", header: "Id", cell: (r) => r.id }];

it("applies group tint only to fullRow elements marked data-full-row='group'", () => {
  const rows: Row[] = [
    { id: "g", kind: "group" },
    { id: "d", kind: "detail" },
  ];
  const fullRow = (r: Row) =>
    r.kind === "group" ? <span data-full-row="group">Group</span> : <div>Detail</div>;
  render(
    <DataTable
      label="Group and detail rows"
      rowId={(r) => r.id}
      rows={rows}
      columns={columns}
      fullRow={fullRow}
    />,
  );
  const groupCell = screen.getByText("Group").closest("td, th");
  const detailCell = screen.getByText("Detail").closest("td, th");
  expect(groupCell?.closest("tr")).toHaveClass("h-auto", "bg-surface-subtle");
  expect(groupCell).toHaveClass("border-y", "border-border-hairline", "bg-surface-subtle");
  expect(detailCell?.closest("tr")).toHaveClass("h-auto");
  expect(detailCell?.closest("tr")).not.toHaveClass("bg-surface-subtle");
  expect(detailCell).not.toHaveClass("bg-surface-subtle");
});
