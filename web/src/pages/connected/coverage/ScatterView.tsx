import { useState } from "react";
import { ParallelCoordinates } from "../coverageBento/ParallelCoordinates";
import type { ParallelAxis, ParallelLine } from "../coverageBento/parallelCoordinatesModel";
import type { PanelDepth } from "../coverageBento/layoutModel";
import type { Fact } from "../coverageData";
import { figureTrace } from "./figureTrace";
import { FigureSources } from "./FigureSources";
import { displayNumber } from "@/utils/displayNumber";
import { decimalText, readDecimal } from "@/utils/decimalText";
import { cx } from "@/utils/cx";
import { groupStats } from "./cohort";
import { deskState, readTimeText } from "./rvReply";
import { scrollClear } from "./scrollClear";
import { useWidth } from "./useWidth";
import { compare, fitLine, type Dec, type Fit } from "./coverageMath";
import {
  allColumns,
  cellOf,
  columnStats,
  dataFields,
  F_COVER,
  F_GROSS,
  F_NET,
  F_SECURED,
  fieldNames,
  marketText,
  marketUnit,
  MEASURES,
  rvBookHasSpread,
  threeYear,
  instrumentsOf,
  type Measure,
  type Reply,
  type Row,
} from "./model";

type Instrument = ReturnType<typeof instrumentsOf>[number];
type Point = {
  key: string;
  name: string;
  x: string;
  y: string;
  xUnit: string;
  yUnit: string;
  fact: Fact;
  held: Instrument;
};

const PARALLEL_COLUMNS = [
  { id: `fact:${F_NET}`, label: "Net lev" },
  { id: `fact:${F_GROSS}`, label: "Total lev" },
  { id: `fact:${F_SECURED}`, label: "Secured lev" },
  { id: `fact:${F_COVER}`, label: "Int cover" },
] as const;

/**
 * The parallel-coordinates figure's lines (S6-Q16): written figures only. A fact value is drawn where its row
 * is a member of that column's cohort (one unit, R16-8); 3Y DM is the row's 3 to 5 year instrument's DM.
 * Also the facts and instruments plotted, for the figure's trace.
 */
function parallelOf(data: Reply, rows: readonly Row[]) {
  const columns = allColumns(data);
  const columnsDrawn = PARALLEL_COLUMNS.flatMap((item) => {
    const column = columns.find((candidate) => candidate.id === item.id);
    const stats = column ? columnStats(rows, column) : null;
    return column && stats
      ? [{ item, column, stats, members: new Set(stats.members.map((member) => member.issuer)) }]
      : [];
  });
  const facts: Fact[] = [];
  const instruments: Instrument[] = [];
  const axes: ParallelAxis[] = columnsDrawn.map(({ item, stats }) => ({
    key: item.id,
    label: item.label,
    unit: stats.unit,
  }));
  axes.push({ key: "mkt:dm", label: "3Y DM", unit: marketUnit("dm") });
  const lines: ParallelLine[] = rows.map((row) => {
    const values: Record<string, string | null> = {};
    for (const { item, column, members } of columnsDrawn) {
      const cell = members.has(row.issuer.key)
        ? cellOf(row, column.field ?? "", column.fieldLabel ?? "")
        : null;
      values[item.id] = cell?.value ?? null;
      if (cell?.value != null) facts.push(cell.fact);
    }
    const held = threeYear(instrumentsOf(data.market, row.issuer.key));
    const value = held ? marketText(held.dm, "dm") : null;
    values["mkt:dm"] = value;
    if (held && value !== null) instruments.push(held);
    return { id: row.issuer.key, label: row.issuer.name, values };
  });
  return { axes, lines, facts, instruments };
}

/** A reduced fraction ("9/10", "-3/4", "5") as a position; the exact text is what the fit returned. */
function exactNumber(text: string): number {
  const [top = "0", bottom = "1"] = text.split("/");
  return Number(top) / Number(bottom);
}

/** R² is drawn to two places always ("0.00", "0.50"); the fit returns it without trailing zeros (L4). */
const twoPlaces = (value: Dec) => {
  const [whole = "0", fraction = ""] = value.split(".");
  return `${whole}.${fraction.padEnd(2, "0")}`;
};

/** A scatter needs this many plotted points; fewer are drawn as a table of the figures (DESIGN.md). */
const FEWEST = 3;
const NEEDS = "three";
const W0 = 720;
const H = 380;
const PAD = { left: 64, right: 24, top: 20, bottom: 48 };

