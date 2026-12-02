import type { ReactElement, ReactNode } from "react";
import { isValidElement, useLayoutEffect, useRef, useState } from "react";
import type { SortDescriptor } from "react-aria-components";
import { cx } from "@/utils/cx";
import { Table } from "./table";

export interface DataTableColumn<Row> {
  /** Stable id. The sort state names a column by it. */
  key: string;
  /** The heading text. */
  header: string;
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
   * The header row stays at the top of the scroll box, which the caller then owns. DataTable
   * cannot see that box, so the caller must give it `scroll-padding-left` equal to the pinned
   * column's width, or a focused cell can sit under the pinned column (§1.9.8).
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

const PINNED = "sticky left-0 z-1 bg-surface-card group-hover:bg-surface-subtle";

/**
 * Writes `aria-rowcount` and `aria-rowindex` onto the drawn table. react-aria-components filters
 * both out of the props passed to its Table and Row (its filterDOMProps lets through only
 * id, aria-label family, a few global attributes and data-*), and sets them itself only for a
 * virtualized table, so they cannot be passed through; the attributes are set on the elements.
 * Data rows are matched to `rows` by position.
 */
function applyRowAria<Row>(
  box: HTMLElement,
  rows: readonly Row[],
  rowCount: number | undefined,
  rowIndex: ((row: Row) => number) | undefined,
): void {
  const table = box.querySelector("table");
  if (!table) return;
  if (rowCount !== undefined) table.setAttribute("aria-rowcount", String(rowCount));
  if (!rowIndex) return;
  table.querySelector("thead tr")?.setAttribute("aria-rowindex", "1");
  table.querySelectorAll("tbody tr").forEach((tr, index) => {
    const row = rows[index];
    if (row !== undefined) tr.setAttribute("aria-rowindex", String(rowIndex(row)));
  });
}

/** Sets `aria-rowindex` on a drawn row; nothing when `index` is undefined or the row is gone. */
function setRowIndex(tr: HTMLTableRowElement | null, index: number | undefined): void {
  if (tr && index !== undefined) tr.setAttribute("aria-rowindex", String(index));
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
  const ariaBox = useRef<HTMLDivElement>(null);
  const [padding, setPadding] = useState(0);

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

  // react-aria draws rows after this component's layout, so the attributes are written again
  // whenever the box's contents change.
  useLayoutEffect(() => {
    const element = ariaBox.current ?? box.current;
    if (!element || (rowCount === undefined && !rowIndex)) return;
    const apply = () => {
      applyRowAria(element, rows, rowCount, rowIndex);
    };
    apply();
    const mutations = new MutationObserver(apply);
    mutations.observe(element, { childList: true, subtree: true });
    return () => {
      mutations.disconnect();
    };
  }, [rows, rowCount, rowIndex]);

  if (rows.length === 0) return null;

  const sortDescriptor: SortDescriptor | undefined = sort
    ? { column: sort.column, direction: sort.direction }
    : undefined;

  const table = (
    <Table
      aria-label={label}
      sortDescriptor={sortDescriptor}
      onSortChange={(descriptor) => onSortChange?.(nextSort(sort, String(descriptor.column)))}
    >
      <Table.Header
        ref={(thead) => {
          if (rowIndex) setRowIndex(thead?.querySelector("tr") ?? null, 1);
        }}
      >
        {columns.map((column, index) => (
          <Table.Head
            key={column.key}
            id={column.key}
            isRowHeader={index === 0}
            label={column.header}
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
              <Table.Row
                key={id}
                id={id}
                className="h-auto"
                ref={(tr) => {
                  setRowIndex(tr, rowIndex?.(row));
                }}
              >
                <Table.Cell colSpan={columns.length}>{open}</Table.Cell>
              </Table.Row>
            );
          }
          return (
            <Table.Row
              key={id}
              id={id}
              className={cx("group", ROW_HEIGHT[rowHeight])}
              ref={(tr) => {
                setRowIndex(tr, rowIndex?.(row));
              }}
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

  // The caller owns the scroll box with `stickyHeader`, so no padding is set here; `ariaBox` only marks the element for the row attributes.
  if (stickyHeader) {
    return (
      <div ref={ariaBox} className={WRAPPER}>
        {table}
      </div>
    );
  }

  return (
    <div
      ref={box}
      style={padding > 0 ? { scrollPaddingLeft: padding } : undefined}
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
