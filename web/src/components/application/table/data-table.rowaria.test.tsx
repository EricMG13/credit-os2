import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { DataTable } from "./data-table";
import type { DataTableColumn } from "./data-table";

afterEach(cleanup);

type Row = { id: string; index: number; name: string; open?: boolean };
const columns: DataTableColumn<Row>[] = [
  { key: "name", header: "Measure", cell: (r: Row) => r.name },
];
const nested = (
  <table>
    <tbody>
      <tr>
        <td>n1</td>
      </tr>
      <tr>
        <td>n2</td>
      </tr>
    </tbody>
  </table>
);

it("indexes outer rows in order and leaves a full row's nested table rows alone", async () => {
  const rows: Row[] = [
    { id: "a", index: 10, name: "A", open: true },
    { id: "b", index: 11, name: "B" },
    { id: "c", index: 12, name: "C" },
  ];
  render(
    <DataTable
      rowId={(r: Row) => r.id}
      label="Results"
      rows={rows}
      columns={columns}
      rowCount={20}
      rowIndex={(r: Row) => r.index}
      fullRow={(r: Row) => (r.open ? nested : null)}
    />,
  );
  await act(async () => {
    await Promise.resolve();
  });
  const outer = screen
    .getAllByRole("row")
    .filter((tr) => tr.closest("table")?.getAttribute("aria-label") === "Results");
  expect(outer.map((tr) => tr.getAttribute("aria-rowindex"))).toEqual(["1", "10", "11", "12"]);
  for (const tr of document.querySelectorAll("table table tr")) {
    expect(tr.hasAttribute("aria-rowindex")).toBe(false);
  }
});

it("removes the attributes when the props are removed", () => {
  const rows: Row[] = [{ id: "a", index: 501, name: "A" }];
  const props = { rowId: (r: Row) => r.id, label: "Results", rows, columns };
  const { rerender } = render(
    <DataTable {...props} rowCount={900} rowIndex={(r: Row) => r.index} />,
  );
  rerender(<DataTable {...props} />);
  const table = screen.getByRole("grid", { name: "Results" });
  expect(table.getAttribute("aria-rowcount")).not.toBe("900");
  for (const tr of screen.getAllByRole("row")) {
    expect(tr.hasAttribute("aria-rowindex")).toBe(false);
  }
});
