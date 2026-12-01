import { useState } from "react";
import { displayNumber } from "@/utils/displayNumber";
import { cx } from "@/utils/cx";
import { fitLine, type Fit } from "./coverageMath";
import {
  cellOf,
  dataFields,
  F_NET,
  marketText,
  marketUnit,
  MEASURES,
  threeYear,
  instrumentsOf,
  type Measure,
  type Reply,
  type Row,
} from "./model";

type Point = { key: string; name: string; x: string; y: string; xUnit: string; yUnit: string };

/** A reduced fraction ("9/10", "-3/4", "5") as a position; the exact text is what the fit returned. */
function exactNumber(text: string): number {
  const [top = "0", bottom = "1"] = text.split("/");
  return Number(top) / Number(bottom);
}

const W = 720;
const H = 380;
const PAD = { left: 64, right: 24, top: 20, bottom: 48 };

/** Five evenly spaced axis positions across a range; positions only, never a figure. */
function ticks(lo: number, hi: number): number[] {
  const span = hi - lo || 1;
  return Array.from({ length: 5 }, (_, i) => lo + (span * i) / 4);
}

const tickText = (value: number) => String(Number(value.toFixed(2)));

/** Points with both figures, in the unit most of them are written in (rule 2: no mixed units). */
function pointsOf(data: Reply, rows: readonly Row[], field: string, label: string, measure: Measure) {
  const found = rows.flatMap((row): Point[] => {
    const cell = cellOf(row, field, label);
    const held = threeYear(instrumentsOf(data.market, row.issuer.key));
    const y = held ? marketText(held[measure]) : null;
    if (!cell || cell.value === null || y === null) return [];
    return [
      { key: row.issuer.key, name: row.issuer.name, x: cell.value, y, xUnit: cell.unit, yUnit: marketUnit(measure) },
    ];
  });
  const counts = new Map<string, number>();
  for (const point of found) counts.set(point.xUnit, (counts.get(point.xUnit) ?? 0) + 1);
  const unit = [...counts].sort((a, b) => b[1] - a[1])[0]?.[0];
  return { points: found.filter((point) => point.xUnit === unit), total: found.length };
}

export function ScatterView({ data, rows }: { data: Reply; rows: readonly Row[] }) {
  const fields = dataFields(data).filter((item) => item.kind === "number");
  const [xField, setXField] = useState(fields.find((item) => item.id === F_NET)?.id ?? fields[0]?.id ?? "");
  const [measure, setMeasure] = useState<Measure>("dm");
  const [line, setLine] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const label = fields.find((item) => item.id === xField)?.label ?? "";
  const measureLabel = MEASURES.find((item) => item.id === measure)?.label ?? "";
  const { points, total } = pointsOf(data, rows, xField, label, measure);
  const fit: Fit | null = fitLine(
    points.map(({ key, x, y }) => ({ key, x, y })),
    measure === "yield" ? "percent" : "bps",
  );
  const words = new Map(fit?.distances.map((item) => [item.key, item.words]));
  const xUnit = points[0]?.xUnit ?? "";
  const yUnit = points[0]?.yUnit ?? "";

  const xs = points.map((p) => Number(p.x));
  const ys = points.map((p) => Number(p.y));
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)];
  const [y0, y1] = [Math.min(...ys), Math.max(...ys)];
  const sx = (v: number) => PAD.left + ((v - x0) / (x1 - x0 || 1)) * (W - PAD.left - PAD.right);
  const sy = (v: number) => H - PAD.bottom - ((v - y0) / (y1 - y0 || 1)) * (H - PAD.top - PAD.bottom);
  const describe = (p: Point) =>
    [
      p.name,
      `${label} ${displayNumber(p.x, p.xUnit)}`,
      `${measureLabel} ${displayNumber(p.y, p.yUnit)}`,
      line ? words.get(p.key) : undefined,
    ]
      .filter(Boolean)
      .join(" · ");
  const shown = points.find((p) => p.key === hover);

  return (
    <section aria-label="Scatter" className="cs-cov-card flex flex-col gap-4">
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
                {item.label}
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
            {MEASURES.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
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
        <p className="text-small text-text-secondary">
          {points.length} of {rows.length} issuers have both figures
          {total > points.length ? "; the rest are in another unit" : ""}
        </p>
      </div>
      {points.length === 0 ? (
        <p className="text-text-secondary">No issuer in this group has both figures.</p>
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)_240px] items-start gap-4">
          <svg viewBox={`0 0 ${String(W)} ${String(H)}`} role="img" aria-label={`${label} against ${measureLabel}`} className="w-full">
            {ticks(x0, x1).map((t) => (
              <g key={`x${String(t)}`}>
                <line x1={sx(t)} x2={sx(t)} y1={PAD.top} y2={H - PAD.bottom} className="cs-cov-grid" />
                <text x={sx(t)} y={H - PAD.bottom + 18} textAnchor="middle" className="cs-cov-tick">
                  {tickText(t)}
                </text>
              </g>
            ))}
            {ticks(y0, y1).map((t) => (
              <g key={`y${String(t)}`}>
                <line x1={PAD.left} x2={W - PAD.right} y1={sy(t)} y2={sy(t)} className="cs-cov-grid" />
                <text x={PAD.left - 8} y={sy(t) + 4} textAnchor="end" className="cs-cov-tick">
                  {tickText(t)}
                </text>
              </g>
            ))}
            <text x={(W + PAD.left) / 2} y={H - 6} textAnchor="middle" className="cs-cov-axis">
              {label} ({xUnit || "as written"})
            </text>
            <text x={14} y={H / 2} textAnchor="middle" transform={`rotate(-90 14 ${String(H / 2)})`} className="cs-cov-axis">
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
          <div className="flex flex-col gap-3 text-small" aria-live="polite">
            <p className="min-h-12 font-medium">{shown ? describe(shown) : "Hover a point for its issuer and figures."}</p>
            {line &&
              (fit ? (
                <p className="cs-cov-fit-label">
                  <span className="cs-cov-computed">fitted line, computed</span>
                  <span>
                    {" "}
                    R² {fit.r2 ?? "not defined"} · {fit.count} issuers
                  </span>
                </p>
              ) : (
                <p className="text-text-secondary">
                  No fitted line: it needs five issuers with both figures; this group has {points.length}.
                </p>
              ))}
          </div>
        </div>
      )}
      {points.length > 0 && (
        <details className="text-small">
          <summary className="cursor-pointer text-text-link">Table view</summary>
          <table className="cs-cov-table mt-2">
            <thead>
              <tr>
                <th scope="col">Issuer</th>
                <th scope="col" className="text-right">{label}</th>
                <th scope="col" className="text-right">{measureLabel}</th>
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
        </details>
      )}
    </section>
  );
}