/**
 * Five evenly spaced axis values from `lo` to `hi`, as exact decimals (L4): a quarter of the span is
 * two places finer than the figures, so no tick is rounded on the way to its label.
 */
function ticks(lo: Dec, hi: Dec): Dec[] {
  const [a, b] = [readDecimal(lo), readDecimal(hi)];
  if (!a || !b) return [];
  const places = Math.max(a.places, b.places);
  const at = (read: { n: bigint; places: number }) => read.n * 10n ** BigInt(places - read.places);
  const [from, span] = [at(a), at(b) - at(a)];
  return Array.from({ length: 5 }, (_, i) =>
    decimalText((from * 4n + span * BigInt(i)) * 25n, places + 2),
  );
}

/** Width of one tick-label character and the least gap between neighbouring labels, in svg px. */
const TICK_CHAR_PX = 7;
const TICK_GAP_PX = 8;

/**
 * The x tick labels to draw: all of them when the widest fits in a quarter of the plot with a gap,
 * else the first, middle and last. Gridlines are drawn for every tick; only labels are dropped.
 */
export function shownTickLabels(labels: readonly string[], plotWidth: number): readonly boolean[] {
  const widest = Math.max(0, ...labels.map((label) => label.length));
  const fits = plotWidth / Math.max(1, labels.length - 1) >= widest * TICK_CHAR_PX + TICK_GAP_PX;
  return labels.map((_, at) => fits || at % 2 === 0);
}

/**
 * Points with both figures, in the one unit rule 2 chooses (`groupStats`: the most common, a tie going
 * to the first in group order, which the grid's sort never changes).
 */
function pointsOf(
  data: Reply,
  rows: readonly Row[],
  field: string,
  label: string,
  measure: Measure,
) {
  const found = rows.flatMap((row): Point[] => {
    const cell = cellOf(row, field, label);
    const held = threeYear(instrumentsOf(data.market, row.issuer.key));
    const y = held ? marketText(held[measure], measure) : null;
    if (!cell || cell.value === null || y === null || !held) return [];
    return [
      {
        key: row.issuer.key,
        name: row.issuer.name,
        x: cell.value,
        y,
        xUnit: cell.unit,
        yUnit: marketUnit(measure),
        fact: cell.fact,
        held,
      },
    ];
  });
  const cohort = groupStats(
    found.map((item) => ({ issuer: item.key, value: item.x, unit: item.xUnit, heading: label })),
  );
  const members = new Set(cohort.members.map((item) => item.issuer));
  return { points: found.filter((point) => members.has(point.key)), total: found.length };
}

/** The smallest and largest of exact decimals. */
const extent = (values: readonly Dec[]): [Dec, Dec] => {
  const [first = "0", ...rest] = values;
  return rest.reduce<[Dec, Dec]>(
    ([lo, hi], value) => [compare(value, lo) < 0 ? value : lo, compare(value, hi) > 0 ? value : hi],
    [first, first],
  );
};

const LAST_GOOD = "RV book · last good read";

