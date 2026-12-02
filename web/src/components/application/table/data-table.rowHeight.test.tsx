import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { DataTable } from "./data-table";

afterEach(cleanup);

type Row = { id: string; name: string };
const rows: Row[] = [{ id: "a", name: "Issuer A" }];
const columns = [{ key: "name", header: "Issuer", cell: (r: Row) => r.name }];

function bodyCell(rowHeight: 40 | 36 | 32): HTMLElement {
  render(
    <DataTable label="T" rowId={(r) => r.id} rows={rows} columns={columns} rowHeight={rowHeight} />,
  );
  return screen.getByRole("rowheader", { name: "Issuer A" }).closest("td, th") as HTMLElement;
}

it("a 36 px row's body cell has py-0.5 and not py-1, so the clean sheet gives it no vertical padding", () => {
  const cell = bodyCell(36);
  expect(cell.classList.contains("py-0.5")).toBe(true);
  expect(cell.classList.contains("py-1")).toBe(false);
});

it("a 32 px row's body cell keeps py-1", () => {
  const cell = bodyCell(32);
  expect(cell.classList.contains("py-1")).toBe(true);
  expect(cell.classList.contains("py-0.5")).toBe(false);
});

it("a 40 px row's body cell has no vertical padding class", () => {
  const cell = bodyCell(40);
  expect(cell.classList.contains("py-1")).toBe(false);
  expect(cell.classList.contains("py-0.5")).toBe(false);
});
