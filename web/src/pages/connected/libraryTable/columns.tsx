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

export type LibraryCellRender = {
  /** The figure's YoY badge. Called only when the figure has `change` and `prior`. */
  delta: (figure: FigureCell) => ReactNode;
  /** The report's state. */
  state: (row: LibraryTableRow) => ReactNode;
  /** Compact 5-chip coverage completeness indicator. */
  completeness?: (row: LibraryTableRow) => ReactNode;
  /** The disclosure control: a button carrying aria-expanded. Gets the issuer display row. */
  expand: (row: Extract<LibraryDisplayRow, { kind: "issuer" }>) => ReactNode;
  pin?: (row: LibraryTableRow) => ReactNode;
  /** The folder of the issuer's latest completed report, or null with none. Absent: the name is plain text. */
  reportFolder?: (row: LibraryTableRow) => string | null;
  /** The Open link and "View in Coverage" link. */
  open: (row: LibraryTableRow) => ReactNode;
  /** The figure's one source control. Optional: a caller without a source reader draws none. */
  trace?: (figure: FigureCell, row: LibraryTableRow) => ReactNode;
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
      aria-label={`${pinned ? "Unpin" : "Pin"} ${name}`}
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

/** A desk-read text value (Sector L1, Sector L2, Rating), with §6.2's stale mark when the book is a last good read. */
function textCell(
  render: LibraryCellRender,
  field: string,
  read: (row: LibraryTableRow) => string | null,
) {
  const sector = field === "sectorL1" || field === "sectorL2";
  return issuerCell(({ row }) => {
    const value = read(row);
    if (value === null) return missing(render, row, field);
    const note = row.gaps?.find((gap) => gap.field === field && gap.besideValue);
    return (
      <span className="inline-flex min-w-0 items-center gap-2 whitespace-nowrap">
        {sector ? (
          <span title={value} className="max-w-[10rem] truncate">
            {value}
          </span>
        ) : (
          <span>{value}</span>
        )}
        {row.stale ? <StaleMark /> : null}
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
      <span className="inline-flex items-center gap-2 whitespace-nowrap">
        <span>{displayNumber(figure.value, figure.unit, "table")}</span>
        {figure.change !== undefined && figure.prior !== undefined ? render.delta(figure) : null}
        {render.trace?.(figure, row)}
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

/**
 * The eleven library columns in G-19's order. O-18 revised (lead coordinator, 2026-12-02): the
 * Senior lev column is drawn, headed "Secured lev", reading Financial foundation's "secured leverage".
 */
export function libraryColumns(render: LibraryCellRender): DataTableColumn<LibraryDisplayRow>[] {
  return [
    {
      key: "issuer",
      header: "Issuer",
      sortable: true,
      pinned: true,
      cell: issuerCell((display) => (
        <span className="inline-flex items-center gap-2 whitespace-nowrap">
          {render.expand(display)}
          {render.reportFolder ? (
            <IssuerNameLink name={display.row.issuer} folder={render.reportFolder(display.row)} />
          ) : (
            <span title={display.row.issuer} className="max-w-[14rem] truncate">
              {display.row.issuer}
            </span>
          )}
          {render.pin?.(display.row)}
        </span>
      )),
    },
    {
      key: "sectorL1",
      header: "Sector L1",
      sortable: true,
      cell: textCell(render, "sectorL1", (r) => r.sectorL1),
    },
    {
      key: "sectorL2",
      header: "Sector L2",
      sortable: true,
      cell: textCell(render, "sectorL2", (r) => r.sectorL2),
    },
    {
      key: "report",
      header: "Report",
      sortable: true,
      cell: issuerCell((display) => {
        const report = [display.row.pathway, display.row.period].filter(Boolean).join(" · ");
        return (
          <span className="inline-flex min-w-0 items-center gap-2 whitespace-nowrap">
            <span className="max-w-[11rem] truncate" title={report}>
              {report}
            </span>
            {render.state(display.row)}
          </span>
        );
      }),
    },
    ...(render.completeness
      ? [
          {
            key: "completeness",
            header: "Completeness",
            cell: issuerCell(
              (display: IssuerDisplay) => render.completeness?.(display.row) ?? null,
            ),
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
          <span className="inline-flex min-w-0 items-center gap-2 whitespace-nowrap">
            <span>{asOfDate(row.nextEvent.date)}</span>
            <span title={row.nextEvent.label} className="max-w-[10rem] truncate">
              {row.nextEvent.label}
            </span>
            {qualified(render, row)}
            {row.nextEvent.href !== undefined && render.nextSource?.(row)}
          </span>
        ),
      ),
    },
    {
      key: "open",
      header: "Open",
      cell: issuerCell((display) => render.open(display.row)),
    },
  ];
}