export function ScatterView({
  data,
  rows,
  depth = "compact",
  selected = null,
}: {
  data: Reply;
  rows: readonly Row[];
  depth?: PanelDepth;
  selected?: string | null;
}) {
  const fields = dataFields(data).filter((item) => item.kind === "number");
  const [xField, setXField] = useState(
    fields.find((item) => item.id === F_NET)?.id ?? fields[0]?.id ?? "",
  );
  const [measure, setMeasure] = useState<Measure>("dm");
  const [line, setLine] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const [plotRef, W] = useWidth<HTMLDivElement>(W0);
  const names = fieldNames(data);
  const label = names.get(xField) ?? "";
  const rawLabel = fields.find((item) => item.id === xField)?.label ?? "";
  const measureLabel = MEASURES.find((item) => item.id === measure)?.label ?? "";
  const { points, total } = pointsOf(data, rows, xField, rawLabel, measure);
  const fit: Fit | null = fitLine(
    points.map(({ key, x, y }) => ({ key, x, y })),
    measure === "yield" ? "percent" : "bps",
  );
  const desk = deskState(data);
  const readAt = desk.kind === "read" ? readTimeText(desk.readAt, new Date()) : null;
  // C3-Q6: under a stale file a figure carries one caption, not a mark beside a value.
  const lastGood = desk.kind === "read" && desk.stale;
  const trace = figureTrace(
    "Scatter against DM",
    points.map((p) => p.fact),
    points.map((p) => p.held),
    {
      measure,
      readAt,
      names: { field: (id) => names.get(id) ?? id },
    },
  );
  const parallel = depth === "detailed" ? parallelOf(data, rows) : null;
  const words = new Map(fit?.distances.map((item) => [item.key, item.words]));
  const xUnit = points[0]?.xUnit ?? "";
  const yUnit = points[0]?.yUnit ?? "";

  const [xLo, xHi] = extent(points.map((p) => p.x));
  const [yLo, yHi] = extent(points.map((p) => p.y));
  const [x0, x1, y0, y1] = [Number(xLo), Number(xHi), Number(yLo), Number(yHi)];
  const sx = (v: number) => PAD.left + ((v - x0) / (x1 - x0 || 1)) * (W - PAD.left - PAD.right);
  const sy = (v: number) =>
    H - PAD.bottom - ((v - y0) / (y1 - y0 || 1)) * (H - PAD.top - PAD.bottom);
  const xTicks = ticks(xLo, xHi);
  const showX = shownTickLabels(
    xTicks.map((t) => displayNumber(t, xUnit)),
    W - PAD.left - PAD.right,
  );
  const describe = (p: Point) =>
    [
      p.name,
      `${label} ${displayNumber(p.x, p.xUnit)}`,
      `${measureLabel} ${displayNumber(p.y, p.yUnit)}`,
      line && words.has(p.key) ? `${words.get(p.key) ?? ""}, computed` : undefined,
    ]
      .filter(Boolean)
      .join(" · ");
  const shown = points.find((p) => p.key === hover);
  // R16-22: under three plotted points the figures are the display; a plot of one or two dots says nothing.
  const few = points.length > 0 && points.length < FEWEST;

  const table = (
    <div
      className="cs-cov-table-wrap mt-2"
      role="region"
      aria-label="Scatter table"
      // The box scrolls sideways: it is named and reachable from the keyboard (DESIGN.md render check).
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      onFocus={scrollClear}
    >
      <table className="cs-cov-table">
        <thead>
          <tr>
            <th scope="col">Issuer</th>
            <th scope="col" className="text-right">
              {label}
            </th>
            <th scope="col" className="text-right">
              {measureLabel}
            </th>
            {line && fit && <th scope="col">Against the line (computed)</th>}
          </tr>
        </thead>
        <tbody>
          {points.map((p) => (
            <tr key={p.key}>
              <th scope="row">{p.name}</th>
              <td className="text-right tabular-nums">{displayNumber(p.x, p.xUnit, "table")}</td>
              <td className="text-right tabular-nums">{displayNumber(p.y, p.yUnit, "table")}</td>
              {line && fit && <td>{words.get(p.key)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  return (
    <div className="@container flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-4">
        <label className="cs-cov-field">
          <span>Across</span>
          <select
            value={xField}
            onChange={(event) => {
              setXField(event.target.value);
            }}
          >
            {fields.map((item) => (
              <option key={item.id} value={item.id}>
                {names.get(item.id) ?? item.label}
              </option>
            ))}
          </select>
        </label>
        <label className="cs-cov-field">
          <span>Up</span>
          <select
            value={measure}
            onChange={(event) => {
              setMeasure(event.target.value as Measure);
            }}
          >
            {MEASURES.filter((item) => item.id !== "spread" || rvBookHasSpread(data.market)).map(
              (item) => (
                <option key={item.id} value={item.id}>
                  {item.label}
                </option>
              ),
            )}
          </select>
        </label>
        {points.length >= FEWEST && (
          <label className="flex min-h-8 items-center gap-2 text-small">
            <input
              type="checkbox"
              checked={line}
              onChange={(event) => {
                setLine(event.target.checked);
              }}
            />
            Fitted line
          </label>
        )}
        <p className="text-small text-text-small-strong">
          {few && total === rows.length
            ? `${String(total)} ${total === 1 ? "issuer has" : "issuers have"} both figures`
            : `${String(total)} of ${String(rows.length)} ${total === 1 ? "issuers has" : "issuers have"} both figures`}
          {total > points.length
            ? `; ${String(points.length)} plotted, ${String(total - points.length)} in another unit`
            : ""}
          {rows.length > total ? `; ${String(rows.length - total)} missing a figure` : ""}
          {few ? `; a scatter needs ${NEEDS}` : ""}
        </p>
        {points.length > 0 && lastGood && (
          <p className="text-small text-text-small-strong">{LAST_GOOD}</p>
        )}
        {points.length > 0 && <FigureSources trace={trace} />}
      </div>
      {points.length === 0 ? (
        <p className="text-text-small-strong">No issuer in this group has both figures.</p>
      ) : few ? (
        table
      ) : (
        <div className="grid grid-cols-1 items-start gap-4 @[640px]:grid-cols-[minmax(0,1fr)_240px]">
          <div ref={plotRef} className="min-w-0">
            <svg
              width={W}
              height={H}
              viewBox={`0 0 ${String(W)} ${String(H)}`}
              role="img"
              aria-label={`${label} against ${measureLabel}`}
            >
              {xTicks.map((t, at) => (
                <g key={`x${String(at)}`}>
                  <line
                    x1={sx(Number(t))}
                    x2={sx(Number(t))}
                    y1={PAD.top}
                    y2={H - PAD.bottom}
                    className="cs-cov-grid"
                  />
                  {showX[at] ? (
                    <text
                      x={sx(Number(t))}
                      y={H - PAD.bottom + 18}
                      textAnchor="middle"
                      className="cs-cov-tick"
                    >
                      {displayNumber(t, xUnit)}
                    </text>
                  ) : null}
                </g>
              ))}
              {ticks(yLo, yHi).map((t, at) => (
                <g key={`y${String(at)}`}>
                  <line
                    x1={PAD.left}
                    x2={W - PAD.right}
                    y1={sy(Number(t))}
                    y2={sy(Number(t))}
                    className="cs-cov-grid"
                  />
                  <text
                    x={PAD.left - 8}
                    y={sy(Number(t)) + 4}
                    textAnchor="end"
                    className="cs-cov-tick"
                  >
                    {displayNumber(t, yUnit)}
                  </text>
                </g>
              ))}
              <text x={(W + PAD.left) / 2} y={H - 6} textAnchor="middle" className="cs-cov-axis">
                {label} ({xUnit || "as written"})
              </text>
              <text x={4} y={10} textAnchor="start" className="cs-cov-axis">
                {measureLabel} ({yUnit})
              </text>
              {line && fit && (
                <line
                  x1={sx(x0)}
                  x2={sx(x1)}
                  y1={sy(exactNumber(fit.slopeExact) * x0 + exactNumber(fit.interceptExact))}
                  y2={sy(exactNumber(fit.slopeExact) * x1 + exactNumber(fit.interceptExact))}
                  className="cs-cov-fit"
                />
              )}
              {points.map((p) => (
                <circle
                  key={p.key}
                  cx={sx(Number(p.x))}
                  cy={sy(Number(p.y))}
                  r={hover === p.key ? 7 : 5}
                  tabIndex={0}
                  aria-label={describe(p)}
                  className={cx("cs-cov-dot", hover !== null && hover !== p.key && "opacity-40")}
                  onMouseEnter={() => {
                    setHover(p.key);
                  }}
                  onMouseLeave={() => {
                    setHover(null);
                  }}
                  onFocus={() => {
                    setHover(p.key);
                  }}
                  onBlur={() => {
                    setHover(null);
                  }}
                >
                  <title>{describe(p)}</title>
                </circle>
              ))}
            </svg>
          </div>
          <div className="flex flex-col gap-3 text-small" aria-live="polite">
            <p className="min-h-12 font-medium">
              {shown ? describe(shown) : "Hover a point for its issuer and figures."}
            </p>
            {line &&
              (fit ? (
                <p className="cs-cov-fit-label">
                  <span className="cs-cov-computed">fitted line, computed</span>
                  <span>
                    {" "}
                    R² {fit.r2 === null ? "not defined" : twoPlaces(fit.r2)} · {fit.count} issuers
                  </span>
                </p>
              ) : (
                <p className="text-text-small-strong">
                  No fitted line: it needs five issuers with both figures; this group has{" "}
                  {points.length}.
                </p>
              ))}
          </div>
        </div>
      )}
      {points.length >= FEWEST && (
        <details className="text-small">
          <summary className="inline-flex min-h-8 cursor-pointer items-center text-text-link">
            Table view
          </summary>
          {table}
        </details>
      )}
      {parallel && (
        <ParallelCoordinates
          title="Measures side by side"
          axes={parallel.axes}
          lines={parallel.lines}
          selectedId={selected}
          actions={
            <>
              {lastGood && parallel.instruments.length > 0 && (
                <span className="text-small text-text-small-strong">{LAST_GOOD}</span>
              )}
              <FigureSources
                trace={figureTrace("Measures side by side", parallel.facts, parallel.instruments, {
                  readAt,
                  names: { field: (id) => names.get(id) ?? id },
                })}
              />
            </>
          }
        />
      )}
    </div>
  );
}
