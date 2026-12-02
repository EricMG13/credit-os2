import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DataTable } from "./data-table";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

type Row = { id: string; name: string; a: string; b: string };
const rows: Row[] = [{ id: "r", name: "Issuer A", a: "1", b: "2" }];
const columns = [
  { key: "name", header: "Issuer", pinned: true, cell: (r: Row) => r.name },
  { key: "a", header: "FY22", cell: (r: Row) => <a href="#a">{r.a}</a> },
  { key: "b", header: "FY23", cell: (r: Row) => r.b },
];

const PINNED_WIDTH = 120;
const COLUMN_WIDTH = 100;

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

function setWidths(element: Element, scrollWidth: number, clientWidth: number) {
  Object.defineProperty(element, "scrollWidth", { configurable: true, value: scrollWidth });
  Object.defineProperty(element, "clientWidth", { configurable: true, value: clientWidth });
}

function mockCells(scroller: HTMLElement) {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    if (this.tagName === "TH" || this.tagName === "TD") {
      const index = (this as HTMLTableCellElement).cellIndex;
      if (index === 0) return rect(0, PINNED_WIDTH);
      return rect(PINNED_WIDTH + COLUMN_WIDTH * (index - 1) - scroller.scrollLeft, COLUMN_WIDTH);
    }
    return rect(0, 0);
  });
}

it("scrolls the real outer scroller, not DataTable's own overflow-visible divs", () => {
  render(
    <div data-testid="scroller" style={{ overflowX: "auto" }}>
      <DataTable stickyHeader label="Coverage" rowId={(r) => r.id} rows={rows} columns={columns} />
    </div>,
  );
  const scroller = screen.getByTestId("scroller");
  setWidths(scroller, 520, 300);
  const wrapper = scroller.firstElementChild;
  const inner = scroller.querySelector("table")?.parentElement;
  if (!wrapper || !inner) throw new Error("DataTable divs missing");
  // Chromium reports the table's full scrollWidth on overflow:visible ancestors too.
  setWidths(wrapper, 520, 300);
  setWidths(inner, 520, 300);
  mockCells(scroller);
  scroller.scrollLeft = 250;
  const cell = screen.getAllByRole("gridcell")[1];
  if (!cell) throw new Error("no cell");
  expect(cell.getBoundingClientRect().left).toBeLessThan(PINNED_WIDTH);
  act(() => {
    cell.focus();
  });
  expect(cell.getBoundingClientRect().left).toBeGreaterThanOrEqual(PINNED_WIDTH);
  expect(scroller.scrollLeft).toBeLessThanOrEqual(130);
  expect(wrapper.scrollLeft).toBe(0);
  expect(inner.scrollLeft).toBe(0);
});

it("brings a cell clear when focus lands on a link inside it", () => {
  render(
    <div data-testid="scroller" style={{ overflowX: "auto" }}>
      <DataTable stickyHeader label="Coverage" rowId={(r) => r.id} rows={rows} columns={columns} />
    </div>,
  );
  const scroller = screen.getByTestId("scroller");
  setWidths(scroller, 520, 300);
  mockCells(scroller);
  scroller.scrollLeft = 150;
  const link = screen.getByRole("link", { name: "1" });
  const cell = link.closest("td");
  if (!cell) throw new Error("no cell");
  expect(cell.getBoundingClientRect().left).toBeLessThan(PINNED_WIDTH);
  act(() => {
    link.focus();
  });
  expect(cell.getBoundingClientRect().left).toBeGreaterThanOrEqual(PINNED_WIDTH);
});

/** Queues animation frames so a test runs them when react-aria's later scroll has happened. */
function queueFrames() {
  const queue = new Map<number, FrameRequestCallback>();
  let next = 1;
  vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
    const id = next;
    next += 1;
    queue.set(id, callback);
    return id;
  });
  vi.spyOn(window, "cancelAnimationFrame").mockImplementation((id) => {
    queue.delete(id);
  });
  return () => {
    const pending = [...queue.values()];
    queue.clear();
    pending.forEach((callback) => {
      callback(0);
    });
  };
}

function renderSticky() {
  render(
    <div data-testid="scroller" style={{ overflowX: "auto" }}>
      <DataTable stickyHeader label="Coverage" rowId={(r) => r.id} rows={rows} columns={columns} />
    </div>,
  );
  const scroller = screen.getByTestId("scroller");
  setWidths(scroller, 520, 300);
  mockCells(scroller);
  return scroller;
}

it("clears a cell that react-aria's later scroll covered after focus", () => {
  const flush = queueFrames();
  const scroller = renderSticky();
  const cell = screen.getAllByRole("gridcell")[1];
  if (!cell) throw new Error("no cell");
  scroller.scrollLeft = 0;
  act(() => {
    cell.focus();
  });
  expect(scroller.scrollLeft).toBe(0);
  scroller.scrollLeft = 250; // react-aria's scrollIntoView, after the focus event
  expect(cell.getBoundingClientRect().left).toBeLessThan(PINNED_WIDTH);
  flush();
  expect(cell.getBoundingClientRect().left).toBeGreaterThanOrEqual(PINNED_WIDTH);
});

it("does not correct after focus has moved on before the frame", () => {
  const flush = queueFrames();
  const scroller = renderSticky();
  const cells = screen.getAllByRole("gridcell");
  const cell = cells[1];
  const pinned = screen.getAllByRole("rowheader")[0];
  if (!cell || !pinned) throw new Error("no cell");
  act(() => {
    cell.focus();
  });
  scroller.scrollLeft = 250;
  act(() => {
    pinned.focus();
  });
  flush();
  expect(scroller.scrollLeft).toBe(250);
});
