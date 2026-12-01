import { useMemo } from "react";
import { ChevronRight } from "@untitledui/icons";
import { displayNumber } from "@/utils/displayNumber";
import { compareDecimal, readDecimal } from "@/utils/decimalText";
import { cx } from "@/utils/cx";
import { AgencyMark } from "./AgencyMark";
import { scrollClear } from "./scrollClear";
import {
  agencyOf,
  columnStats,
  dmReason,
  instrumentsOf,
  LIQUIDITY,
  marketPosition,
  missingWhy,
  RUN_START,
  ratingOf,
  shownIn,
  temperature,
  threeYear,
  type Column,
  type ColumnStats,
  type Reply,
  type Row,
  type Shown,
} from "./model";
import { columnLabel } from "./model";

export type Sort = { field: string; dir: "asc" | "desc" } | null;

type Props = {
  data: Reply;
  /** Sorted rows of the filtered issuers in the chosen group. */
  rows: readonly Row[];
  columns: readonly Column[];
  sort: Sort;
  onSort: (id: string) => void;
  selected: string | null;
  onSelect: (issuer: string) => void;
};

/** Hollow marks place a figure against the group median; filled ▲ ▼ mean a change only (R16-18). */
const MARK = { above: "△", below: "▽", at: "○" } as const;

/**
 * Where a figure sits against the group median: a mark and its words, computed. Only for a row whose
 * figure is one of the cohort's members (R16-8): a figure in another unit is not compared.
 */
function Position({ row, value, group, unit }: { row: Row; value: string; group: ColumnStats | undefined; unit: string }) {
  const median = group?.stats?.median;
  if (median === undefined || !group?.members.some((member) => member.issuer === row.issuer.key)) return null;
  const [v, m] = [readDecimal(value), readDecimal(median)];
  if (!v || !m) return null;
  const where = compareDecimal(v, m);
  const side = where > 0 ? "above" : where < 0 ? "below" : "at";
  const words = `${side === "at" ? "at" : side} group median ${displayNumber(median, unit, "grid")}, computed`;
  return (
    <span className="cs-cov-position" title={words}>
      <span aria-hidden="true">{MARK[side]}</span>
      <span className="sr-only">{words}</span>
    </span>
  );
}

/** The column header says "YoY"; the cell keeps it for screen readers only (R16-24). */
const YEAR_ON_YEAR = / YoY$/u;

/** A figure that is not there, with the one reason the grid and the panel give (R16-19). */
function Missing({ why }: { why: string }) {
  return (
    <span title={why}>
      –<span className="sr-only">{why}</span>
    </span>
  );
}

const TEMP_WORD = { warm: "warm", hot: "hot" } as const;
type Temperature = ReturnType<typeof temperature>;

