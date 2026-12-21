import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DataTable } from "./data-table";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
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

function scrolledTo(scroller: HTMLElement, left: number) {
  scroller.scrollLeft = left;
  act(() => {
    scroller.dispatchEvent(new Event("scroll"));
  });
}

it("clears a cell that react-aria's later scroll covered after focus", () => {
  vi.useFakeTimers();
  const scroller = renderSticky();
  const cell = screen.getAllByRole("gridcell")[1];
  if (!cell) throw new Error("no cell");
  scroller.scrollLeft = 0;
  act(() => {
    cell.focus();
  });
  expect(scroller.scrollLeft).toBe(0);
  scrolledTo(scroller, 250); // react-aria's scrollIntoView, after the focus event
  expect(cell.getBoundingClientRect().left).toBeGreaterThanOrEqual(PINNED_WIDTH);
});

it("does not correct after focus has moved on", () => {
  vi.useFakeTimers();
  const scroller = renderSticky();
  const cell = screen.getAllByRole("gridcell")[1];
  const pinned = screen.getAllByRole("rowheader")[0];
  if (!cell || !pinned) throw new Error("no cell");
  act(() => {
    cell.focus();
  });
  act(() => {
    pinned.focus();
  });
  scrolledTo(scroller, 250);
  expect(scroller.scrollLeft).toBe(250);
});

it("leaves a user's scroll alone once the window after focus has passed", () => {
  vi.useFakeTimers();
  const scroller = renderSticky();
  const cell = screen.getAllByRole("gridcell")[1];
  if (!cell) throw new Error("no cell");
  act(() => {
    cell.focus();
  });
  act(() => {
    vi.advanceTimersByTime(1000);
  });
  scrolledTo(scroller, 250);
  expect(scroller.scrollLeft).toBe(250);
});

it.each(["wheel", "pointerdown", "touchstart"])(
  "stops correcting once the user starts scrolling (%s)",
  (kind) => {
    vi.useFakeTimers();
    const scroller = renderSticky();
    const cell = screen.getAllByRole("gridcell")[1];
    if (!cell) throw new Error("no cell");
    scroller.scrollLeft = 0;
    act(() => {
      cell.focus();
    });
    act(() => {
      scroller.dispatchEvent(new Event(kind));
    });
    scrolledTo(scroller, 250); // the user's own scroll, covering the focused cell
    expect(scroller.scrollLeft).toBe(250);
  },
);

it("registers the focus-window scroll listener as passive", () => {
  vi.useFakeTimers();
  const scroller = renderSticky();
  const addSpy = vi.spyOn(scroller, "addEventListener");
  const cell = screen.getAllByRole("gridcell")[1];
  if (!cell) throw new Error("no cell");
  act(() => {
    cell.focus();
  });
  const scrollCalls = addSpy.mock.calls.filter(([type]) => type === "scroll");
  expect(scrollCalls.map(([, , options]) => options)).toEqual([{ passive: true }]);
});
