import type { ReactNode } from "react";
import { Pin01 } from "@untitledui/icons";
import type { DataTableColumn } from "@/components/application/table/data-table";
import { StaleMark } from "@/components/gap/StaleMark";
import { asOfDate } from "@/pages/connected/runFigures";
import { readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import type { FigureCell, LibraryDisplayRow, LibraryTableRow } from "./model";
import { IssuerNameLink } from "../IssuerNameLink";
import { qualifierSentences } from "./qualifiers";

export type LibraryView = "metrics" | "status";
export type LibraryCellRender = {
  /** The figure's YoY badge. Called only when the figure has `change` and `prior`. */
  delta: (figure: FigureCell) => ReactNode;
  /** The report's state. */
  state: (report: Pick<LibraryTableRow, "state">, compact?: boolean) => ReactNode;
  /** Compact 5-chip coverage completeness indicator. */
  completeness?: (row: LibraryTableRow) => ReactNode;
  /** The disclosure control: a button carrying aria-expanded. Gets the issuer display row. */
  expand: (row: Extract<LibraryDisplayRow, { kind: "issuer" }>) => ReactNode;
  pin?: (row: LibraryTableRow) => ReactNode;
  /**
   * The analyst mark of a folder: the issuer row draws the issuer projection of the issuer's latest
   * run and a run line draws its own run's (PD-6), so `place` says which.
   */
  mark?: (folder: string, place: "issuer" | "line") => ReactNode;
  /** The folder of the run the row draws, which is not always the issuer's latest. */
  drawnFolder?: (row: LibraryTableRow) => string;
  /** The folder of the selected issuer report, or null with none. Absent: the name is plain text. */
  reportFolder?: (row: LibraryTableRow) => string | null;
  /** A gap the reply states for `field` (e.g. "securedLev"), drawn in the cell of a missing value. */
  gap?: (row: LibraryTableRow, field: string, reason: string, withValue?: boolean) => ReactNode;
  /** The `–` of a Next event that is not known (no payload, unreadable table, invalid as-of date), with its note. */
  unreadable?: (row: LibraryTableRow) => ReactNode;
  /** The control that shows the sentences qualifying a next event's date, in full. */
  qualified?: (row: LibraryTableRow, sentences: readonly string[]) => ReactNode;
  /** The control that opens the next event's source row. */
  nextSource?: (row: LibraryTableRow) => ReactNode;
};

type IssuerDisplay = Extract<LibraryDisplayRow, { kind: "issuer" }>;

/** Wraps a cell so it reads only the issuer display row; group and runs rows give null. */
function issuerCell(read: (display: IssuerDisplay) => ReactNode) {
  return (display: LibraryDisplayRow): ReactNode =>
    display.kind === "issuer" ? read(display) : null;
}

export function IssuerPinButton({
  name,
  pinned,
  pending,
  onToggle,
}: {
  name: string;
  pinned: boolean;
  pending: boolean;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      aria-label={`Pin ${name}`}
      aria-pressed={pinned}
      aria-disabled={pending}
      className="inline-grid size-8 shrink-0 cursor-pointer place-items-center rounded-ds-xs border border-transparent text-text-secondary outline-focus-ring hover:bg-surface-subtle focus-visible:outline-2 aria-disabled:cursor-wait aria-pressed:border-current aria-pressed:bg-action-subtle aria-pressed:text-text-link print:hidden"
      onClick={() => {
        if (!pending) onToggle();
      }}
    >
      <Pin01 aria-hidden="true" className="size-4" />
    </button>
  );
}

/** The reason the reply states for a missing `field`, when it states one. */
const gapReason = (row: LibraryTableRow, field: string) =>
  row.gaps?.find((gap) => gap.field === field)?.reason;

/** A missing value: the stated gap when the reply wrote one, else null (the table draws `–`). */
function missing(render: LibraryCellRender, row: LibraryTableRow, field: string): ReactNode {
  const reason = gapReason(row, field);
  return reason === undefined ? null : (render.gap?.(row, field, reason) ?? null);
}

/** A desk-read text value (Rating), with §6.2's stale mark when the book is a last good read. */
function textCell(
  render: LibraryCellRender,
  field: string,
  read: (row: LibraryTableRow) => string | null,
) {
  return issuerCell(({ row }) => {
    const value = read(row);
    if (value === null) return missing(render, row, field);
    const note = row.gaps?.find((gap) => gap.field === field && gap.besideValue);
    return (
      <span className="flex w-fit min-w-0 items-center gap-1 whitespace-nowrap 2xl:gap-2">
        <span className="flex min-w-0 flex-col items-start leading-4 2xl:flex-row 2xl:items-center 2xl:gap-2">
          <span title={value} className="max-xl:text-caption max-2xl:max-w-20 max-2xl:truncate">
            {value}
          </span>
          {row.stale ? <StaleMark /> : null}
        </span>
        {note ? render.gap?.(row, field, note.reason, true) : null}
      </span>
    );
  });
}

function figureCell(
  render: LibraryCellRender,
  field: string,
  read: (row: LibraryTableRow) => FigureCell | null,
) {
  return issuerCell(({ row }) => {
    const figure = read(row);
    if (!figure || !readDecimal(figure.value)) return missing(render, row, field);
    return (
      <span className="inline-flex items-center gap-1.5 whitespace-nowrap xl:gap-2">
        <span>{displayNumber(figure.value, figure.unit, "table")}</span>
        {figure.change !== undefined && figure.prior !== undefined ? render.delta(figure) : null}
      </span>
    );
  });
}

/** The qualifier control of a next event: nothing when no flag is set. */
function qualified(render: LibraryCellRender, row: LibraryTableRow): ReactNode {
  const sentences = qualifierSentences(row.nextEvent);
  return sentences.length === 0 ? null : render.qualified?.(row, sentences);
}

/** A row with no next event: "None stated" when the Calendar read none, else the note saying it could not read. */
function nextEventWords(render: LibraryCellRender, row: LibraryTableRow): ReactNode {
  if (row.nextEventState === "none") return "None stated";
  return render.unreadable?.(row) ?? null;
}

const VIEW_KEYS: Readonly<Record<LibraryView, ReadonlySet<string>>> = {
  metrics: new Set(["issuer", "totalLev", "securedLev", "netLev", "intCover", "rating"]),
  status: new Set(["issuer", "report", "completeness", "rating", "nextEvent"]),
};
export const inView = (view: LibraryView, key: string): boolean => VIEW_KEYS[view].has(key);

export function libraryColumns(render: LibraryCellRender, view: LibraryView = "metrics") {
  const columns: DataTableColumn<LibraryDisplayRow>[] = [
    {
      key: "issuer",
      header: "Issuer",
      sortable: true,
      pinned: true,
      cell: issuerCell((display) => {
        const { row } = display;
        const name = render.reportFolder ? (
          <IssuerNameLink name={row.issuer} folder={render.reportFolder(row)} revealClipped />
        ) : (
          <span data-text title={row.issuer} className="truncate">
            {row.issuer}
          </span>
        );
        const badge =
          view === "metrics" && row.state !== "Delivered" && row.state !== "No report published"
            ? render.state(row, true)
            : null;
        return (
          <span className="flex items-center gap-0.5 whitespace-nowrap xl:gap-2 [&_[data-no-report]]:flex-col [&_[data-no-report]]:items-start [&_[data-no-report]]:leading-4 [&_[data-text]]:max-w-18 xl:[&_[data-text]]:max-w-26 2xl:[&_[data-text]]:max-w-56">
            {render.expand(display)}
            {badge ? (
              <span className="inline-flex flex-col items-start leading-4 [&>a]:min-h-4 [&>a]:min-w-6 [&>a]:justify-start">
                {badge} {name}
              </span>
            ) : (
              name
            )}
            {render.pin?.(row)}
            {render.drawnFolder && render.mark ? (
              <span data-mark-slot className="ml-auto inline-flex w-20 shrink-0 justify-start">
                {render.mark(render.drawnFolder(row), "issuer")}
              </span>
            ) : null}
          </span>
        );
      }),
    },
    {
      key: "report",
      header: "Latest run",
      sortable: true,
      cell: issuerCell(({ row }) => {
        const report = row.latestRun ?? row;
        const label =
          report.state === "No report published"
            ? "–"
            : [report.pathway, report.period].filter(Boolean).join(" · ");
        return (
          <span className="inline-flex flex-col items-start whitespace-nowrap 2xl:flex-row 2xl:items-center 2xl:gap-2">
            <span className="max-w-28 truncate leading-4 2xl:max-w-44" title={label}>
              {label}
            </span>
            {render.state(report)}
          </span>
        );
      }),
    },
    ...(render.completeness
      ? [
          {
            key: "completeness",
            header: "Completeness",
            cell: issuerCell(({ row }) => render.completeness?.(row) ?? null),
          },
        ]
      : []),
    {
      key: "totalLev",
      header: "Total lev",
      numeric: true,
      sortable: true,
      cell: figureCell(render, "totalLev", (r) => r.totalLev),
    },
    {
      key: "securedLev",
      header: "Secured lev",
      numeric: true,
      sortable: true,
      cell: figureCell(render, "securedLev", (r) => r.securedLev),
    },
    {
      key: "netLev",
      header: "Net lev",
      numeric: true,
      sortable: true,
      cell: figureCell(render, "netLev", (r) => r.netLev),
    },
    {
      key: "intCover",
      header: "Int cover",
      numeric: true,
      sortable: true,
      cell: figureCell(render, "intCover", (r) => r.intCover),
    },
    {
      key: "rating",
      header: "Rating",
      sortable: true,
      cell: textCell(render, "rating", (r) => r.rating),
    },
    {
      key: "nextEvent",
      header: "Next event",
      sortable: true,
      cell: issuerCell(({ row }) =>
        !row.nextEvent ? (
          nextEventWords(render, row)
        ) : (
          <span className="inline-flex min-w-0 items-center whitespace-nowrap leading-4 xl:gap-1 2xl:gap-2">
            <span className="flex min-w-0 flex-col leading-4 max-xl:text-caption 2xl:flex-row 2xl:gap-2">
              <span>{asOfDate(row.nextEvent.date)}</span>
              <span
                title={row.nextEvent.label}
                className="max-w-24 truncate xl:max-w-28 2xl:max-w-40"
              >
                {row.nextEvent.label}
              </span>
            </span>
            {qualified(render, row)}
            {row.nextEvent.href !== undefined && render.nextSource?.(row)}
          </span>
        ),
      ),
    },
  ];
  return columns.filter((column) => inView(view, column.key));
}
