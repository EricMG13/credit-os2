import { useEffect, useRef, useState, type ReactNode } from "react";
import { Missing } from "@/components/gap/Missing";
import { Withheld } from "@/components/gap/Withheld";
import { GapBadge } from "@/components/status/StatusBadge";

/** A string is drawn as given; null is missing; the two objects are the kit's withheld and gap forms. */
export type TableCell = string | null | { withheld: true } | { gap: true };

export interface TableRowData {
  label: string;
  cells: TableCell[];
  /** Marks the current row without hiding other rows needed for comparison. */
  current?: boolean;
  /** A last cell for one control per row; the column exists only when some row has one. */
  end?: ReactNode;
}

interface ChartTableProps {
  /** The table's name for a screen reader. */
  caption: string;
  /** The first entry heads the row-label column. */
  head: string[];
  rows: TableRowData[];
  /** The end column's heading; required whenever any row has `end`. */
  endHeading?: string;
}

function check({ head, rows, endHeading }: Pick<ChartTableProps, "head" | "rows" | "endHeading">) {
  if (rows.length === 0) throw new Error("a table needs at least one row, but rows is empty");
  if (rows.some((r) => r.end !== undefined) && (endHeading === undefined || endHeading === "")) {
    throw new Error("rows carry an end cell, so endHeading must be given and not empty");
  }
  const blank = rows.find((r) => r.cells.some((c) => c === ""));
  if (blank !== undefined) {
    throw new Error(`row "${blank.label}" has an empty-string cell; a missing figure is null`);
  }
  const bad = rows.find((r) => r.cells.length !== head.length - 1);
  if (bad !== undefined) {
    throw new Error(
      `row "${bad.label}" must have ${String(head.length - 1)} cells, one per column after the label`,
    );
  }
}

const PROSE_HEADING = /^Basis and limitation$/i;
/** A sentence: four or more words with letters among them. A figure, a unit or a period is not one. */
const isSentence = (cell: TableCell) =>
  typeof cell === "string" && /\p{L}/u.test(cell) && cell.trim().split(/\s+/u).length >= 4;

/** A cell that opens with a number, after any sign, bracket or currency mark: a figure. */
const isFigure = (cell: TableCell) => typeof cell === "string" && /^[\s(+\-−–$€£¥]*\d/u.test(cell);

/**
 * The columns of sentences, by position in `head`: the one headed "Basis and limitation", and any
 * column where a row writes a sentence and none writes a figure. They wrap and read from the left;
 * a column that holds figures stays right-aligned, whatever words one of its cells carries.
 */
function proseColumns(head: readonly string[], rows: readonly TableRowData[]) {
  return new Set(
    head.flatMap((heading, index) => {
      if (index === 0) return [];
      const cells = rows.map((row) => row.cells[index - 1] ?? null);
      return PROSE_HEADING.test(heading) || (cells.some(isSentence) && !cells.some(isFigure))
        ? [index]
        : [];
    }),
  );
}

function headAlign(index: number, prose: ReadonlySet<number>) {
  if (index === 0) return "sticky left-0 bg-surface-card text-left";
  return prose.has(index) ? "text-left" : "text-right";
}

function Cell({ cell }: { cell: TableCell }) {
  if (cell === null) return <Missing />;
  if (typeof cell === "string") return <>{cell}</>;
  if ("withheld" in cell) {
    return (
      <div className="flex justify-end">
        <Withheld />
      </div>
    );
  }
  if ("gap" in cell) {
    return (
      <div className="flex justify-end">
        <GapBadge />
      </div>
    );
  }
  throw new Error(`unknown cell shape: ${JSON.stringify(cell)}`);
}

/** Adds a visual cue at the right edge without covering the sticky labels at the left. */
export function ScrollableTable({
  children,
  showScrollCue = false,
  className = "",
  "data-statement-surface": statementSurface,
}: {
  children: ReactNode;
  showScrollCue?: boolean;
  className?: string;
  "data-statement-surface"?: boolean;
}) {
  const wrapper = useRef<HTMLDivElement>(null);
  const edge = useRef<HTMLDivElement>(null);
  const [scrollable, setScrollable] = useState(false);
  useEffect(() => {
    const node = wrapper.current;
    const fade = edge.current;
    if (!node || !fade) return;
    const update = () => {
      const { scrollWidth, clientWidth, scrollLeft } = node;
      const overflow = scrollWidth - clientWidth;
      const atRightEdge = overflow <= 1 || scrollLeft >= overflow - 1;
      // Update the decorative edge before the next paint, including under reduced motion.
      if (fade.hidden !== atRightEdge) fade.hidden = atRightEdge;
      if (showScrollCue) setScrollable(overflow > 1);
    };
    const frame = requestAnimationFrame(update);
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
    observer?.observe(node);
    if (node.firstElementChild) observer?.observe(node.firstElementChild);
    node.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
      node.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, [showScrollCue]);
  return (
    <>
      {showScrollCue && scrollable ? (
        <p className="text-small text-text-tertiary">Scroll horizontally to see every column.</p>
      ) : null}
      <div className="relative min-w-0">
        <div
          ref={wrapper}
          data-statement-surface={statementSurface || undefined}
          className={`relative overflow-x-auto ${className}`}
        >
          {children}
        </div>
        <div
          ref={edge}
          aria-hidden="true"
          hidden
          className={`pointer-events-none absolute ${statementSurface ? "inset-y-px right-px" : "inset-y-0 right-0"} z-10 w-6 rounded-r-xl bg-gradient-to-l from-surface-card/90 to-transparent print:hidden`}
        />
      </div>
    </>
  );
}

/** The Table side every chart kind shares: the same data as the chart, one row per series or part. */
export function ChartTable({ caption, head, rows, endHeading }: ChartTableProps) {
  check({ head, rows, endHeading });
  const hasEnd = rows.some((r) => r.end !== undefined);
  const prose = proseColumns(head, rows);
  return (
    <ScrollableTable showScrollCue className="[&_a]:scroll-mx-7 [&_button]:scroll-mx-7">
      <table className="w-full border-collapse text-body">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b-2 border-border-hairline">
            {head.map((h, i) => (
              <th
                key={i}
                scope="col"
                className={`px-3 py-2 font-medium whitespace-nowrap text-text-tertiary ${headAlign(i, prose)}`}
              >
                {h}
              </th>
            ))}
            {hasEnd ? (
              <th scope="col" className="w-11 px-2 py-2 font-medium text-text-tertiary">
                <span className="sr-only">{endHeading}</span>
              </th>
            ) : null}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr
              key={r}
              data-trace-item={row.end ? true : undefined}
              aria-current={row.current || undefined}
              className={`group/trace relative border-b border-border-hairline ${row.current ? "bg-surface-selected" : ""}`}
            >
              <th
                scope="row"
                className={`sticky left-0 px-3 py-2 text-left font-medium ${row.current ? "bg-surface-selected" : "bg-surface-card"}`}
              >
                {row.label}
              </th>
              {row.cells.map((cell, i) => (
                <td
                  key={i}
                  className={`px-3 py-2 ${prose.has(i + 1) ? "text-left tabular-nums whitespace-normal" : "text-right tabular-nums whitespace-nowrap"}`}
                >
                  <Cell cell={cell} />
                </td>
              ))}
              {hasEnd ? <td className="w-11 px-2 py-2">{row.end}</td> : null}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollableTable>
  );
}
