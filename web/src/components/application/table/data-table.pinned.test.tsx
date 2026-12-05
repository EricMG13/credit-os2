import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DataTable } from "./data-table";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

type Row = { id: string; name: string; v: string };
const rows: Row[] = [{ id: "a", name: "Issuer A", v: "1" }];
const columns = [
  { key: "name", header: "Issuer", pinned: true, cell: (r: Row) => r.name },
  { key: "v", header: "FY24", cell: (r: Row) => r.v },
];

function mockPinnedWidth(width: number) {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    const w = this.tagName === "TH" && this.textContent.includes("Issuer") ? width : 0;
    return {
      width: w,
      height: 0,
      top: 0,
      left: 0,
      right: w,
      bottom: 0,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    };
  });
}

it("pads the scroll box by the pinned column's width so a focused cell is not hidden", async () => {
  mockPinnedWidth(120);
  render(<DataTable label="Coverage" rowId={(r) => r.id} rows={rows} columns={columns} />);
  await waitFor(() => {
    expect(screen.getByRole("region", { name: "Coverage" }).style.scrollPaddingLeft).toBe("120px");
  });
});

it("sets no padding when no column is pinned", () => {
  mockPinnedWidth(120);
  render(
    <DataTable
      label="Coverage"
      rowId={(r) => r.id}
      rows={rows}
      columns={columns.map((column) => ({ ...column, pinned: false }))}
    />,
  );
  expect(screen.getByRole("region", { name: "Coverage" }).style.scrollPaddingLeft).toBe("");
});
