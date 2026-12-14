import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactElement,
} from "react";
import { DataTable, type DataTableSort } from "@/components/application/table/data-table";
import { Tooltip, TooltipTrigger } from "@/components/base/tooltip/tooltip";
import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { StatusChip, type PastelRole } from "@/components/kit/StatusChip";
import { TextLink, textLinkClass } from "@/pages/run/TextLink";
import { asOfDate } from "../runFigures";
import { evidenceHref, evidenceToken, reportPath } from "../publishedReport";
import type { IssuerGroup } from "../libraryRows/group";
import type { DirectSource } from "../libraryRows/figureTrace";
import { useHasSignal } from "../../../clean-sheet/CleanShell";
import { useScopedSnapshots } from "../libraryRows/rowSnapshot";
import { changeSign, changeText, tone } from "../signal";
import { libraryColumns, type LibraryCellRender } from "./columns";
import { CompletenessChips } from "./CompletenessChips";
import type { CompletenessRecord } from "./adapter";
import { FigureTrace } from "./FigureTrace";
import { qualifierSentences } from "./qualifiers";
import { openName } from "./openName";
import { NoteMark } from "./NoteMark";
import { useGridKeys } from "./gridKeys";
import {
  FIRST_MEASURE,
  readBoxHeight,
  readMeasured,
  readRunsHeights,
  sameHeights,
  sameMeasure,
  type Measured,
} from "./measure";
import {
  groupLibraryRows,
  libraryDisplayRows,
  runsNewestFirst,
  sortLibraryRows,
  type FigureCell,
  type LibraryDisplayRow,
  type LibrarySort,
  type LibrarySortColumn,
  type LibraryTableRow,
} from "./model";
import { GroupHeader, RUN_LINE_HEIGHT, RunsPart } from "./parts";
import { MAX_WINDOW_ROWS, useRowWindow } from "./useRowWindow";

const ISSUER_ROW_HEIGHT = 36;
/** Space kept under the table inside the viewport, px. */
const BOTTOM_GAP = 16;
const MIN_BOX_HEIGHT = 240;

const FIGURE_NAMES: Readonly<Record<string, string>> = {
  leverage: "Total lev",
  secured_leverage: "Secured lev",
  net_leverage: "Net lev",
  coverage: "Int cover",
};

/** The column a gap's `field` is drawn in. */
const GAP_FIELDS: Readonly<Record<string, string>> = {
  securedLev: "Secured lev",
  sectorL1: "Sector L1",
  sectorL2: "Sector L2",
  rating: "Rating",
};

const STATE_ROLE: Readonly<Record<string, PastelRole>> = {
  Delivered: "blue",
  Partial: "amber",
  Unverified: "amber",
  "Test preview": "blue",
  "No report published": "grey",
};

const SORT_COLUMNS: readonly LibrarySortColumn[] = [
  "issuer",
  "sectorL1",
  "sectorL2",
  "report",
  "totalLev",
  "securedLev",
  "netLev",
  "intCover",
  "rating",
  "nextEvent",
];

function toLibrarySort({ column, direction }: DataTableSort): LibrarySort {
  const known = SORT_COLUMNS.find((each) => each === column);
  if (known === undefined) throw new RangeError(`Library cannot sort by column "${column}"`);
  return { column: known, direction };
}

function Delta({ figure }: { figure: FigureCell }): ReactElement | null {
  const { change, prior } = figure;
  if (change === undefined || prior === undefined) return null;
  const sign = changeSign(change);
  if (sign === null) return null;
  // The reader's YoY notation (§1.9.2); a change it cannot word keeps the exact written value.
  const text =
    changeText(change, figure.unit, {
      priorPeriod: prior.period,
      currentPeriod: figure.period,
      priorValue: prior.value,
    }) ?? changeText(change, figure.unit);
  const moved = tone(figure.key, change, figure.value, prior.value);
  const name = FIGURE_NAMES[figure.key] ?? figure.key;
  const verdict = moved === "better" || moved === "worse" ? `, ${moved}` : "";
  return (
    <DeltaBadge
      text={text}
      sign={sign}
      tone={moved}
      label={`${name} change, ${prior.period} to ${figure.period}: ${text}${verdict}`}
    />
  );
}

