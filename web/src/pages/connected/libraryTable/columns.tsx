import type { ReactNode } from "react";
import { asOfDate } from "@/pages/connected/runFigures";
import { readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import type { FigureCell, LibraryDisplayRow, LibraryTableRow } from "./model";

/** Structurally §1.9.8 `DataTableColumn<Row>`; Phase B replaces it with an import of that type. */
export type LibraryColumn<Row> = {
  key: string;
  header: string;
  align?: "start" | "end";
  numeric?: boolean;
  sortable?: boolean;
  pinned?: boolean;
  cell: (row: Row) => ReactNode;
};

export type LibraryCellRender = {
  /** The figure's YoY badge. Called only when the figure has `change` and `prior`. */
  delta: (figure: FigureCell) => ReactNode;
  /** The report's state. */
  state: (row: LibraryTableRow) => ReactNode;
  /** The disclosure control: a button carrying aria-expanded. Gets the issuer display row. */
  expand: (row: Extract<LibraryDisplayRow, { kind: "issuer" }>) => ReactNode;
  /** The Open link and "View in Coverage" link. */
  open: (row: LibraryTableRow) => ReactNode;
};

type IssuerDisplay = Extract<LibraryDisplayRow, { kind: "issuer" }>;

/** Wraps a cell so it reads only the issuer display row; group and runs rows give null. */
function issuerCell(read: (display: IssuerDisplay) => ReactNode) {
  return (display: LibraryDisplayRow): ReactNode =>
    display.kind === "issuer" ? read(display) : null;
}

function textCell(read: (row: LibraryTableRow) => string | null) {
  return issuerCell((display) => read(display.row));
}

function figureCell(render: LibraryCellRender, read: (row: LibraryTableRow) => FigureCell | null) {
  return issuerCell((display) => {
    const figure = read(display.row);
    if (!figure || !readDecimal(figure.value)) return null;
    return (
      <span className="inline-flex items-center gap-2">
        <span>{displayNumber(figure.value, figure.unit, "table")}</span>
        {figure.change !== undefined && figure.prior !== undefined ? render.delta(figure) : null}
      </span>
    );
  });
}

/**
 * The eleven library columns in G-19's order. O-18 revised (lead coordinator, 2026-12-02): the
 * Senior lev column is drawn, headed "Secured lev", reading Financial foundation's "secured leverage".
 */
export function libraryColumns(render: LibraryCellRender): LibraryColumn<LibraryDisplayRow>[] {
  return [
    {
      key: "issuer",
      header: "Issuer",
      sortable: true,
      cell: issuerCell((display) => (
        <span className="inline-flex items-center gap-2">
          {render.expand(display)}
          <span>{display.row.issuer}</span>
        </span>
      )),
    },
    { key: "sectorL1", header: "Sector L1", sortable: true, cell: textCell((r) => r.sectorL1) },
    { key: "sectorL2", header: "Sector L2", sortable: true, cell: textCell((r) => r.sectorL2) },
    {
      key: "report",
      header: "Report",
      sortable: true,
      cell: issuerCell((display) => (
        <span className="inline-flex items-center gap-2">
          <span>{`${display.row.pathway} · ${display.row.period}`}</span>
          {render.state(display.row)}
        </span>
      )),
    },
    {
      key: "totalLev",
      header: "Total lev",
      numeric: true,
      sortable: true,
      cell: figureCell(render, (r) => r.totalLev),
    },
    {
      key: "securedLev",
      header: "Secured lev",
      numeric: true,
      sortable: true,
      cell: figureCell(render, (r) => r.securedLev),
    },
    {
      key: "netLev",
      header: "Net lev",
      numeric: true,
      sortable: true,
      cell: figureCell(render, (r) => r.netLev),
    },
    {
      key: "intCover",
      header: "Int cover",
      numeric: true,
      sortable: true,
      cell: figureCell(render, (r) => r.intCover),
    },
    { key: "rating", header: "Rating", sortable: true, cell: textCell((r) => r.rating) },
    {
      key: "nextEvent",
      header: "Next event",
      sortable: true,
      cell: issuerCell(({ row }) =>
        row.nextEvent ? (
          <span className="inline-flex items-center gap-2">
            <span>{asOfDate(row.nextEvent.date)}</span>
            <span>{row.nextEvent.label}</span>
          </span>
        ) : null,
      ),
    },
    {
      key: "open",
      header: "Open",
      cell: issuerCell((display) => render.open(display.row)),
    },
  ];
}
