import { Mark } from "@/components/chart/marks";
import { SERIES } from "@/components/chart/series";
import { serviceText } from "../api";
import { withoutRvInstrumentCode } from "../drawnNames";
import { writtenUnit } from "../moneyUnits";
import { scrollRegion } from "../report/overview/useFrameWidth";
import type { RvHistory } from "./workbenchTypes";

const DAY = 86_400_000;
const width = 624;
export const RV_OPTIONS = [
  "None",
  "Mid 3Y DM",
  "Bid",
  "Mid YTM",
  "OAS",
  "Z-Spread",
  "Index Statistics",
];
const caption = "Stored RV history";
const inferredDate = "Date inferred from read time";
const otherMarkers = ["ring", "square", "diamond", "cross"] as const;

function style(i: number) {
  const other = i - 6;
  const slot = SERIES[i];
  return {
    stroke: SERIES[Math.min(i, 6)]?.color ?? "var(--color-chart-other)",
    strokeDasharray:
      other < 0
        ? slot?.dash
        : `6 3 ${String(1 + (other % 4))} ${String(2 + Math.floor(other / 4))}`,
    marker: otherMarkers[other % otherMarkers.length] ?? slot?.marker ?? "circle",
  };
}

/** The first and last stored dates, as the observation window the chart or table covers. */
function observationWindow(history: RvHistory[]) {
  const dates = history.flatMap((line) => line.points.map((point) => point.date)).sort();
  const [first, last] = [dates[0], dates.at(-1)];
  return first === last ? (first ?? "") : `${first ?? ""} to ${last ?? ""}`;
}

function utcDay(date: string) {
  const [year = 0, month = 0, day = 0] = date.split("-").map(Number);
  return Date.UTC(year, month - 1, day) / DAY;
}

function RvHistoryTable({ history }: { history: RvHistory[] }) {
  return (
    <div {...scrollRegion(true, "RV history table")} className="cs-cov-table-wrap tabular-nums">
      <table className="cs-cov-table">
        <caption>
          {caption}
          <br />
          {observationWindow(history)}
        </caption>
        <thead>
          <tr>
            <th scope="col">Series</th>
            <th scope="col">Date</th>
            <th scope="col">Value</th>
          </tr>
        </thead>
        <tbody>
          {history.map(({ id, label, unit, points }) =>
            points.map(({ date, value, dateSource }) => (
              <tr key={id + date}>
                <th scope="row">{label}</th>
                <td>
                  {date}
                  {dateSource === "read_time" && <div>{inferredDate}</div>}
                </td>
                <td>{writtenUnit(value, unit)}</td>
              </tr>
            )),
          )}
        </tbody>
      </table>
    </div>
  );
}

function RvHistoryChart({
  history,
  unit,
  showUnit,
}: {
  history: RvHistory[];
  unit: string;
  showUnit: boolean;
}) {
  let first = Infinity;
  let last = -Infinity;
  let lo = Infinity;
  let hi = -Infinity;
  for (const line of history) {
    for (const point of line.points) {
      const day = utcDay(point.date);
      const value = Number(point.value);
      first = Math.min(first, day);
      last = Math.max(last, day);
      lo = Math.min(lo, value);
      hi = Math.max(hi, value);
    }
  }
  const x = (day: number) =>
    last === first ? width / 2 : 68 + (488 * (day - first)) / (last - first);
  const y = (value: number) => (hi === lo ? 102 : 182 - (162 * (value - lo)) / (hi - lo));
  const lines = history.map(({ id, label, points, unit }, i) => {
    const { marker, ...ink } = style(i);
    const coords = points.map(({ date, value }) => ({
      date,
      value,
      day: utcDay(date),
      y: y(Number(value)),
    }));
    const d = coords
      .map(({ day, y }, j) => {
        const prev = coords[j - 1];
        const cmd = prev && day - prev.day === 1 ? "L" : "M";
        return `${cmd} ${String(x(day))} ${String(y)}`;
      })
      .join(" ");
    return (
      <g key={id} aria-label={label}>
        <path d={d} {...ink} fill="none" strokeWidth={2} data-testid="rv-history-path" />
        {coords.map(({ date, value, day, y }) => (
          <g key={date}>
            <Mark marker={marker} x={x(day)} y={y} color={ink.stroke} series={id} />
            <title>
              {label} · {date} · {writtenUnit(value, unit)}
            </title>
          </g>
        ))}
      </g>
    );
  });
  const title = showUnit ? caption + " · " + unit : caption;
  const inferred = history.some((line) =>
    line.points.some((point) => point.dateSource === "read_time"),
  );
  return (
    <figure className="cs-cov-table-wrap grid gap-2 text-caption" {...scrollRegion(true, title)}>
      <figcaption className="text-small font-medium">{title}</figcaption>
      <p>{observationWindow(history)}</p>
      {inferred && <p>{inferredDate}</p>}
      <svg width={width} height={215} role="img" aria-label={title}>
        {[...new Set([lo, hi])].map((value) => (
          <text key={value} x={56} y={y(value)} textAnchor="end" className="cs-cov-axis">
            {writtenUnit(value.toPrecision(4), unit)}
          </text>
        ))}
        {[...new Set([first, last])].map((day) => (
          <text key={day} x={x(day)} y={207} textAnchor="middle" className="cs-cov-axis">
            {new Date(day * DAY).toISOString().slice(0, 10)}
          </text>
        ))}
        {lines}
      </svg>
      <ul className="flex flex-wrap gap-3" aria-label="RV history legend">
        {history.map(({ id, label }, i) => {
          const { marker, ...ink } = style(i);
          return (
            <li key={id} className="flex items-center gap-1">
              <svg width={36} height={12} aria-hidden="true">
                <path d="M1 6H35" {...ink} strokeWidth={2} />
                <Mark marker={marker} x={18} y={6} color={ink.stroke} series={id} />
              </svg>
              {label}
            </li>
          );
        })}
      </ul>
    </figure>
  );
}

export function RvHistoryPanel({ history, table }: { history: RvHistory[]; table: boolean }) {
  const lines = history
    .filter((line) => line.points.length)
    .map((line) => ({
      ...line,
      label: line.label
        .split(" · ")
        .map((part) => serviceText(withoutRvInstrumentCode(part)))
        .filter(Boolean)
        .join(" · "),
      points: [...line.points].sort((a, b) => a.date.localeCompare(b.date)),
    }));
  if (!lines.length) return <p role="status">No stored RV history for this selection.</p>;
  if (table) return <RvHistoryTable history={lines} />;
  const units = new Set(lines.map(({ unit }) => unit));
  return Array.from(units, (unit) => (
    <RvHistoryChart
      key={unit}
      unit={unit}
      history={lines.filter((line) => line.unit === unit)}
      showUnit={units.size > 1}
    />
  ));
}