type RenderContext = {
  groupOf: ReadonlyMap<string, IssuerGroup>;
  /** Signal is hosted: an opened row offers "Discuss in Signal". */
  hasSignal: boolean;
  completeness?: Readonly<Record<string, CompletenessRecord>>;
  signalState?: "ok" | "empty" | "unavailable";
  pin?: LibraryCellRender["pin"];
  toggleRow: (id: string) => void;
};

function groupFor(context: RenderContext, row: LibraryTableRow): IssuerGroup {
  const group = context.groupOf.get(row.id);
  if (!group) throw new Error(`Library row "${row.id}" has no issuer group`);
  return group;
}

function OpenLinks({ row, group }: { row: LibraryTableRow; group: IssuerGroup }) {
  const linked = group.linked;
  return (
    <span className="inline-flex items-center gap-3">
      {linked && (
        <a
          href={reportPath(linked.id)}
          aria-label={openName(row.issuer, group)}
          className={textLinkClass()}
        >
          <span data-text>Open</span>
        </a>
      )}
      {row.coverageKey && (
        <TextLink href={`/coverage?issuer=${encodeURIComponent(row.coverageKey)}`}>
          View in Coverage
        </TextLink>
      )}
    </span>
  );
}

/** The evidence address of a row the reply names: the same address `evidencePath` writes. */
const directSource = (
  folder: string,
  source: { output: string; sha256: string },
  line: number,
): DirectSource => ({
  href: evidenceHref(
    folder,
    evidenceToken({ output: { id: source.output, sha256: source.sha256 } }, line),
  ),
});

function cellRender(
  context: RenderContext,
  load: ReturnType<typeof useScopedSnapshots>,
): LibraryCellRender {
  return {
    delta: (figure) => <Delta figure={figure} />,
    state: (row) => <StatusChip role={STATE_ROLE[row.state] ?? null}>{row.state}</StatusChip>,
    ...(context.completeness
      ? {
          completeness: (row) => {
            const rec = row.coverageKey ? context.completeness?.[row.coverageKey] : undefined;
            return rec ? (
              <CompletenessChips record={rec} signalState={context.signalState} />
            ) : null;
          },
        }
      : {}),
    expand: (display) => (
      <button
        type="button"
        aria-expanded={display.expanded}
        aria-label={`${display.expanded ? "Hide" : "Show"} runs of ${display.row.issuer}`}
        onClick={() => {
          context.toggleRow(display.row.id);
        }}
        className="size-8 cursor-pointer rounded-ds-xs text-text-tertiary outline-focus-ring focus-visible:outline-2"
      >
        <span aria-hidden="true">{display.expanded ? "▾" : "▸"}</span>
      </button>
    ),
    reportFolder: (row) => groupFor(context, row).linked?.id ?? null,
    pin: context.pin,
    open: (row) => <OpenLinks row={row} group={groupFor(context, row)} />,
    trace: (figure, row) =>
      figure.key === "secured_leverage" && !(figure.line !== undefined && figure.source) ? (
        // The reply names no source line for this Secured lev (O-19, proposed words).
        <NoteMark
          state="note"
          label={`Show sources for Secured lev, ${row.issuer}`}
          text="Source line not carried yet"
        />
      ) : (
        <FigureTrace
          catalogue={groupFor(context, row).newest}
          load={load}
          metricKey={figure.key}
          name={FIGURE_NAMES[figure.key] ?? figure.key}
          issuer={row.issuer}
          {...(figure.source && figure.line !== undefined
            ? { direct: directSource(groupFor(context, row).newest.id, figure.source, figure.line) }
            : {})}
        />
      ),
    gap: (row, field, reason, withValue = false) => (
      <NoteMark
        state="gap"
        dash={!withValue}
        label={`${row.issuer} ${GAP_FIELDS[field] ?? field}: gap`}
        text={reason}
      />
    ),
    qualified: (row, sentences) => (
      <NoteMark state="note" label={`Date qualified, ${row.issuer}`} text={sentences} />
    ),
    nextSource: (row) =>
      row.nextEvent?.href === undefined ? null : (
        <FigureTrace
          catalogue={groupFor(context, row).newest}
          load={load}
          metricKey="next_event"
          name="next event"
          issuer={row.issuer}
          label={`Show source for the next event, ${row.issuer}`}
          direct={{ href: row.nextEvent.href }}
        />
      ),
    unreadable: (row) => (
      <NoteMark
        state="note"
        dash
        label={`${row.issuer} next event: not known`}
        text="Next event not known"
      />
    ),
  };
}

