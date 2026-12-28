import { useState } from "react";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace } from "@/pages/library/parts/TraceParts";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { parsePeriod } from "@/utils/periodOrder";
import { pathwayName } from "../../api";
import { containsReference, type HistoryPoint, type PublishedChanges } from "../../publishedReport";
import { Sparkline } from "../../visuals/signal/Sparkline";
import { Tile } from "../overview/Tile";
import { scrollRegion } from "../overview/useFrameWidth";

type Pack = NonNullable<PublishedChanges["pack"]>;
type HistoryRow = NonNullable<Pack["run_history"]>[number];
type Limitations = NonNullable<Pack["limitations_history"]>[number]["items"];

function fields(run: HistoryRow, point?: HistoryPoint) {
  return [
    { label: "As of", value: run.as_of },
    { label: "Pathway", value: pathwayName(run.pathway) },
    { label: "Run", value: run.run },
    ...(point?.value != null ? [{ label: "Written value", value: point.value }] : []),
    ...(point?.unit ? [{ label: "Reporting unit", value: point.unit }] : []),
    ...(point?.period ? [{ label: "Written period", value: point.period }] : []),
  ];
}

function sourceLabel(source: HistoryPoint["source"]) {
  return source?.module && source.sha256 ? [`${source.module} · ${source.sha256}`] : [];
}

function observationTrace(
  heading: string,
  run: HistoryRow,
  point: HistoryPoint | undefined,
  limitations: Limitations,
) {
  const basis = point?.definition_written ?? point?.definition;
  return localTrace(heading, {
    recorded: fields(run, point),
    gaps: point?.reason && point.value === null ? [point.reason] : [],
    limitations: limitations.map(({ text }) => text),
    basis: basis ? [basis] : [],
    references: [
      ...sourceLabel(point?.source),
      ...limitations.flatMap(({ source }) => sourceLabel(source)),
    ],
  });
}

function unresolvedDefinition(text: string) {
  return (
    containsReference(text) || /\b(?:identical|same)\s+(?:definition|measure|basis)\b/iu.test(text)
  );
}

/** An unbroken scale needs a shared unit, resolved basis, and pathway. A missing run breaks the line. */
function plot(points: HistoryPoint[]) {
  const stated = points.filter(({ value }) => value !== null);
  const first = stated[0];
  if (!first || stated.length < 2) return {};
  const period = first.period && parsePeriod(first.period);
  if (!period || !period.end) return { qualified: true };
  if (
    !stated.every((point) => {
      const candidate = point.period && parsePeriod(point.period);
      return (
        candidate &&
        candidate.periodClass === period.periodClass &&
        candidate.span === period.span &&
        candidate.priorYtd === period.priorYtd &&
        point.label &&
        point.label === first.label &&
        point.definition &&
        point.definition === first.definition &&
        (point.definition_resolved || !unresolvedDefinition(point.definition)) &&
        point.unit &&
        point.unit === first.unit &&
        point.pathway === first.pathway &&
        /^-?\d+(?:\.\d+)?$/.test(point.value ?? "") &&
        Number.isFinite(Number(point.value))
      );
    })
  )
    return { qualified: true };
  return { values: points.map(({ value }) => value) };
}

const CELL = "px-3 py-2";

export function RunTrajectory({ pack, evidenceHref }: { pack: Pack; evidenceHref?: string }) {
  const {
    run_history: runs = [],
    measure_series: series = [],
    limitations_history: limits = [],
  } = pack;
  const [selected, setSelected] = useState("");
  const metric =
    series.find(({ key }) => key === selected) ??
    series.find(({ points }) => points.some(({ value }) => value !== null)) ??
    series[0];
  // The publisher binds the point and limitation registers to the same ordered run identities.
  const points = metric?.points ?? [];
  const chart = plot(points);
  const overflow = pack.overflow_count ?? 0;
  return (
    <Tile span={12} label="Run trajectory" title="Run trajectory">
      <div className="flex flex-wrap items-end justify-between gap-3">
        {metric && (
          <label className="grid gap-1 text-small font-medium text-text-primary">
            Measure
            <select
              className="min-h-8 max-w-full rounded-ds-sm border border-border-control bg-surface-card px-2 text-text-primary"
              value={metric.key}
              onChange={(event) => {
                setSelected(event.currentTarget.value);
              }}
            >
              {series.map(({ key, label }) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        )}
        {overflow > 0 && (
          <p className="text-small text-text-secondary">
            {overflow} older eligible {overflow === 1 ? "run is" : "runs are"} outside this
            comparison.
          </p>
        )}
      </div>
      {chart.qualified && (
        <p className="text-small text-text-secondary">
          A chart requires the same pathway, reporting unit, measure definition and period type.
        </p>
      )}
      {metric && chart.values && (
        <figure className="flex flex-wrap items-center gap-2 text-small text-text-secondary">
          <figcaption>{metric.label} across pinned runs</figcaption>
          <Sparkline
            values={chart.values}
            width={240}
            height={34}
            label={`${metric.label} across pinned runs`}
          />
          <LocalTrace
            trace={localTrace(`${metric.label} across pinned runs`, {
              recordedRows: runs.map((run, index) => fields(run, points[index])),
              gaps: points.flatMap((point) =>
                point.value === null && point.reason
                  ? [{ label: point.as_of, value: point.reason }]
                  : [],
              ),
              references: points.flatMap(({ source }) => sourceLabel(source)),
            })}
            evidenceHref={evidenceHref}
          />
        </figure>
      )}
      <div
        className="min-w-0 overflow-x-auto rounded-ds-sm outline-focus-ring focus-visible:outline-2"
        {...scrollRegion(true, "Run trajectory table")}
      >
        <table
          aria-label="Pinned runs in chronological order"
          className="w-full table-auto border-collapse text-left text-small"
        >
          <thead className="border-b border-border-hairline text-text-secondary">
            <tr>
              <th scope="col" className={`${CELL} text-right`}>
                As of
              </th>
              <th scope="col" className={CELL}>
                Pathway
              </th>
              {metric && (
                <th scope="col" className={`${CELL} text-right`}>
                  {metric.label}
                </th>
              )}
              {metric && (
                <th scope="col" className={CELL}>
                  Period
                </th>
              )}
              <th scope="col" className="w-12">
                <span className="sr-only">Sources</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border-hairline text-text-primary">
            {runs.map((run, index) => {
              const date = periodLabel(run.as_of, { kind: "as-of" });
              const pathway = pathwayName(run.pathway);
              const point = points[index];
              return (
                <tr key={run.run}>
                  <th scope="row" className={`${CELL} whitespace-nowrap font-medium tabular-nums`}>
                    {date}
                  </th>
                  <td className={CELL}>
                    {pathway}
                    {index === runs.length - 1 && (
                      <span className="ml-2 text-caption text-text-secondary">This run</span>
                    )}
                  </td>
                  {metric && (
                    <td className={`${CELL} text-right tabular-nums`}>
                      {displayNumber(point?.value, point?.unit, "table")}
                    </td>
                  )}
                  {metric && (
                    <td className={CELL}>{point?.period ? periodLabel(point.period) : "–"}</td>
                  )}
                  <td className="px-2 text-right">
                    <LocalTrace
                      trace={observationTrace(
                        `${metric?.label ?? "Run"} · ${date} · ${pathway}`,
                        run,
                        point,
                        limits[index]?.items ?? [],
                      )}
                      evidenceHref={evidenceHref}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Tile>
  );
}
