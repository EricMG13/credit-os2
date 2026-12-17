// What the Snapshot's chart blocks share: the Figure | Table switch, a plain data table and the
// number rules. A figure is exact decimal text; missing stays missing, never zero.
import { useContext, useState, type ReactNode } from "react";
import { BUTTON, FOCUS_RING, Panel } from "./Panel";
import { TraceButton, TraceContext } from "./TraceButton";

export const parseNum = (text: string | null): number | null => {
  if (text === null || text.trim() === "") return null;
  const value = Number(text.replaceAll(",", ""));
  return Number.isFinite(value) ? value : null;
};

export const fmtNum = (value: number | null, digits = 1): string =>
  value === null ? "–" : value.toLocaleString("en-US", { maximumFractionDigits: digits });

export const CHART_HEIGHT = "h-[240px]";
export const AXIS = { fontSize: 12, fill: "var(--color-text-secondary)" } as const;
export const GRID = "var(--color-border-hairline)";

// Written out in full so Tailwind keeps every --color-category-N in the built stylesheet; a
// template-built name is invisible to its scanner and the tokens are dropped.
const CATEGORIES = [
  "var(--color-category-1)",
  "var(--color-category-2)",
  "var(--color-category-3)",
  "var(--color-category-4)",
  "var(--color-category-5)",
  "var(--color-category-6)",
  "var(--color-category-7)",
  "var(--color-category-8)",
] as const;

export const categoryColor = (index: number, count: number = CATEGORIES.length): string => {
  const span = Math.max(1, Math.min(count, CATEGORIES.length));
  return CATEGORIES[((index % span) + span) % span] ?? CATEGORIES[0];
};

function FigureTableToggle({
  table,
  onChange,
}: {
  table: boolean;
  onChange: (t: boolean) => void;
}) {
  return (
    <div
      role="group"
      aria-label="View"
      className="inline-flex rounded-ds-sm bg-surface-subtle p-0.5 print:hidden"
    >
      {([false, true] as const).map((isTable) => (
        <button
          key={String(isTable)}
          type="button"
          aria-pressed={table === isTable}
          className={`${BUTTON} ${
            table === isTable
              ? "rounded-ds-xs border border-border-hairline bg-surface-card text-text-primary"
              : "border border-transparent text-text-secondary hover:text-text-primary"
          }`}
          onClick={() => {
            onChange(isTable);
          }}
        >
          {isTable ? "Table" : "Figure"}
        </button>
      ))}
    </div>
  );
}

// A panel with the toggle and trace control in its header; `figure` is the chart, `table` the
// same data as a table.
export function ChartPanel({
  title,
  traceId,
  subtitle,
  figure,
  table,
  footer,
}: {
  title: string;
  traceId: string;
  subtitle?: ReactNode;
  figure: ReactNode;
  table: ReactNode;
  footer?: ReactNode;
}) {
  const { mode = "edit" } = useContext(TraceContext);
  const [showTable, setShowTable] = useState(false);
  const reader = mode === "reader";
  return (
    <Panel
      title={title}
      action={
        reader ? undefined : (
          <span className="flex items-center gap-1">
            <FigureTableToggle table={showTable} onChange={setShowTable} />
            <TraceButton traceId={traceId} label={title} />
          </span>
        )
      }
    >
      {subtitle !== undefined && <div className="mb-2 flex items-center gap-2">{subtitle}</div>}
      {!reader && showTable ? table : figure}
      {footer}
    </Panel>
  );
}

// A horizontally scrolling block the keyboard can reach.
export function ScrollRegion({
  label,
  className = "",
  children,
}: {
  label: string;
  className?: string;
  children: ReactNode;
}) {
  const classes = `relative overflow-x-auto print:overflow-visible ${FOCUS_RING} ${className}`;
  return (
    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
    <div className={classes} tabIndex={0} role="region" aria-label={label}>
      {children}
    </div>
  );
}

const TH_BASE = "py-1 text-xs font-medium text-text-secondary";

export function DataTable({
  caption,
  head,
  rows,
}: {
  caption: string;
  head: readonly string[];
  rows: readonly (readonly string[])[];
}) {
  return (
    <ScrollRegion label={caption}>
      <table className="w-full text-sm text-text-primary">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {head.map((h, i) => (
              <th
                key={h}
                scope="col"
                className={`${TH_BASE} ${i === 0 ? "text-left" : "text-right"}`}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={r} className="border-t border-border-hairline">
              {row.map((cell, i) => (
                <td key={i} className={`py-1 tabular-nums ${i === 0 ? "text-left" : "text-right"}`}>
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollRegion>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-4 text-sm text-text-secondary">{children}</p>;
}
