import { readDecimal, tenTo } from "@/utils/decimalText";
import { isNotSuppliedText, type FigureText } from "./rvCell";

export interface ParallelAxis {
  key: string;
  label: string;
  unit?: string | null;
}
export interface ParallelLine {
  id: string;
  label: string;
  values: Readonly<Partial<Record<string, FigureText>>>;
}
export interface PlottedAxis {
  key: string;
  label: string;
}
export interface PlottedLine {
  id: string;
  label: string;
  segments: { axis: number; t: number }[][];
}

type Decimal = NonNullable<ReturnType<typeof readDecimal>>;

function plotted(value: FigureText | undefined): Decimal | null {
  if (value === undefined || isNotSuppliedText(value)) return null;
  return readDecimal(value as string);
}

const atPlaces = ({ n, places }: Decimal, to: number) => n * tenTo(to - places);

/** Each line's value on the axis as a position in [0,1], or null for a gap. */
function positions(axis: ParallelAxis, lines: readonly ParallelLine[]): (number | null)[] {
  const read = lines.map((line) => plotted(line.values[axis.key]));
  const found = read.filter((d): d is Decimal => d !== null);
  if (found.length === 0) return read.map(() => null);
  const places = Math.max(...found.map((d) => d.places));
  const scaled = found.map((d) => atPlaces(d, places));
  const low = scaled.reduce((a, b) => (b < a ? b : a));
  const high = scaled.reduce((a, b) => (b > a ? b : a));
  const span = Number(high - low);
  return read.map((d) => {
    if (d === null) return null;
    return span === 0 ? 0.5 : Number(atPlaces(d, places) - low) / span;
  });
}

/**
 * t in [0,1]: 0 at the lowest plotted value on that axis, 1 at the highest, 0.5 when equal.
 * This is chart scale only: no end figure, minimum or maximum is drawn.
 */
export function parallelCoordinatesModel(
  axes: readonly ParallelAxis[],
  lines: readonly ParallelLine[],
): { axes: PlottedAxis[]; lines: PlottedLine[] } {
  const columns = axes.map((axis) => ({ axis, t: positions(axis, lines) }));
  const kept = columns.filter((c) => c.t.some((t) => t !== null));
  const plottedLines = lines.map((line, row): PlottedLine => {
    const segments: PlottedLine["segments"] = [];
    let run: { axis: number; t: number }[] = [];
    kept.forEach((column, axis) => {
      const t = column.t[row] ?? null;
      if (t === null) {
        if (run.length > 0) segments.push(run);
        run = [];
      } else {
        run.push({ axis, t });
      }
    });
    if (run.length > 0) segments.push(run);
    return { id: line.id, label: line.label, segments: kept.length < 2 ? [] : segments };
  });
  return {
    axes: kept.map(({ axis }) => ({ key: axis.key, label: axis.label })),
    lines: plottedLines,
  };
}
