import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DataTable } from "./data-table";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

type Row = { id: string; name: string; a: string; b: string; c: string };
const rows: Row[] = [{ id: "r", name: "Issuer A", a: "1", b: "2", c: "3" }];
const columns = [
  { key: "name", header: "Issuer", pinned: true, cell: (r: Row) => r.name },
  { key: "a", header: "FY22", cell: (r: Row) => r.a },
  { key: "b", header: "FY23", cell: (r: Row) => r.b },
  { key: "c", header: "FY24", cell: (r: Row) => r.c },
];

const PINNED_WIDTH = 120;
const COLUMN_WIDTH = 100;
const SCROLLER_WIDTH = 300;

function rect(left: number, width: number): DOMRect {
  return {
    left,
    right: left + width,
    width,
    top: 0,
    bottom: 0,
    height: 0,
    x: left,
    y: 0,
    toJSON: () => ({}),
  };
}

/** jsdom has no layout: the scroller, the pinned column and the others get geometry from here. */
function mockGeometry(scroller: HTMLElement) {
  Object.defineProperty(scroller, "scrollWidth", { configurable: true, value: 520 });
  Object.defineProperty(scroller, "clientWidth", { configurable: true, value: SCROLLER_WIDTH });
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    if (this === scroller) return rect(0, SCROLLER_WIDTH);
    if (this.tagName === "TH" || this.tagName === "TD") {
      const index = (this as HTMLTableCellElement).cellIndex;
      if (index === 0) return rect(0, PINNED_WIDTH);
      return rect(PINNED_WIDTH + COLUMN_WIDTH * (index - 1) - scroller.scrollLeft, COLUMN_WIDTH);
    }
    return rect(0, 0);
  });
}

function bodyCell(index: number): HTMLElement {
  const cell = screen.getAllByRole("rowheader").concat(screen.getAllByRole("gridcell"))[index];
  if (!cell) throw new Error(`no body cell ${String(index)}`);
  return cell;
}

/** Focus the last cell, then ArrowLeft until `target` has focus, as a keyboard user would. */
function keyboardTo(target: HTMLElement, last: HTMLElement) {
  act(() => {
    last.focus();
  });
  fireEvent.focus(last);
  for (let step = 0; step < columns.length && document.activeElement !== target; step += 1) {
    fireEvent.keyDown(document.activeElement ?? last, { key: "ArrowLeft" });
  }
  expect(document.activeElement).toBe(target);
}

function left(cell: HTMLElement): number {
  return cell.getBoundingClientRect().left;
}

it("Case A: with stickyHeader a focused cell is moved clear of the pinned column, no caller padding", () => {
  render(
    <div data-testid="scroller" style={{ overflowX: "auto" }}>
      <DataTable stickyHeader label="Coverage" rowId={(r) => r.id} rows={rows} columns={columns} />
    </div>,
  );
  const scroller = screen.getByTestId("scroller");
  mockGeometry(scroller);
  scroller.scrollLeft = 250;
  const target = bodyCell(2);
  expect(left(target)).toBeLessThan(PINNED_WIDTH);
  keyboardTo(target, bodyCell(3));
  expect(left(target)).toBeGreaterThanOrEqual(PINNED_WIDTH);
  expect(scroller.scrollLeft).toBeLessThanOrEqual(100);
  expect(scroller.style.scrollPaddingLeft).toBe("");
});

it("Case B: without stickyHeader the table's own box moves a focused cell clear too", () => {
  render(<DataTable label="Coverage" rowId={(r) => r.id} rows={rows} columns={columns} />);
  const scroller = screen.getByRole("region", { name: "Coverage" });
  mockGeometry(scroller);
  scroller.scrollLeft = 250;
  const target = bodyCell(2);
  expect(left(target)).toBeLessThan(PINNED_WIDTH);
  keyboardTo(target, bodyCell(3));
  expect(left(target)).toBeGreaterThanOrEqual(PINNED_WIDTH);
  expect(scroller.scrollLeft).toBeLessThanOrEqual(100);
});

it("Case C: a cell already clear of the pinned column leaves scrollLeft alone", () => {
  render(
    <div data-testid="scroller" style={{ overflowX: "auto" }}>
      <DataTable stickyHeader label="Coverage" rowId={(r) => r.id} rows={rows} columns={columns} />
    </div>,
  );
  const scroller = screen.getByTestId("scroller");
  mockGeometry(scroller);
  scroller.scrollLeft = 50;
  const target = bodyCell(2);
  expect(left(target)).toBeGreaterThanOrEqual(PINNED_WIDTH);
  keyboardTo(target, bodyCell(3));
  expect(scroller.scrollLeft).toBe(50);
});