export function GridView({ data, rows, columns, sort, onSort, selected, onSelect }: Props) {
  const stats = useMemo(
    () => new Map(columns.map((column) => [column.id, columnStats(rows, column)])),
    [columns, rows],
  );
  const instruments = useMemo(
    () => rows.flatMap((row) => instrumentsOf(data.market, row.issuer.key)),
    [rows, data.market],
  );

  // One read per cell: the drawn value and its temperature serve both the cell's class and its content.
  const cell = (row: Row, column: Column, shown: Shown, temp: Temperature) => {
    const run = row.issuer.runs[0];
    if (column.field && !shown.cell) {
      return <Missing why={missingWhy(data, row, column.field)} />;
    }
    if (column.id === "issuer") {
      // R16-34: the open-panel control sits in this pinned cell, so handing focus back to it never scrolls the grid sideways.
      const on = selected === row.issuer.key;
      return (
        <div className="flex items-center justify-between gap-2">
          <span className="min-w-0">
            {run ? (
              <a
                href={`/report/${encodeURIComponent(run.folder)}`}
                title={row.issuer.name}
                className="font-medium text-text-link hover:underline"
                onClick={(event) => {
                  event.stopPropagation();
                }}
              >
                <span className="cs-cov-clamp">{row.issuer.name}</span>
              </a>
            ) : (
              row.issuer.name
            )}
          </span>
          <button
            type="button"
            className="cs-cov-open"
            aria-label={`Open ${row.issuer.name} panel`}
            aria-pressed={on}
            data-open-panel={row.issuer.key}
            onClick={(event) => {
              event.stopPropagation();
              onSelect(row.issuer.key);
            }}
          >
            <ChevronRight className="size-4" aria-hidden="true" />
          </button>
        </div>
      );
    }
    if (column.id === "rating") {
      const rating = ratingOf(data, row.issuer.key);
      const computed = (rating?.agencies.length ?? 0) > 0;
      const entered = rating?.source === RUN_START ? ` (${RUN_START})` : "";
      return (
        <span className="inline-flex items-baseline gap-1.5">
          <span className="font-medium">{shown.text}</span>
          {computed && (
            <sup className="cs-cov-c" title={`computed composite of the agency ratings${entered}`}>
              c<span className="sr-only"> computed</span>
            </sup>
          )}
        </span>
      );
    }
    if (column.agency) {
      const found = agencyOf(ratingOf(data, row.issuer.key), column.agency);
      return found ? <AgencyMark item={found} stacked /> : "–";
    }
    if (column.measure === "dm") {
      const held = threeYear(instrumentsOf(data.market, row.issuer.key));
      const place = held ? marketPosition(instruments, held, "dm") : null;
      // R16-35: where no mark is drawn the cell says why, as the panel does.
      const why = dmReason(held, place);
      return (
        <span className="inline-flex items-baseline justify-end gap-1.5" title={why ?? undefined}>
          {shown.text}
          {why && <span className="sr-only">{why}</span>}
          {place && (
            <span className="cs-cov-position" title={place.text}>
              <span aria-hidden="true">{MARK[place.sign > 0 ? "above" : place.sign < 0 ? "below" : "at"]}</span>
              <span className="sr-only">{place.text}</span>
            </span>
          )}
        </span>
      );
    }
    if (column.delta) {
      const found = shown.delta;
      if (!found) return "–";
      const { word } = found.trend;
      const tone = word === "better" ? "text-better-mark" : word === "worse" ? "text-worse-mark" : "text-text-secondary";
      const arrow = found.change.startsWith("-") ? "▼" : found.change === "0" ? "●" : "▲";
      return (
        <span
          className={cx("inline-flex items-baseline justify-end gap-1.5", tone)}
          title={`${word}; ${found.computedFrom}`}
        >
          <span aria-hidden="true">{arrow}</span>
          {found.text.replace(YEAR_ON_YEAR, "")}
          <span className="sr-only"> YoY</span>
          <sup className="cs-cov-c">
            c<span className="sr-only"> {found.computedFrom}</span>
          </sup>
          <span className="sr-only">, {word}</span>
        </span>
      );
    }
    if (column.id === LIQUIDITY) {
      return shown.value === null ? (
        "–"
      ) : (
        <span className="inline-flex items-baseline justify-end gap-1.5" title={shown.computedFrom}>
          {shown.text}
          <sup className="cs-cov-c">
            c<span className="sr-only"> computed: {shown.computedFrom}</span>
          </sup>
          <Position row={row} value={shown.value} group={stats.get(column.id) ?? undefined} unit={shown.unit ?? ""} />
        </span>
      );
    }
    if (column.field && column.numeric) {
      if (shown.value === null) return <Missing why={missingWhy(data, row, column.field)} />;
      return (
        <span className="inline-flex items-baseline justify-end gap-1.5">
          {temp !== "none" && <span className="cs-cov-temp">{TEMP_WORD[temp]}</span>}
          {shown.text}
          <Position row={row} value={shown.value} group={stats.get(column.id) ?? undefined} unit={shown.cell?.unit ?? ""} />
        </span>
      );
    }
    if (column.id === "news") {
      const entry = data.news && Object.hasOwn(data.news, row.issuer.key) ? data.news[row.issuer.key] : undefined;
      // R16-29 / R16-33: a Signal store failure is not "no linked issuer"; the cell says "unavailable".
      if (!entry && data.newsError)
        return (
          <span role="img" title={data.newsError} aria-label={data.newsError} className="text-text-tertiary">
            unavailable
          </span>
        );
      if (!entry) return shown.text;
      const latest = entry.latest ? `${entry.latest.headline}, ${entry.latest.date}` : "";
      return (
        <span className="inline-flex items-baseline justify-end gap-1.5" title={latest}>
          {entry.flag && <span className="cs-cov-flag">{entry.flag}</span>}
          {shown.text}
        </span>
      );
    }
    return shown.text;
  };

  return (
    <div
      className="cs-cov-table-wrap"
      role="region"
      aria-label="Coverage grid"
      // The box scrolls sideways: it is named and reachable from the keyboard (DESIGN.md render check).
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      onFocus={scrollClear}
    >
      <table className="cs-cov-table">
        <thead>
          <tr>
            {columns.map((column) => {
              const on = sort?.field === column.id;
              return (
                <th
                  key={column.id}
                  scope="col"
                  aria-sort={on ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}
                  className={cx(column.numeric && "text-right", column.id === "issuer" && "cs-cov-name")}
                >
                  <button
                    type="button"
                    className="cs-cov-sort"
                    onClick={() => {
                      onSort(column.id);
                    }}
                  >
                    {columnLabel(column)}
                    <span aria-hidden="true">{on ? (sort.dir === "asc" ? " ↑" : " ↓") : ""}</span>
                  </button>
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const on = selected === row.issuer.key;
            return (
              <tr
                key={row.issuer.key}
                data-selected={on || undefined}
                className={cx("cursor-pointer", on && "bg-surface-selected")}
                onClick={() => {
                  onSelect(row.issuer.key);
                }}
              >
                {columns.map((column) => {
                  const shown = shownIn(data, row, column);
                  const tint = column.field && column.numeric
                    ? temperature(shown.cell ?? null, column.fieldLabel ?? "", data.market)
                    : "none";
                  return (
                    <td
                      key={column.id}
                      title={column.id === "sector" ? row.issuer.sector ?? undefined : undefined}
                      className={cx(
                        column.id === "sector" && "cs-cov-clip",
                        column.id === "issuer" && "cs-cov-name",
                        column.numeric && "text-right tabular-nums",
                        tint === "warm" && "cs-cov-warm",
                        tint === "hot" && "cs-cov-hot",
                      )}
                    >
                      {cell(row, column, shown, tint)}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