function runLabel(run: { pathway: string; period: string; date: string }) {
  return [run.pathway, run.period, asOfDate(run.date)].filter(Boolean).join(" · ");
}

function runsOf(row: LibraryTableRow, group: IssuerGroup) {
  return runsNewestFirst(row).map((run) => {
    const base = reportPath(run.id);
    const published = group.openable.has(run.id);
    return {
      id: run.id,
      label: runLabel(run),
      ...(published
        ? { changesHref: `${base}#changes`, deliverablesHref: `${base}#deliverables` }
        : {}),
    };
  });
}

/** The full-row content of a group header or an expanded issuer's runs; undefined for an issuer row. */
function fullRowOf(
  display: LibraryDisplayRow,
  context: RenderContext,
  toggleGroup: (l1: string) => void,
) {
  if (display.kind === "group") {
    return (
      <div data-full-row="group">
        <GroupHeader
          l1={display.l1}
          count={display.count}
          collapsed={display.collapsed}
          onToggle={() => {
            toggleGroup(display.l1);
          }}
        />
      </div>
    );
  }
  if (display.kind === "runs") {
    return (
      <div data-full-row="runs" data-row-id={display.id} className="py-2">
        <RunsPart
          runs={runsOf(display.row, groupFor(context, display.row))}
          {...(display.row.runSector === undefined ? {} : { runSector: display.row.runSector })}
          {...(qualifierSentences(display.row.nextEvent).length > 0
            ? {
                qualifiers: {
                  sentences: qualifierSentences(display.row.nextEvent),
                  calendarHref: `${reportPath(groupFor(context, display.row).newest.id)}#calendar`,
                },
              }
            : {})}
          {...(context.hasSignal
            ? {
                signal: {
                  issuer: display.row.issuer,
                  href: `/signal?issuer=${encodeURIComponent(display.row.issuer)}`,
                },
              }
            : {})}
        />
      </div>
    );
  }
  return undefined;
}

const toggled = (set: ReadonlySet<string>, id: string) => {
  const next = new Set(set);
  if (!next.delete(id)) next.add(id);
  return next;
};

const STAGE_LEGEND = [
  ["R", "Report", "Published credit report readiness"],
  ["F", "Forecast", "Financial forecast model availability"],
  ["C", "Covenants", "Covenants and legal terms coverage"],
  ["M", "Market", "Secondary market pricing match"],
  ["S", "Signal", "Recent issuer news signal updates"],
] as const;

const readScrollEdges = (el: HTMLElement | null) =>
  el
    ? { left: el.scrollLeft > 1, right: el.scrollLeft + el.clientWidth < el.scrollWidth - 1 }
    : { left: false, right: false };

