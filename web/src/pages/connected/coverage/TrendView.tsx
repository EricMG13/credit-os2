import { useState } from "react";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { periodKinds } from "@/utils/periodKinds";
import type { PanelDepth } from "../coverageBento/layoutModel";
import { figureTrace } from "./figureTrace";
import { FigureSources } from "./FigureSources";
import { fieldUnits, trend, type Fact } from "../coverageData";
import { dec } from "./coverageMath";
import { scrollClear } from "./scrollClear";
import { dataFields, F_NET, fieldNames, type Reply, type Row } from "./model";

/** Drawn at 1:1 inside a 300px card, so chart text keeps the size the page sets. */
const W = 252;
const H = 120;
const PAD = { left: 10, right: 10, top: 22, bottom: 38 };

/** Room under the baseline for an end label drawn below its dot, clear of the period labels at H - 6. */
const BELOW = 16;
const ABOVE = -8;

const draw = (fact: Fact | null, unit: string) =>
  fact === null || fact.gap || dec(fact.text) === null
    ? "–"
    : displayNumber(fact.text, unit, "inline");

/** The period's kind, or null where its label states none: a line is never drawn across a change of kind (C-O4r). */
const kindOf = (period: string | null) => periodKinds([{ label: period ?? "" }])[0] ?? null;

/** Runs of consecutive points of one period kind; a point of no kind stands alone. */
function runsOf<T extends { fact: Fact }>(have: readonly T[]): T[][] {
  const runs: T[][] = [];
  let kind: string | null = null;
  for (const item of have) {
    const own = kindOf(item.fact.period);
    const last = runs[runs.length - 1];
    if (last && own !== null && own === kind) last.push(item);
    else runs.push([item]);
    kind = own;
  }
  return runs;
}

