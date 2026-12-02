import type { ReactElement, ReactNode } from "react";
import { ChartTable, type TableRowData } from "@/components/chart/ChartTable";
import { useWidth } from "../coverage/useWidth";
import { ChartWithTable } from "@/components/chart/ChartWithTable";
import {
  parallelCoordinatesModel,
  type ParallelAxis,
  type ParallelLine,
  type PlottedLine,
} from "./parallelCoordinatesModel";
import { figureCellText } from "./rvCell";

export interface ParallelCoordinatesProps {
  title: string;
  axes: readonly ParallelAxis[];
  lines: readonly ParallelLine[];
  selectedId?: string | null;
  /** Controls for the figure card, drawn in its header (the figure's trace button). */
  actions?: ReactNode;
}

const WIDTH = 640; // the width before the figure is measured
const HEIGHT = 280;
const LEFT = 40;
const RIGHT = 40;
const TOP = 24;
const BOTTOM = 56;

const xAt = (axis: number, count: number, width: number) =>
  LEFT + (axis * (width - LEFT - RIGHT)) / (count - 1);
const yAt = (t: number) => TOP + (1 - t) * (HEIGHT - TOP - BOTTOM);

function pathData(line: PlottedLine, count: number, width: number): string {
  return line.segments
    .map((run) => {
      const points = run.map((p) => `${String(xAt(p.axis, count, width))} ${String(yAt(p.t))}`);
      // A run of one point is drawn as a dot: a zero-length stroke with round caps.
      return `M${points.join(" L")}${run.length === 1 ? ` L${points.join("")}` : ""}`;
    })
    .join(" ");
}

function Figure({
  name,
  axes,
  lines,
  selectedId,
  width,
}: {
  width: number;
  name: string;
  axes: { key: string; label: string }[];
  lines: PlottedLine[];
  selectedId: string | null;
}) {
  const drawn = lines.filter((l) => l.segments.length > 0);
  // The selected line is drawn last so it sits on top.
  const ordered = [
    ...drawn.filter((l) => l.id !== selectedId),
    ...drawn.filter((l) => l.id === selectedId),
  ];
  return (
    <svg
      role="img"
      aria-label={name}
      width={width}
      height={HEIGHT}
      viewBox={`0 0 ${String(width)} ${String(HEIGHT)}`}
    >
      {axes.map((axis, i) => (
        <g key={axis.key}>
          <line
            x1={xAt(i, axes.length, width)}
            x2={xAt(i, axes.length, width)}
            y1={TOP}
            y2={HEIGHT - BOTTOM}
            stroke="var(--color-border-hairline)"
          />
          <text
            x={xAt(i, axes.length, width)}
            y={HEIGHT - BOTTOM + 24}
            textAnchor="middle"
            fontSize={13}
            style={{ fill: "var(--color-text-small-strong)" }}
          >
            {axis.label}
          </text>
        </g>
      ))}
      {ordered.map((line) => {
        const selected = line.id === selectedId;
        return (
          <path
            key={line.id}
            data-issuer={line.id}
            d={pathData(line, axes.length, width)}
            fill="none"
            stroke={selected ? "var(--color-chart-1)" : "var(--color-chart-other)"}
            strokeWidth={selected ? 3 : 1.5}
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <title>{line.label}</title>
          </path>
        );
      })}
    </svg>
  );
}

/** Issuers as lines across measures; fewer than three issuers draw the table alone. */
export function ParallelCoordinates({
  title,
  axes,
  lines,
  selectedId = null,
  actions,
}: ParallelCoordinatesProps): ReactElement | null {
  const [widthRef, width] = useWidth<HTMLDivElement>(WIDTH);
  const model = parallelCoordinatesModel(axes, lines);
  const hasPoint = model.lines.some((l) => l.segments.length > 0);
  if (!hasPoint || model.axes.length < 2) return null;

  const keptKeys = new Set(model.axes.map((a) => a.key));
  const kept = axes.filter((a) => keptKeys.has(a.key));
  const head = ["Issuer", ...kept.map((a) => a.label)];
  const rows: TableRowData[] = lines.map((line) => ({
    label: line.label,
    cells: kept.map((a) => figureCellText(line.values[a.key], a.unit)),
    current: line.id === selectedId,
  }));

  if (lines.length < 3)
    return (
      <div className="flex flex-col gap-2">
        {actions && <div className="flex justify-end">{actions}</div>}
        <ChartTable caption={title} head={head} rows={rows} />
      </div>
    );

  const name = `${String(lines.length)} issuers across ${String(kept.length)} measures: ${kept
    .map((a) => a.label)
    .join(", ")}. The table view lists every figure.`;
  return (
    <ChartWithTable
      title={title}
      actions={actions}
      chart={
        <div ref={widthRef} className="min-w-0">
          <Figure
            name={name}
            axes={model.axes}
            lines={model.lines}
            selectedId={selectedId}
            width={width}
          />
        </div>
      }
      table={{ head, rows }}
    />
  );
}