function StageBadgeLegend() {
  return (
    <div
      role="group"
      aria-label="Stage badge legend"
      className="flex flex-wrap items-center gap-3 text-caption text-text-small-strong"
    >
      {STAGE_LEGEND.map(([letter, meaning, detail]) => (
        <Tooltip key={letter} title={`${letter} · ${meaning}`} description={detail} placement="top">
          <TooltipTrigger
            aria-label={`${letter}: ${meaning} — ${detail}`}
            className="inline-flex min-h-8 cursor-default items-center gap-1 rounded-ds-xs px-1.5 py-0.5 text-caption text-text-small-strong outline-focus-ring focus-visible:outline-2 focus-visible:outline-solid"
          >
            <span
              title={`${letter}: ${meaning} — ${detail}`}
              className="inline-flex items-center gap-1"
            >
              <span
                aria-hidden="true"
                className="inline-flex min-w-5 items-center justify-center rounded-ds-xs border border-border-hairline bg-surface-subtle px-1 text-caption font-semibold text-text-primary"
              >
                {letter}
              </span>
              <span>{meaning}</span>
            </span>
          </TooltipTrigger>
        </Tooltip>
      ))}
    </div>
  );
}

/**
 * The Library on the table: rows sorted, grouped by Sector L1 and windowed inside one scroll box, so
 * a 300-issuer library draws a few dozen rows.
 */
