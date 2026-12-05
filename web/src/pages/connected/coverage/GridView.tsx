import { useMemo, useState } from "react";
import { ChevronRight } from "@untitledui/icons";
import { DataTable, type DataTableColumn } from "@/components/application/table/data-table";
import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import { MissingValue } from "@/components/gap/MissingValue";
import { StaleMark } from "@/components/gap/StaleMark";
import { TraceButton } from "@/pages/library/parts/TraceControl";
import { TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import { localTrace, type TraceCitation } from "@/pages/library/parts/TraceParts";
import { displayNumber } from "@/utils/displayNumber";
import { compareDecimal, readDecimal } from "@/utils/decimalText";
import { columnHelp, rvBookNote } from "./columnHelp";
import { AgencyMark } from "./AgencyMark";
import { figiFlagsOf } from "./rvReply";
import { TemperatureDot } from "./TemperatureDot";
import {
  agencyOf,
  columnLabel,
  columnStats,
  deltaTone,
  dmMark,
  LIQUIDITY,
  missingWhy,
  RUN_START,
  ratingOf,
  shownIn,
  temperatureOf,
  type Column,
  type ColumnStats,
  type Reply,
  type Row,
} from "./model";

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
function Position({
  row,
  value,
  group,
  unit,
}: {
  row: Row;
  value: string;
  group: ColumnStats | undefined;
  unit: string;
}) {
  const median = group?.stats?.median;
  if (median === undefined || !group?.members.some((member) => member.issuer === row.issuer.key))
    return null;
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

/** A figure that is not there, with the one reason the grid and the panel give (R16-19). */
function Missing({ why }: { why: string }) {
  return (
    <span title={why}>
      –<span className="sr-only">{why}</span>
    </span>
  );
}

/** What the OpenFIGI check found on one instrument, in the kit's drawer; the flag is never drawn in the cell (3.5, PC-Q12). */
function FigiCheck({
  name,
  check,
}: {
  name: string;
  check: { flags: readonly string[]; failure: string | null };
}) {
  const [open, setOpen] = useState(false);
  const cite = (label: string): TraceCitation => ({
    label,
    file: "OpenFIGI check",
    pages: null,
    quote: null,
    reason: null,
    sha256: null,
  });
  const trace = {
    ...localTrace("OpenFIGI check", {}),
    citations: [...check.flags, ...(check.failure === null ? [] : [check.failure])].map(cite),
  };
  return (
    <span className="-my-1.5 inline-flex self-center">
      <TraceButton
        label={name}
        status={{ state: "limitation", count: check.flags.length }}
        open={() => {
          setOpen(true);
        }}
      />
      {open && (
        <TraceDrawer
          trace={trace}
          isOpen
          onClose={() => {
            setOpen(false);
          }}
        />
      )}
    </span>
  );
}

/** The panel's own sentence for a computed Liquidity that has no figure (T5-L2). */
const NO_LIQUIDITY = "No figure in this period group.";

export function GridView({ data, rows, columns, sort, onSort, selected, onSelect }: Props) {
  const stats = useMemo(
    () => new Map(columns.map((column) => [column.id, columnStats(rows, column)])),
    [columns, rows],
  );

  const cell = (row: Row, column: Column) => {
    const shown = shownIn(data, row, column);
    if (column.field && !shown.cell) {
      return <Missing why={missingWhy(data, row, column.field)} />;
    }
    if (column.id === "issuer") {
      // R16-34: the open-panel control sits in this pinned cell, so handing focus back to it never scrolls the grid sideways.
      const run = row.issuer.runs[0];
      const on = selected === row.issuer.key;
      return (
        <div className="-my-1 flex h-8 w-48 items-center justify-between gap-2">
          <span className="min-w-0 flex-1">
            {run ? (
              <a
                href={`/report/${encodeURIComponent(run.folder)}`}
                title={row.issuer.name}
                className="inline-flex min-h-8 min-w-8 max-w-full items-center font-medium text-text-link hover:underline"
              >
                <span className="truncate">{row.issuer.name}</span>
              </a>
            ) : (
              <span className="block truncate">{row.issuer.name}</span>
            )}
          </span>
          <button
            type="button"
            className="cs-cov-open"
            aria-label={`Open ${row.issuer.name} panel`}
            aria-pressed={on}
            data-open-panel={row.issuer.key}
            onClick={() => {
              onSelect(row.issuer.key);
            }}
          >
            <ChevronRight className="size-4" aria-hidden="true" />
          </button>
        </div>
      );
    }
    if (column.id === "sector") {
      return (
        <span className="block max-w-[180px] truncate" title={row.issuer.sector ?? undefined}>
          {shown.text}
        </span>
      );
    }
    if (column.id === "rv:bics") {
      return (
        <span className="inline-flex items-baseline gap-1.5">
          <span>{shown.text}</span>
          {shown.stale && <StaleMark />}
        </span>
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
      return found ? <AgencyMark item={found} /> : "–";
    }
    if (column.measure === "dm") {
      // R16-35: where no mark is drawn the cell says why, as the panel does.
      const { held, place, why } = dmMark(data, row.issuer.key);
      const check = held ? figiFlagsOf(held) : null;
      return (
        <span className="inline-flex items-baseline justify-end gap-1.5" title={why ?? undefined}>
          {shown.text}
          {why && <span className="sr-only">{why}</span>}
          {place && (
            <span className="cs-cov-position" title={place.text}>
              <span aria-hidden="true">
                {MARK[place.sign > 0 ? "above" : place.sign < 0 ? "below" : "at"]}
              </span>
              <span className="sr-only">{place.text}</span>
            </span>
          )}
          {check && check.flags.length > 0 && <FigiCheck name={row.issuer.name} check={check} />}
        </span>
      );
    }
    if (shown.why) {
      return shown.why.trace ? (
        <MissingValue
          subject={`${row.issuer.name} · ${columnLabel(column)}`}
          reason={shown.why.text}
          className="-my-1 justify-end text-text-small-strong"
        />
      ) : (
        <Missing why={shown.why.text} />
      );
    }
    if (column.delta) {
      const found = shown.delta;
      if (!found) return "–";
      return (
        <span className="inline-flex items-center justify-end gap-1.5" title={found.computedFrom}>
          <DeltaBadge
            {...deltaBadgeProps({
              text: found.text,
              sign: found.sign,
              tone: deltaTone(column.delta, found),
            })}
          />
          <sup className="cs-cov-c">
            c<span className="sr-only"> {found.computedFrom}</span>
          </sup>
        </span>
      );
    }
    if (column.id === LIQUIDITY) {
      return shown.value === null ? (
        <MissingValue
          subject={`${row.issuer.name} · ${column.label}`}
          reason={NO_LIQUIDITY}
          className="-my-1 justify-end text-text-small-strong"
        />
      ) : (
        <span className="inline-flex items-baseline justify-end gap-1.5" title={shown.computedFrom}>
          {shown.text}
          <sup className="cs-cov-c">
            c<span className="sr-only"> computed: {shown.computedFrom}</span>
          </sup>
          <Position
            row={row}
            value={shown.value}
            group={stats.get(column.id) ?? undefined}
            unit={shown.unit ?? ""}
          />
        </span>
      );
    }
    if (column.field && column.numeric) {
      if (shown.value === null) return <Missing why={missingWhy(data, row, column.field)} />;
      const mark = temperatureOf(shown.cell ?? null, column.fieldLabel ?? "", data.market);
      return (
        <span className="inline-flex items-center justify-end gap-1.5">
          {mark && <TemperatureDot mark={mark} />}
          {shown.text}
          <Position
            row={row}
            value={shown.value}
            group={stats.get(column.id) ?? undefined}
            unit={shown.cell?.unit ?? ""}
          />
        </span>
      );
    }
    if (column.id === "news") {
      const entry =
        data.news && Object.hasOwn(data.news, row.issuer.key)
          ? data.news[row.issuer.key]
          : undefined;
      // R16-29 / R16-33: a Signal store failure is not "no linked issuer"; the cell says "unavailable".
      if (!entry && data.newsError)
        return (
          <span
            role="img"
            title={data.newsError}
            aria-label={data.newsError}
            className="text-text-small-strong"
          >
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

  const rvNote = rvBookNote(data, rows);
  const tableColumns: DataTableColumn<Row>[] = columns.map((column) => ({
    key: column.id,
    header: columnLabel(column),
    numeric: column.numeric,
    sortable: true,
    pinned: column.id === "issuer",
    // S6-Q11 / S6-Q27: the heading is the tooltip trigger; its words are the heading's description.
    help: columnHelp(column, data.market, rvNote) ?? undefined,
    // §3.2 / R16-24: one line in every cell. The issuer cell alone truncates, by design.
    cell: (row) => {
      const drawn = cell(row, column);
      // An empty output (the cell never returns null) goes back raw: DataTable's isMissing draws the dash for it, never a blank.
      if (column.id === "issuer" || drawn === "") return drawn;
      return <span className="whitespace-nowrap [&>span]:flex-nowrap">{drawn}</span>;
    },
  }));

  return (
    <div
      className="cs-cov-table-wrap min-h-0 flex-1"
      role="region"
      aria-label="Coverage grid"
      data-pin="first-column"
      // The box scrolls sideways: it is named and reachable from the keyboard (DESIGN.md render check).
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
    >
      <DataTable
        label="Issuer table"
        columns={tableColumns}
        rows={rows}
        rowId={(row) => row.issuer.key}
        rowHeight={32}
        stickyHeader
        sort={
          sort
            ? { column: sort.field, direction: sort.dir === "asc" ? "ascending" : "descending" }
            : null
        }
        onSortChange={(next) => {
          onSort(next.column);
        }}
      />
    </div>
  );
}