/** Small multiples: one measure over each issuer's reported periods, every panel on one scale. */
export function TrendView({
  data,
  rows,
  depth = "compact",
}: {
  data: Reply;
  rows: readonly Row[];
  depth?: PanelDepth;
}) {
  const fields = dataFields(data).filter((item) => item.kind === "number");
  const [field, setField] = useState(
    fields.find((item) => item.id === F_NET)?.id ?? fields[0]?.id ?? "",
  );
  const [pick, setPick] = useState<string | null>(null);
  const issuers = rows.map((row) => row.issuer);
  const units = fieldUnits(data, issuers, field);
  const unit = pick !== null && units.includes(pick) ? pick : (units[0] ?? "");
  const drawn = trend(data, issuers, field, unit);
  const values = drawn.series.flatMap((item) =>
    item.points.flatMap((fact) => (fact && fact.at !== null && !fact.gap ? [fact.at] : [])),
  );
  const [lo, hi] = [Math.min(...values), Math.max(...values)];
  const y = (value: number) =>
    H - PAD.bottom - ((value - lo) / (hi - lo || 1)) * (H - PAD.top - PAD.bottom);
  const x = (index: number) =>
    PAD.left +
    (drawn.periods.length < 2 ? 0.5 : index / (drawn.periods.length - 1)) *
      (W - PAD.left - PAD.right);
  const names = fieldNames(data);
  const label = names.get(field) ?? "";
  const plotted = drawn.series.flatMap((item) =>
    item.points.flatMap((fact) => (fact && fact.at !== null && !fact.gap ? [fact] : [])),
  );
  const trace = figureTrace("Trend", plotted, [], {
    names: { field: (id) => names.get(id) ?? id },
  });

  const tableBox = (
    <div
      className="cs-cov-table-wrap mt-2"
      role="region"
      aria-label="Trend table"
      // The box scrolls sideways: it is named and reachable from the keyboard (DESIGN.md render check).
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      onFocus={scrollClear}
    >
      <table className="cs-cov-table">
        <thead>
          <tr>
            <th scope="col">Issuer</th>
            {drawn.periods.map((period) => (
              <th key={period} scope="col" className="text-right">
                {periodLabel(period)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {drawn.series.map((item) => (
            <tr key={item.run.key}>
              <th scope="row">{item.name}</th>
              {item.points.map((fact, index) => (
                <td key={drawn.periods[index]} className="text-right tabular-nums">
                  {draw(fact, unit)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-4">
        <label className="cs-cov-field">
          <span>Measure</span>
          <select
            value={field}
            onChange={(event) => {
              setField(event.target.value);
              setPick(null);
            }}
          >
            {fields.map((item) => (
              <option key={item.id} value={item.id}>
                {names.get(item.id) ?? item.label}
              </option>
            ))}
          </select>
        </label>
        {units.length > 1 && (
          <label className="cs-cov-field">
            <span>Unit</span>
            <select
              value={unit}
              onChange={(event) => {
                setPick(event.target.value);
              }}
            >
              {units.map((item) => (
                <option key={item} value={item}>
                  {item || "no unit stated"}
                </option>
              ))}
            </select>
          </label>
        )}
        {!drawn.ordered && (
          <p className="text-small text-text-small-strong">
            These periods could not be put in time order; they are drawn as written, with no
            connecting line.
          </p>
        )}
        {plotted.length > 0 && <FigureSources trace={trace} />}
      </div>
      {drawn.series.length === 0 ? (
        <p className="text-text-small-strong">
          No issuer in this group states {label} for a period.
        </p>
      ) : (
        <ul className="cs-cov-multiples">
          {drawn.series.map((item) => {
            const have = item.points.flatMap((fact, index) =>
              fact && fact.at !== null && !fact.gap ? [{ fact, index }] : [],
            );
            const first = have[0];
            const last = have[have.length - 1];
            // One name for the card's figures, whether drawn as text or as a chart.
            const summary = `${item.name}, ${label}, ${have.map(({ fact }) => `${periodLabel(fact.period ?? "")} ${draw(fact, unit)}`).join(", ")}`;
            return (
              <li
                key={item.run.key}
                className="flex flex-col gap-1 rounded-lg border border-border-hairline p-3"
              >
                <a
                  href={`/report/${encodeURIComponent(item.run.folder)}`}
                  title={item.name}
                  className="inline-flex min-h-8 items-center font-medium text-text-link hover:underline"
                >
                  <span className="block min-w-0 truncate">{item.name}</span>
                </a>
                {have.length === 0 ? (
                  <p className="text-small text-text-small-strong">
                    No single figure for any period.
                  </p>
                ) : have.length < 3 ? (
                  // R16-36 / DESIGN.md: fewer than three marks is a figure, not a chart. Compact period and figure, none clipped;
                  // the figures keep the one accessible name the chart gives.
                  <div role="img" aria-label={summary}>
                    <dl className="m-0 flex flex-col gap-1 text-small">
                      {have.map(({ fact }) => (
                        <div key={fact.line} className="flex items-baseline justify-between gap-3">
                          <dt className="text-text-small-strong">
                            {periodLabel(fact.period ?? "")}
                          </dt>
                          <dd className="m-0 font-medium tabular-nums">{draw(fact, unit)}</dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                ) : (
                  <svg
                    width={W}
                    height={H}
                    viewBox={`0 0 ${String(W)} ${String(H)}`}
                    role="img"
                    aria-label={summary}
                  >
                    <line
                      x1={PAD.left}
                      x2={W - PAD.right}
                      y1={H - PAD.bottom}
                      y2={H - PAD.bottom}
                      className="cs-cov-grid"
                    />
                    {drawn.ordered &&
                      runsOf(have)
                        .filter((run) => run.length > 1)
                        .map((run) => (
                          <polyline
                            key={run[0]?.fact.period}
                            className="cs-cov-trend"
                            points={run
                              .map(
                                ({ fact, index }) =>
                                  `${String(x(index))},${String(y(fact.at ?? 0))}`,
                              )
                              .join(" ")}
                          />
                        ))}
                    {have.map(({ fact, index }) => (
                      <circle
                        key={fact.line}
                        cx={x(index)}
                        cy={y(fact.at ?? 0)}
                        r={3.5}
                        className="cs-cov-dot"
                      />
                    ))}
                    {[first, last].map((end, at) => {
                      if (!end || (at !== 0 && end === first)) return null;
                      // Away from the segment it ends: below when its neighbour is higher, else above.
                      const near = have[at === 0 ? 1 : have.length - 2];
                      const below = (near?.fact.at ?? 0) > (end.fact.at ?? 0);
                      return (
                        <text
                          key={at}
                          x={x(end.index)}
                          y={y(end.fact.at ?? 0) + (below ? BELOW : ABOVE)}
                          textAnchor={at === 0 ? "start" : "end"}
                          className="cs-cov-tick cs-cov-tick-end"
                        >
                          {draw(end.fact, unit)}
                        </text>
                      );
                    })}
                    {first && (
                      <text x={x(first.index)} y={H - 6} textAnchor="start" className="cs-cov-tick">
                        {periodLabel(first.fact.period ?? "")}
                      </text>
                    )}
                    {last && last !== first && (
                      <text x={x(last.index)} y={H - 6} textAnchor="end" className="cs-cov-tick">
                        {periodLabel(last.fact.period ?? "")}
                      </text>
                    )}
                  </svg>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {drawn.series.length > 0 &&
        (depth === "detailed" ? (
          tableBox
        ) : (
          <details className="text-small">
            <summary className="inline-flex min-h-8 cursor-pointer items-center text-text-link">
              Table view
            </summary>
            {tableBox}
          </details>
        ))}
    </div>
  );
}