export function LibraryTable({
  rows,
  groupOf,
  completeness,
  signalState,
  pin,
}: {
  rows: readonly LibraryTableRow[];
  groupOf: ReadonlyMap<string, IssuerGroup>;
  completeness?: Readonly<Record<string, CompletenessRecord>>;
  signalState?: "ok" | "empty" | "unavailable";
  pin?: LibraryCellRender["pin"];
}): ReactElement {
  const [sort, setSort] = useState<LibrarySort | null>(null);
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(new Set());
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());
  const [measured, setMeasured] = useState<Measured>(FIRST_MEASURE);
  const [runsHeights, setRunsHeights] = useState<Record<string, number>>({});
  const [boxHeight, setBoxHeight] = useState(MIN_BOX_HEIGHT);
  const [scrollEdges, setScrollEdges] = useState({ left: false, right: false });
  const load = useScopedSnapshots();
  const hasSignal = useHasSignal();

  const fullDisplay = useMemo(
    () =>
      libraryDisplayRows(
        groupLibraryRows(
          sortLibraryRows(rows, sort),
          sort?.column === "sectorL1" ? sort.direction : "ascending",
        ),
        { collapsed, expanded },
      ),
    [rows, sort, collapsed, expanded],
  );
  // The window refuses more than MAX_WINDOW_ROWS (deliberate); the page draws the first rows and says so.
  const capped = fullDisplay.length > MAX_WINDOW_ROWS;
  const display = useMemo(
    () => (capped ? fullDisplay.slice(0, MAX_WINDOW_ROWS) : fullDisplay),
    [capped, fullDisplay],
  );
  const heightOf = useCallback(
    (index: number) => {
      const shown = display[index];
      if (shown?.kind === "group") return measured.group;
      if (shown?.kind === "runs")
        return (
          runsHeights[shown.id] ??
          measured.runsPad +
            (shown.runs.length +
              qualifierSentences(shown.row.nextEvent).length +
              (shown.row.runSector === undefined ? 0 : 1)) *
              RUN_LINE_HEIGHT
        );
      return ISSUER_ROW_HEIGHT;
    },
    [display, measured, runsHeights],
  );
  const rowWindow = useRowWindow({ count: display.length, heightOf, offset: measured.header });
  const box = useRef<HTMLDivElement | null>(null);
  const { scrollRef } = rowWindow;
  const setBox = useCallback(
    (element: HTMLDivElement | null) => {
      box.current = element;
      scrollRef(element);
    },
    [scrollRef],
  );

  const fittedCapped = useRef<boolean | null>(null);

  // Batch initial box-height + table geometry reads before any state setters to avoid a mount layout cascade.
  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    const next = readMeasured(element, measured);
    const heights = expanded.size > 0 ? readRunsHeights(element) : null;
    const fitBox = fittedCapped.current !== capped;
    const nextBoxHeight = fitBox ? readBoxHeight(element, BOTTOM_GAP, MIN_BOX_HEIGHT) : undefined;
    fittedCapped.current = capped;
    if (!sameMeasure(next, measured)) setMeasured(next);
    if (heights && !sameHeights(runsHeights, heights)) {
      setRunsHeights((held) => ({ ...held, ...heights }));
    }
    if (nextBoxHeight !== undefined) {
      setBoxHeight((held) => (held === nextBoxHeight ? held : nextBoxHeight));
    }
  }, [measured, runsHeights, expanded.size, display, rowWindow.start, rowWindow.end, capped]);

  const syncScrollEdges = useCallback(() => {
    const next = readScrollEdges(box.current);
    setScrollEdges((held) => (held.left === next.left && held.right === next.right ? held : next));
  }, []);

  // The box follows window resizes and height changes of bars above it (the initial fit ran above).
  useLayoutEffect(() => {
    const fit = () => {
      const element = box.current;
      if (!element) return;
      const next = readBoxHeight(element, BOTTOM_GAP, MIN_BOX_HEIGHT);
      setBoxHeight((held) => (held === next ? held : next));
      syncScrollEdges();
    };
    syncScrollEdges();
    window.addEventListener("resize", fit);
    // Anything drawn above the wrapper (legend, notice, filter bar as it wraps) moves its top.
    const resizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(fit);
    if (box.current) resizes?.observe(box.current);
    if (box.current?.firstElementChild?.nextElementSibling) {
      resizes?.observe(box.current.firstElementChild.nextElementSibling);
    }
    for (
      let above = box.current?.parentElement?.previousElementSibling;
      above;
      above = above.previousElementSibling
    )
      resizes?.observe(above);
    return () => {
      window.removeEventListener("resize", fit);
      resizes?.disconnect();
    };
  }, [capped, completeness, display.length, syncScrollEdges]); // track layout, filter bar, and scroll width changes

  const scrollColumns = (delta: number) => {
    const element = box.current;
    if (!element) return;
    const maxScroll = Math.max(0, element.scrollWidth - element.clientWidth);
    element.scrollLeft = Math.max(0, Math.min(maxScroll, element.scrollLeft + delta));
    syncScrollEdges();
  };

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const handleRegionClick = (event: globalThis.MouseEvent) => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      if (window.getSelection()?.toString()) return;
      if (
        target.closest(
          'a, button, input, select, textarea, summary, [role="button"], [role="link"], [role="dialog"]',
        )
      ) {
        return;
      }
      const rowEl = target.closest("tbody tr");
      const toggle = rowEl?.querySelector<HTMLButtonElement>(
        '[role="rowheader"] button[aria-expanded]',
      );
      toggle?.click();
    };
    element.addEventListener("click", handleRegionClick);
    return () => {
      element.removeEventListener("click", handleRegionClick);
    };
  }, []);

  const context = useMemo<RenderContext>(
    () => ({
      groupOf,
      hasSignal,
      completeness,
      signalState,
      pin,
      toggleRow: (id) => {
        setExpanded((held) => toggled(held, id));
      },
    }),
    [groupOf, hasSignal, completeness, signalState, pin],
  );
  const toggleGroup = (l1: string) => {
    setCollapsed((held) => toggled(held, l1));
  };
  const columns = useMemo(() => libraryColumns(cellRender(context, load)), [context, load]);
  const slice = display.slice(rowWindow.start, rowWindow.end);
  /** `aria-rowindex`: 1 is the header, so the first display row is 2. */
  const indexOf = useMemo(() => new Map(display.map((shown, i) => [shown.id, i + 2])), [display]);
  const ariaIndex = (shown: LibraryDisplayRow) => {
    const index = indexOf.get(shown.id);
    if (index === undefined)
      throw new Error(`Library row "${shown.id}" is not in the display list`);
    return index;
  };
  const keys = useGridKeys({
    box,
    count: display.length,
    scrollToIndex: rowWindow.scrollToIndex,
    drawn: `${String(rowWindow.start)}:${String(rowWindow.end)}`,
  });

  const hasOverflow = scrollEdges.left || scrollEdges.right;
  const showToolbar = Boolean(completeness) || hasOverflow;

  return (
    <>
      {capped ? (
        <p role="status" className="m-0 text-small text-text-small-strong">
          Showing the first {MAX_WINDOW_ROWS.toLocaleString("en-US")} rows. Narrow the filters to
          see the rest.
        </p>
      ) : null}
      {showToolbar ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          {completeness ? <StageBadgeLegend /> : <span />}
          {hasOverflow ? (
            <div
              className="flex items-center gap-1.5"
              role="group"
              aria-label="Horizontal columns scroll"
            >
              <button
                type="button"
                aria-label="Scroll columns left"
                disabled={!scrollEdges.left}
                onClick={() => {
                  scrollColumns(-320);
                }}
                className="inline-flex min-h-8 cursor-pointer items-center rounded-ds-sm border border-border-control bg-surface-card px-2.5 text-caption font-medium text-text-primary hover:bg-surface-subtle disabled:cursor-not-allowed disabled:opacity-50"
              >
                ← Left
              </button>
              <button
                type="button"
                aria-label="Scroll columns right"
                disabled={!scrollEdges.right}
                onClick={() => {
                  scrollColumns(320);
                }}
                className="inline-flex min-h-8 cursor-pointer items-center rounded-ds-sm border border-border-control bg-surface-card px-2.5 text-caption font-medium text-text-primary hover:bg-surface-subtle disabled:cursor-not-allowed disabled:opacity-50"
              >
                More columns →
              </button>
            </div>
          ) : null}
        </div>
      ) : null}
      <div
        data-scroll-left={String(scrollEdges.left)}
        data-scroll-right={String(scrollEdges.right)}
        className="relative min-w-0"
      >
        <div
          ref={setBox}
          role="region"
          aria-label="Library"
          onScroll={syncScrollEdges}
          // The grid inside is the one tab stop (Home and End act on it); a second stop here would repeat its name.
          style={{
            height: boxHeight,
            ...(measured.pinned > 0 ? { scrollPaddingLeft: measured.pinned } : {}),
          }}
          // Scroll anchoring would move scrollTop when the spacers change; the window owns it.
          className='min-w-0 overflow-auto outline-focus-ring [overflow-anchor:none] [&_tbody_tr:has([role="rowheader"]_button[aria-expanded])]:cursor-pointer [&_tbody_tr:has([role="rowheader"]_button[aria-expanded]):hover]:bg-surface-subtle/50 [&_table:focus-visible]:outline-2 [&_table:focus-visible]:outline-focus-ring'
          {...keys}
        >
          <div aria-hidden="true" style={{ height: rowWindow.before }} />
          <DataTable
            label="Library"
            columns={columns}
            rows={slice}
            rowId={(shown) => shown.id}
            sort={sort}
            onSortChange={(next) => {
              setSort(toLibrarySort(next));
            }}
            rowHeight={36}
            stickyHeader
            fullRow={(shown) => fullRowOf(shown, context, toggleGroup)}
            rowCount={display.length + 1}
            rowIndex={ariaIndex}
          />
          <div aria-hidden="true" style={{ height: rowWindow.after }} />
        </div>
        {scrollEdges.left ? (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-y-0 left-0 w-4 bg-gradient-to-r from-[var(--cs-surface)] to-transparent"
          />
        ) : null}
        {scrollEdges.right ? (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-y-0 right-0 w-6 bg-gradient-to-l from-[var(--cs-surface)] to-transparent"
          />
        ) : null}
      </div>
    </>
  );
}
