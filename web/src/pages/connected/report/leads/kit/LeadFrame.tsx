import { ArrowRight, ChevronDown, Table as TableIcon } from "@untitledui/icons";
import {
  createContext,
  Children,
  useCallback,
  useContext,
  useId,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import { Button } from "@/components/base/buttons/button";
import { useBentoExpanded } from "@/components/kit/Bento";
import { Segmented } from "@/components/kit/Segmented";
import { MissingValue } from "@/components/gap/MissingValue";
import { TraceMetadata } from "@/pages/library/parts/TraceCitations";
import { cx } from "@/utils/cx";
import { moduleName } from "../../../api";
import { moduleSource } from "../../overview/figureData";
import { FigureSourceControl, Key } from "../../overview/figureParts";
import { Bento, GapNote, Tile } from "../../overview/Tile";
import { evidencePath } from "../../../publishedReport";
import { PublishedSource } from "../../PublishedTrace";
import type { LeadProps } from "../types";
import { FigureGaps } from "./marks/GapSlot";
import { Legend, type LegendEntry } from "./marks/Legend";
import { useOverflows } from "./useWidth";

/** 32 px targets, 44 px at 480 px and below; the token focus ring. */
const TARGET =
  "min-h-8 max-[480px]:min-h-11 outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2";

/**
 * Where a lead's gap sends the reader: this module's own output in Evidence. The module page
 * provides it; a lead drawn without it (a test, another page) draws no such link.
 */
export const LeadEvidence = createContext<string | null>(null);

/** The one way on from a gap that has no trace of its own: the module's output in Evidence. */
export function GapWayOn() {
  const href = useContext(LeadEvidence);
  if (!href) return null;
  return (
    <Button
      href={href}
      color="link-gray"
      size="sm"
      iconTrailing={ArrowRight}
      className={cx(TARGET, "self-start")}
    >
      Open this module in Evidence
    </Button>
  );
}

/**
 * The one gap pattern of every lead: a tile titled as its figure would be, holding the gap note
 * (what is not known and why) in the figure's place, then the way to the module's output in
 * Evidence. Used wherever a readable module lacks a table.
 */
export function GapTile({
  span,
  label,
  regionLabel,
  kicker,
  className,
  children,
  action,
  sourcePane,
}: {
  span: ComponentProps<typeof Tile>["span"];
  label: string;
  /** The region's accessible name when it differs from `label`, e.g. "" inside a BentoCard of the same name (as FigureTile's). */
  regionLabel?: string;
  /** The figure's subject, drawn as the tile's title. */
  kicker: string;
  className?: string;
  children: ReactNode;
  /** A way on that stays in the tile beside the gap note, whether or not the note moves into the source drawer. */
  action?: ReactNode;
  sourcePane?: boolean;
}) {
  const evidence = useContext(LeadEvidence);
  const published = useContext(TraceMetadata);
  const reason = Children.toArray(children)
    .filter(
      (child): child is string | number => typeof child === "string" || typeof child === "number",
    )
    .join("");
  if (!reason.trim()) return null;
  return (
    <Tile
      span={span}
      label={regionLabel ?? label}
      title={kicker}
      className={cx("cs-mod-card self-start", className)}
    >
      {sourcePane || published ? (
        <>
          <MissingValue subject={kicker} reason={reason} evidenceHref={evidence ?? undefined} />
          {action}
        </>
      ) : (
        <>
          <GapNote>{children}</GapNote>
          {action}
          <GapWayOn />
        </>
      )}
    </Tile>
  );
}

/**
 * The bento a lead is drawn in. A blocked, absent or unreadable module draws nothing here: the
 * module frame states it in the header with the reason.
 */
export function LeadFrame({ props, children }: { props: LeadProps; children: ReactNode }) {
  const module = props.entry.output.module;
  const { reason } = moduleSource(props.view, module, moduleName(module, props.run.pathway));
  return reason ? null : <Bento>{children}</Bento>;
}

const NUMERIC = /^[−-]?[\d,]+(?:\.\d+)?[x%]?(?: (?:Reported|Adjusted|Covenant|PF|RR))?$/;

export type TableViewData = {
  caption: string;
  headers: string[];
  rows: string[][];
  /** One source control per row, drawn in the row's first cell so the table keeps its published columns. */
  rowSources?: readonly ReactNode[];
};

/** The open state of one table disclosure and the id its button controls. */
function useDisclosure() {
  const [open, setOpen] = useState(false);
  const id = `table-${useId().replace(/[^\w-]/g, "")}`;
  return {
    open,
    id,
    toggle: () => {
      setOpen((was) => !was);
    },
  };
}

type Disclosure = ReturnType<typeof useDisclosure>;

/** The button that opens a figure's table: a disclosure, with its marker turning when open. */
function TableButton({ disclosure, caption }: { disclosure: Disclosure; caption: string }) {
  return (
    <button
      type="button"
      aria-expanded={disclosure.open}
      aria-controls={disclosure.id}
      aria-label={`Table view: ${caption}`}
      onClick={disclosure.toggle}
      className={cx(
        TARGET,
        "inline-flex flex-none cursor-pointer items-center gap-1.5 rounded-ds-sm border border-border-subtle bg-surface-card px-2.5 text-caption font-medium whitespace-nowrap text-text-secondary transition duration-100 ease-linear hover:bg-surface-subtle hover:text-text-primary max-[480px]:min-w-11 max-[480px]:justify-center max-[480px]:px-2",
      )}
    >
      <TableIcon aria-hidden="true" className="size-3.5 flex-none" />
      <span className="max-[480px]:sr-only">Table view</span>
      <ChevronDown
        aria-hidden="true"
        data-marker=""
        className={cx("size-3.5 flex-none transition-transform", disclosure.open && "rotate-180")}
      />
    </button>
  );
}

function Table({ caption, headers, rows, rowSources }: TableViewData) {
  return (
    <table className="w-full min-w-max border-collapse text-caption">
      <caption className="sr-only">{caption}</caption>
      <thead>
        <tr>
          {headers.map((header) => (
            <th
              key={header}
              scope="col"
              className="border-b border-border-hairline px-2 py-1.5 text-left font-medium text-text-tertiary"
            >
              {header}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, at) => (
          <tr key={`${row[0] ?? ""}-${String(at)}`}>
            {row.map((cell, column) => (
              <td
                key={`${headers[column] ?? ""}-${String(column)}`}
                className={cx(
                  "border-b border-border-hairline px-2 py-1.5",
                  NUMERIC.test(cell) ? "text-right font-mono tabular-nums" : "text-left",
                )}
              >
                {column === 0 && rowSources?.[at] ? (
                  <span className="flex items-center justify-between gap-2">
                    <span>{cell}</span>
                    {rowSources[at]}
                  </span>
                ) : (
                  cell
                )}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/**
 * The box a wide table scrolls in. It is named, and a tab stop only while it actually overflows
 * (measured; never in jsdom), so a table that fits adds no inert stop.
 */
function TableScroll({ label, children }: { label: string; children: ReactNode }) {
  const [ref, overflows] = useOverflows();
  return (
    <div
      ref={ref}
      role="group"
      aria-label={label}
      // A scrolling box must be reachable by keyboard (WCAG 2.1.1, scrollable-region-focusable).
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={overflows ? 0 : undefined}
      data-overflows={overflows ? "" : undefined}
      className="cs-mod-table-wrap max-w-full overflow-x-auto rounded-ds-xs outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2"
    >
      {children}
    </div>
  );
}

/** The panel a table button opens: the real table under the figure, closed by default. */
function TablePanel({ disclosure, table }: { disclosure: Disclosure; table: TableViewData }) {
  return (
    <div
      id={disclosure.id}
      hidden={!disclosure.open}
      className="w-full min-w-0 text-small text-text-secondary"
    >
      <TableScroll label={`${table.caption}, table`}>
        <Table {...table} />
      </TableScroll>
    </div>
  );
}

/**
 * The figure's numbers as a real table, for a figure not drawn in a `FigureTile`: the same
 * button (aria-expanded, 32/44 px, token focus ring) with the panel opening under it.
 */
export function TableView(table: TableViewData) {
  const disclosure = useDisclosure();
  return (
    <div className="flex w-full min-w-0 flex-col gap-2 [&>button]:self-start">
      <TableButton disclosure={disclosure} caption={table.caption} />
      <TablePanel disclosure={disclosure} table={table} />
    </div>
  );
}

/** A link-style "Open …" link at a 32 px target (44 px at 480 px and below). */
export function Link({ href, children }: { href: string; children: string }) {
  return (
    <Button
      color="link-gray"
      size="sm"
      href={href}
      iconTrailing={ArrowRight}
      className={cx(TARGET, "self-start")}
    >
      {children}
    </Button>
  );
}

type KeyTone = ComponentProps<typeof Key>["tone"];

/**
 * One figure of a lead: the reading as the title, what it is measured in as the kicker, its one
 * trace control with the table button beside it, a legend, the drawing, the table panel the
 * button opens, and the module's own notes on its basis.
 */
export function FigureTile({
  props,
  span,
  label,
  regionLabel,
  kicker,
  title,
  line,
  source,
  legend = [],
  notes = [],
  table,
  wrapTable,
  sourcePane,
  caption,
  children,
}: {
  props: LeadProps;
  span: ComponentProps<typeof Tile>["span"];
  label: string;
  /**
   * The region's accessible name when it differs from `label`, e.g. "" inside a BentoCard of the
   * same name to avoid a duplicate landmark. The Figure / Table switch keeps `label`.
   */
  regionLabel?: string;
  kicker: string;
  title: string;
  line?: number;
  source: string;
  /**
   * The figure's legend: the one kit `Legend` entries (`{ kind: "ring" | "dot" | …, tone, text }`,
   * each its real mark shape), or the earlier square keys (`{ tone, text }`).
   */
  legend?: readonly ({ tone: KeyTone; text: string } | LegendEntry)[];
  notes?: readonly string[];
  table?: TableViewData;
  wrapTable?: (table: ReactNode) => ReactNode;
  sourcePane?: boolean;
  /** A short line in the tile head under the kicker (which periods are drawn, a basis). */
  caption?: ReactNode;
  children: ReactNode;
}) {
  const published = useContext(TraceMetadata);
  const inPane = sourcePane || Boolean(published);
  const [view, setView] = useState<string>("figure");
  const [gaps, setGaps] = useState<Readonly<Record<string, string>>>({});
  const registerGap = useCallback((key: string, reason: string | null) => {
    setGaps((previous) => {
      if (reason !== null)
        return previous[key] === reason ? previous : { ...previous, [key]: reason };
      if (!Object.hasOwn(previous, key)) return previous;
      return Object.fromEntries(Object.entries(previous).filter(([id]) => id !== key));
    });
  }, []);
  const showing = table && view === "table" ? "table" : "figure";
  const expanded = useBentoExpanded();
  const showFigure = expanded || showing === "figure";
  const showTable = expanded || showing === "table";
  // The module's name over a figure on the module's own page says nothing: the header names it.
  const basis = kicker === moduleName(props.entry.output.module, props.run.pathway) ? "" : kicker;
  if (children == null && !table) return null;
  const gapsToShow = Object.values(gaps);
  const tableView = table && (
    <TableScroll label={`${table.caption}, table`}>
      <Table {...table} />
    </TableScroll>
  );
  return (
    <Tile span={span} label={regionLabel ?? label} className="cs-mod-card" traceItem>
      {/* One head for every lead tile: the subject, its basis under it, then the Figure / Table
          switch and the one trace control, in that order. */}
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
        <div className="flex min-w-48 flex-1 flex-col gap-1">
          <h3 className="text-h4 font-medium text-balance text-text-primary">{title}</h3>
          {basis && <p className="text-caption text-text-tertiary">{basis}</p>}
          {caption != null && (
            <p data-part="caption" className="text-caption text-text-secondary">
              {caption}
            </p>
          )}
        </div>
        <div className="ml-auto flex flex-none items-center gap-2">
          {table && !expanded && (
            <Segmented
              label={`${label}: figure or table`}
              segments={[
                { key: "figure", label: "Figure" },
                { key: "table", label: "Table", accessibleLabel: `Table view: ${table.caption}` },
              ]}
              current={showing}
              onSelect={setView}
            />
          )}
          {inPane || notes.length ? (
            <PublishedSource
              href={evidencePath(props.run.folder, props.entry, line)}
              name={source}
              linkLabel={`Source for ${source}`}
              context={
                notes.length || gapsToShow.length
                  ? {
                      heading: title,
                      statement: "",
                      details: [],
                      notes: { basis: notes, gaps: gapsToShow },
                    }
                  : undefined
              }
            >
              View source
            </PublishedSource>
          ) : (
            <FigureSourceControl
              folder={props.run.folder}
              entry={props.entry}
              line={line}
              name={source}
            />
          )}
        </div>
      </div>
      {/* Keep both views mounted so switching preserves measurements and focus. */}
      <div
        data-view="figure"
        hidden={!showFigure}
        className={showFigure ? "flex min-w-0 flex-col gap-4" : "hidden"}
      >
        <FigureGaps.Provider value={inPane ? registerGap : null}>
          <FigureBody legend={legend}>{children}</FigureBody>
        </FigureGaps.Provider>
      </div>
      {table && (
        <div
          data-view="table"
          hidden={!showTable}
          className={cx("w-full min-w-0 text-small text-text-secondary", !showTable && "hidden")}
        >
          {wrapTable ? wrapTable(tableView) : tableView}
        </div>
      )}
    </Tile>
  );
}

/** A figure with its legend above it. */
function FigureBody({
  legend,
  children,
}: {
  legend: readonly ({ tone: KeyTone; text: string } | LegendEntry)[];
  children: ReactNode;
}) {
  return (
    <>
      {legend.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          {legend.flatMap((item) =>
            "kind" in item
              ? []
              : [
                  <Key key={item.text} tone={item.tone}>
                    {item.text}
                  </Key>,
                ],
          )}
          <Legend items={legend.filter((item): item is LegendEntry => "kind" in item)} />
        </div>
      )}
      {children}
    </>
  );
}
