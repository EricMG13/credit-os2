import type {
  ComponentProps,
  ComponentPropsWithRef,
  FocusEvent,
  ReactElement,
  ReactNode,
} from "react";
import { isValidElement, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { SortDescriptor } from "react-aria-components";
import { cx } from "@/utils/cx";
import { Table } from "./table";

export interface DataTableColumn<Row> {
  /** Stable id. The sort state names a column by it. */
  key: string;
  /** The heading text. */
  header: string;
  /** Optional (S6 Q11): help for the heading, drawn as a tooltip and as its accessible description. */
  help?: string;
  /** "end" right-aligns the heading and its cells. Default "start"; `numeric` implies "end". */
  align?: "start" | "end";
  /** A figure column: tabular numerals, right-aligned (§1.4). */
  numeric?: boolean;
  /** The heading is a sort control and shows the sort direction. */
  sortable?: boolean;
  /** Keeps the column in view when the table scrolls sideways (Coverage's Issuer column, §6.3). */
  pinned?: boolean;
  /** The cell. `null`, `undefined` or "" is a missing figure and is drawn `–` (§1.2). */
  cell: (row: Row) => ReactNode;
}

/** Frozen §1.9.8 contract type; consumers land with S3/S5. @public */
export interface DataTableSort {
  column: string;
  direction: "ascending" | "descending";
}

export interface DataTableProps<Row> {
  /** The table's accessible name. */
  label: string;
  columns: readonly DataTableColumn<Row>[];
  /** Drawn in the order given. The table never sorts, filters, groups or windows rows. */
  rows: readonly Row[];
  /** A stable id per row. */
  rowId: (row: Row) => string;
  /** The sorted column and its direction; `null` or omitted when no column is sorted. */
  sort?: DataTableSort | null;
  /** Called when a sortable heading is pressed. The caller reorders `rows`. */
  onSortChange?: (sort: DataTableSort) => void;
  /** A data row's height in px (§1.4): 40 report (default), 36 Library, 32 compact or Coverage. */
  rowHeight?: 40 | 36 | 32;
  /**
   * The header row stays at the top of the scroll box, which the caller then owns. When focus
   * enters a cell, DataTable scrolls the nearest sideways-scrolling ancestor so the cell is not
   * under the pinned column (§1.9.8); the caller adds no padding.
   */
  stickyHeader?: boolean;
  /**
   * A row for which this returns an element is drawn as one cell across every column, and
   * `cell` is not called for it: a group header, or the open part of an expanded row. A full
   * row is as tall as its content, not `rowHeight`.
   */
  fullRow?: (row: Row) => ReactNode;
  /**
   * The total number of rows in the full data set, header row included, set as `aria-rowcount`
   * on the table. For a windowed table that draws only part of `rows`. Omitted: react-aria's
   * default stands.
   */
  rowCount?: number;
  /**
   * A data row's 1-based position in the full data set, set as `aria-rowindex` on the row; the
   * header row is 1, so the first data row is 2 or more. Omitted: react-aria's default stands.
   */
  rowIndex?: (row: Row) => number;
}

const ROW_HEIGHT = { 40: "h-10", 36: "h-9", 32: "h-8" } as const;

/** The `Table` wraps itself in an `overflow-x-auto` box; this table owns scrolling instead. */
const WRAPPER = "[&>div]:overflow-visible";

/** How long after focus react-aria's own scroll into view is still corrected, in ms. */
const FOCUS_SCROLL_WINDOW_MS = 300;
/** Input that means the user, not react-aria, is moving the scroll box. */
const USER_SCROLL_EVENTS = ["wheel", "pointerdown", "touchstart"] as const;
const CAPTURE = { capture: true, passive: true } as const;

const PINNED = "sticky left-0 z-1 bg-surface-card group-hover:bg-surface-subtle";

/**
 * react-aria-components filters `aria-rowcount` and `aria-rowindex` out of the props passed to
 * its Table and Row and sets them itself only for a virtualized table, so they go on through the
 * `render` prop. Undefined renders the default element.
 */
type TableRender = NonNullable<ComponentProps<typeof Table>["render"]>;
type RowRender = NonNullable<ComponentProps<typeof Table.Row>["render"]>;

function tableRender(count: number | undefined): TableRender | undefined {
  if (count === undefined) return undefined;
  // react-aria renders a table element here (its type also allows a div); the cast follows that.
  return (props) => <table {...(props as ComponentPropsWithRef<"table">)} aria-rowcount={count} />;
}

function rowRender(index: number | undefined): RowRender | undefined {
  if (index === undefined) return undefined;
  // react-aria renders a tr element here (its type also allows a div); the cast follows that.
  return (props) => <tr {...(props as ComponentPropsWithRef<"tr">)} aria-rowindex={index} />;
}

/** The header row has no render hook: its `aria-rowindex` is 1 when `rowIndex` is given, else removed. */
function headerRef(indexed: boolean): (thead: HTMLTableSectionElement | null) => void {
  return (thead) => {
    const tr = thead?.querySelector("tr");
    if (!tr) return;
    if (indexed) tr.setAttribute("aria-rowindex", "1");
    else tr.removeAttribute("aria-rowindex");
  };
}

/** The widest pinned heading in `box`, in px; 0 when no column is pinned. */
function pinnedWidth<Row>(box: HTMLElement, columns: readonly DataTableColumn<Row>[]): number {
  const headings = box.querySelectorAll("thead th");
  let widest = 0;
  columns.forEach((column, index) => {
    const heading = headings[index];
    if (column.pinned === true && heading) {
      widest = Math.max(widest, heading.getBoundingClientRect().width);
    }
  });
  return widest;
}

/** A box that really scrolls sideways: computed overflow-x auto or scroll, and content wider than it. */
function scrollsSideways(element: HTMLElement): boolean {
  const overflow = getComputedStyle(element).overflowX;
  return (
    (overflow === "auto" || overflow === "scroll") && element.scrollWidth > element.clientWidth
  );
}

/** The nearest box at or above `from` that scrolls horizontally, or null. */
function sidewaysScroller(from: HTMLElement | null): HTMLElement | null {
  for (let node = from; node; node = node.parentElement) {
    if (scrollsSideways(node)) return node;
  }
  return null;
}

/**
 * When focus enters a body cell (or something inside it) that lies under the pinned column,
 * scrolls `scroller` back by the overlap so the cell is clear of it (§1.9.8). A pinned cell, or
 * one already clear, leaves `scrollLeft` alone.
 */
function clearPinnedColumn(table: HTMLElement, target: HTMLElement, scroller: HTMLElement | null) {
  const cell = target.closest<HTMLElement>("td, th");
  const pinned = table.querySelector<HTMLElement>("thead th[class*='sticky'][class*='left-0']");
  if (!pinned || !scroller || !cell?.closest("tbody") || cell.matches("[class*='left-0']")) return;
  const overlap = pinned.getBoundingClientRect().right - cell.getBoundingClientRect().left;
  if (overlap > 0) scroller.scrollLeft -= overlap;
}

function isEnd<Row>(column: DataTableColumn<Row>): boolean {
  return column.numeric === true || column.align === "end";
}

function isMissing(value: ReactNode): boolean {
  return value === null || value === undefined || value === "";
}

/** The sort a press on `column` asks for: ascending first, descending on the next press. */
function nextSort(sort: DataTableSort | null | undefined, column: string): DataTableSort {
  const direction =
    sort?.column === column && sort.direction === "ascending" ? "descending" : "ascending";
  return { column, direction };
}

export function DataTable<Row>({
  label,
  columns,
  rows,
  rowId,
  sort,
  onSortChange,
  rowHeight = 40,
  stickyHeader = false,
  fullRow,
  rowCount,
  rowIndex,
}: DataTableProps<Row>): ReactElement | null {
  const box = useRef<HTMLDivElement>(null);
  const [padding, setPadding] = useState(0);
  const watch = useRef<(() => void) | null>(null);

  // A focus watch still running is dropped when the table goes away.
  useEffect(
    () => () => {
      watch.current?.();
    },
    [],
  );

  // Keeps a focused cell from sitting under the pinned column (§1.9.8). react-aria draws the
  // headings after this component's first layout, so the width is read again whenever the box's
  // contents change or it resizes; an environment without ResizeObserver reads on contents only.
  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    const measure = () => {
      setPadding(pinnedWidth(element, columns));
    };
    measure();
    const mutations = new MutationObserver(measure);
    mutations.observe(element, { childList: true, subtree: true });
    const resizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    resizes?.observe(element);
    return () => {
      mutations.disconnect();
      resizes?.disconnect();
    };
  }, [rows.length, columns]);

  if (rows.length === 0) return null;

  const sortDescriptor: SortDescriptor | undefined = sort
    ? { column: sort.column, direction: sort.direction }
    : undefined;

  const table = (
    <Table
      aria-label={label}
      render={tableRender(rowCount)}
      sortDescriptor={sortDescriptor}
      onSortChange={(descriptor) => onSortChange?.(nextSort(sort, String(descriptor.column)))}
    >
      <Table.Header ref={headerRef(rowIndex !== undefined)}>
        {columns.map((column, index) => (
          <Table.Head
            key={column.key}
            id={column.key}
            isRowHeader={index === 0}
            label={column.header}
            help={column.help}
            numeric={isEnd(column)}
            allowsSorting={column.sortable === true}
            className={cx(
              stickyHeader && "sticky top-0 z-2 bg-surface-subtle",
              column.pinned && "sticky left-0 z-3",
              column.pinned && "bg-surface-subtle",
            )}
          />
        ))}
      </Table.Header>
      <Table.Body>
        {rows.map((row) => {
          const open = fullRow?.(row);
          const id = rowId(row);
          if (isValidElement(open)) {
            return (
              <Table.Row key={id} id={id} className="h-auto" render={rowRender(rowIndex?.(row))}>
                <Table.Cell colSpan={columns.length}>{open}</Table.Cell>
              </Table.Row>
            );
          }
          return (
            <Table.Row
              key={id}
              id={id}
              className={cx("group", ROW_HEIGHT[rowHeight])}
              render={rowRender(rowIndex?.(row))}
            >
              {columns.map((column) => {
                const value = column.cell(row);
                return (
                  <Table.Cell
                    key={column.key}
                    numeric={column.numeric === true}
                    className={cx(
                      rowHeight !== 40 && "py-1",
                      column.align === "end" && !column.numeric && "text-right",
                      column.pinned && PINNED,
                    )}
                  >
                    {isMissing(value) ? "–" : value}
                  </Table.Cell>
                );
              })}
            </Table.Row>
          );
        })}
      </Table.Body>
    </Table>
  );

  // Own box: the known scroller. With `stickyHeader`: the caller's box, searched from past
  // DataTable's own wrapper divs, which are overflow-visible whatever their scrollWidth.
  const onFocus = (event: FocusEvent<HTMLElement>) => {
    const root = event.currentTarget;
    const scroller = stickyHeader ? sidewaysScroller(root.parentElement) : root;
    const target = event.target;
    clearPinnedColumn(root, target, scroller);
    // react-aria scrolls the cell into view after the focus event (smooth, so after the next
    // frame), which can slide it under the pinned column again. For a short window, correct each
    // scroll of the box while the target still holds focus; a later user scroll is left alone.
    watch.current?.();
    },
    [],
  );

  // Keeps a focused cell from sitting under the pinned column (§1.9.8). react-aria draws the
  // headings after this component's first layout, so the width is read again whenever the box's
  // contents change or it resizes; an environment without ResizeObserver reads on contents only.
  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    const measure = () => {
      setPadding(pinnedWidth(element, columns));
    };
    measure();
    const mutations = new MutationObserver(measure);
    mutations.observe(element, { childList: true, subtree: true });
    const resizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    resizes?.observe(element);
    return () => {
      mutations.disconnect();
      resizes?.disconnect();
    };
  }, [rows.length, columns]);

  if (rows.length === 0) return null;

  const sortDescriptor: SortDescriptor | undefined = sort
    ? { column: sort.column, direction: sort.direction }
    : undefined;

  const table = (
    <Table
      aria-label={label}
      render={tableRender(rowCount)}
      sortDescriptor={sortDescriptor}
      onSortChange={(descriptor) => onSortChange?.(nextSort(sort, String(descriptor.column)))}
    >
      <Table.Header ref={headerRef(rowIndex !== undefined)}>
        {columns.map((column, index) => (
          <Table.Head
            key={column.key}
            id={column.key}
            isRowHeader={index === 0}
            label={column.header}
            help={column.help}
            numeric={isEnd(column)}
            allowsSorting={column.sortable === true}
            className={cx(
              stickyHeader && "sticky top-0 z-2 bg-surface-subtle",
              column.pinned && "sticky left-0 z-3",
              column.pinned && "bg-surface-subtle",
            )}
          />
        ))}
      </Table.Header>
      <Table.Body>
        {rows.map((row) => {
          const open = fullRow?.(row);
          const id = rowId(row);
          if (isValidElement(open)) {
            return (
              <Table.Row key={id} id={id} className="h-auto" render={rowRender(rowIndex?.(row))}>
                <Table.Cell colSpan={columns.length}>{open}</Table.Cell>
              </Table.Row>
            );
          }
          return (
            <Table.Row
              key={id}
              id={id}
              className={cx("group", ROW_HEIGHT[rowHeight])}
              render={rowRender(rowIndex?.(row))}
            >
              {columns.map((column) => {
                const value = column.cell(row);
                return (
                  <Table.Cell
                    key={column.key}
                    numeric={column.numeric === true}
                    className={cx(
                      rowHeight !== 40 && "py-1",
                      column.align === "end" && !column.numeric && "text-right",
                      column.pinned && PINNED,
                    )}
                  >
                    {isMissing(value) ? "–" : value}
                  </Table.Cell>
                );
              })}
            </Table.Row>
          );
        })}
      </Table.Body>
    </Table>
  );

  // Own box: the known scroller. With `stickyHeader`: the caller's box, searched from past
  // DataTable's own wrapper divs, which are overflow-visible whatever their scrollWidth.
  const onFocus = (event: FocusEvent<HTMLElement>) => {
    const root = event.currentTarget;
    const scroller = stickyHeader ? sidewaysScroller(root.parentElement) : root;
    const target = event.target;
    clearPinnedColumn(root, target, scroller);
    // react-aria's scrollIntoView is instant but runs after the focusin handler, so it can slide
    // the cell under the pinned column again. For a short window, correct each scroll of the box
    // while the target still holds focus; the window ends at the user's own wheel, pointer or
    // touch input, or after FOCUS_SCROLL_WINDOW_MS, so a user scroll is left alone.
    watch.current?.();
    watch.current = null;
    if (!scroller) return;
    const onScroll = () => {
      if (document.activeElement === target) clearPinnedColumn(root, target, scroller);
    };
    const stop = () => {
      window.clearTimeout(timer);
      scroller.removeEventListener("scroll", onScroll);
      for (const kind of USER_SCROLL_EVENTS) scroller.removeEventListener(kind, stop, CAPTURE);
      if (watch.current === stop) watch.current = null;
    };
    const timer = window.setTimeout(stop, FOCUS_SCROLL_WINDOW_MS);
    scroller.addEventListener("scroll", onScroll);
    for (const kind of USER_SCROLL_EVENTS) scroller.addEventListener(kind, stop, CAPTURE);
    watch.current = stop;
  };

  // The caller owns the scroll box with `stickyHeader`: focus moves it, no padding is set here.
  if (stickyHeader) {
    // The wrapper only listens to focus that bubbles from cells; it is not itself interactive.
    return (
      <div className={WRAPPER} onFocus={onFocus}>
        {table}
      </div>
    );
  }

  return (
    <div
      ref={box}
      style={padding > 0 ? { scrollPaddingLeft: padding } : undefined}
      onFocus={onFocus}
      role="region"
      aria-label={label}
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      className={cx("overflow-x-auto outline-focus-ring focus-visible:outline-2", WRAPPER)}
    >
      {table}
    </div>
  );
}
