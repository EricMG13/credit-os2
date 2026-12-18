import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactElement,
} from "react";
import { DataTable, type DataTableSort } from "@/components/application/table/data-table";
import { Tooltip, TooltipTrigger } from "@/components/base/tooltip/tooltip";
import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { Segmented } from "@/components/kit/Segmented";
import { StatusChip, type PastelRole } from "@/components/kit/StatusChip";
import { asOfDate } from "../runFigures";
import { reportPath } from "../publishedReport";
import type { IssuerGroup } from "../libraryRows/group";
import { useHasSignal } from "../../../clean-sheet/CleanShell";
import { useScopedSnapshots } from "../libraryRows/rowSnapshot";
import { changeSign, changeText, tone } from "../signal";
import { inView, libraryColumns, type LibraryCellRender, type LibraryView } from "./columns";
import { CompletenessChips } from "./CompletenessChips";
import type { CompletenessRecord } from "./adapter";
import { FigureTrace } from "./FigureTrace";
import { qualifierSentences } from "./qualifiers";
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
  rating: "Rating",
};

const STATE_ROLE: Readonly<Record<string, PastelRole>> = {
  Partial: "amber",
  Unverified: "amber",
  Failed: "red",
  Blocked: "red",
  Running: "blue",
  "Test preview": "blue",
  "No report published": "grey",
};

const SORT_COLUMNS: readonly LibrarySortColumn[] = [
  "issuer",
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
  // The reader's YoY notation (§1.9.2); header states YoY once, keeping full text in aria-label.
  const fullText =
    changeText(change, figure.unit, {
      priorPeriod: prior.period,
      currentPeriod: figure.period,
      priorValue: prior.value,
    }) ?? changeText(change, figure.unit);
  const text = fullText.endsWith(" YoY") ? fullText.slice(0, -4) : fullText;
  const moved = tone(figure.key, change, figure.value, prior.value);
  const name = FIGURE_NAMES[figure.key] ?? figure.key;
  const verdict = moved === "better" || moved === "worse" ? `, ${moved}` : "";
  return (
    <DeltaBadge
      text={text}
      sign={sign}
      tone={moved}
      label={`${name} change, ${prior.period} to ${figure.period}: ${fullText}${verdict}`}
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
  mark?: LibraryCellRender["mark"];
  toggleRow: (id: string) => void;
};

function groupFor(context: RenderContext, row: LibraryTableRow): IssuerGroup {
  const group = context.groupOf.get(row.id);
  if (!group) throw new Error(`Library row "${row.id}" has no issuer group`);
  return group;
}

function cellRender(
  context: RenderContext,
  load: ReturnType<typeof useScopedSnapshots>,
): LibraryCellRender {
  return {
    delta: (figure) => <Delta figure={figure} />,
    state: ({ state }, compact) =>
      state === "Delivered" ? null : (
        <StatusChip
          role={STATE_ROLE[state] ?? null}
          className={
            compact
              ? "h-4 gap-1 px-1 text-caption leading-4 max-xl:[&>span[aria-hidden]]:hidden"
              : "max-2xl:h-auto max-2xl:gap-1 max-2xl:px-1 max-2xl:text-caption max-2xl:leading-4 max-xl:[&>span[aria-hidden]]:hidden"
          }
        >
          {state}
        </StatusChip>
      ),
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
    ...(context.mark
      ? {
          mark: context.mark,
          drawnFolder: (row: LibraryTableRow) => groupFor(context, row).newest.id,
        }
      : {}),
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
    nextSource: (row) => {
      const catalogue = groupFor(context, row).latest?.catalogue;
      if (!catalogue || row.nextEvent?.href === undefined) return null;
      return (
        <FigureTrace
          catalogue={catalogue}
          load={load}
          metricKey="next_event"
          name="next event"
          issuer={row.issuer}
          label={`Show source for the next event, ${row.issuer}`}
          direct={{ href: row.nextEvent.href }}
        />
      );
    },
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

function runsOf(row: LibraryTableRow, group: IssuerGroup, mark?: LibraryCellRender["mark"]) {
  return runsNewestFirst(row).map((run) => {
    const base = reportPath(run.id);
    const published = group.openable.has(run.id);
    return {
      id: run.id,
      label: runLabel(run),
      ...(mark ? { mark: mark(run.id, "line") } : {}),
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
      <div data-full-row="group" className="bg-surface-subtle">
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
    const group = groupFor(context, display.row);
    const latest = group.latest?.catalogue;
    const sentences = qualifierSentences(display.row.nextEvent);
    return (
      <div data-full-row="runs" data-row-id={display.id} className="py-2">
        <RunsPart
          runs={runsOf(display.row, group, context.mark)}
          {...(display.row.coverageKey
            ? { coverageHref: `/coverage?issuer=${encodeURIComponent(display.row.coverageKey)}` }
            : {})}
          {...(display.row.runSector === undefined ? {} : { runSector: display.row.runSector })}
          {...(latest && sentences.length > 0
            ? {
                qualifiers: {
                  sentences,
                  calendarHref: `${reportPath(latest.id)}#calendar`,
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

function StageBadgeLegend() {
  const legendId = useId();
  // One tab stop for the five triggers (roving): the grid stays within a few Tab presses of the view control.
  const [stop, setStop] = useState(0);
  const group = useRef<HTMLDivElement | null>(null);
  /** Moves the one tab stop for a roving key; false where the key is not one of them. */
  const step = (key: string) => {
    const move =
      key === "ArrowRight" || key === "ArrowDown"
        ? 1
        : key === "ArrowLeft" || key === "ArrowUp"
          ? -1
          : 0;
    const edge = key === "Home" ? 0 : key === "End" ? STAGE_LEGEND.length - 1 : null;
    if (move === 0 && edge === null) return false;
    const next = edge ?? Math.min(STAGE_LEGEND.length - 1, Math.max(0, stop + move));
    setStop(next);
    group.current?.querySelectorAll<HTMLElement>("button")[next]?.focus();
    return true;
  };
  return (
    <div
      ref={group}
      role="group"
      aria-label="Stage badge legend"
      aria-describedby={`${legendId}-keys`}
      className="flex flex-wrap items-center gap-3 text-caption text-text-small-strong"
    >
      <span id={`${legendId}-keys`} className="sr-only">
        5 stages. Use the arrow keys to move between them.
      </span>
      {STAGE_LEGEND.map(([letter, meaning, detail], index) => (
        <Tooltip key={letter} title={`${letter} · ${meaning}`} description={detail} placement="top">
          <TooltipTrigger
            excludeFromTabOrder={index !== stop}
            onKeyDown={(event) => {
              if (step(event.key)) event.preventDefault();
              else event.continuePropagation();
            }}
            onFocus={() => {
              setStop(index);
            }}
            aria-describedby={`${legendId}-${letter}`}
            className="inline-flex min-h-8 cursor-default items-center gap-1 rounded-ds-xs px-1.5 py-0.5 text-caption text-text-small-strong outline-focus-ring focus-visible:outline-2 focus-visible:outline-solid"
          >
            <span className="inline-flex items-center gap-1">
              <span className="inline-flex min-w-5 items-center justify-center rounded-ds-xs border border-border-hairline bg-surface-subtle px-1 text-caption font-semibold text-text-primary">
                {letter}
              </span>{" "}
              <span>{meaning}</span>
            </span>
            <span id={`${legendId}-${letter}`} hidden>
              {detail}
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
  mark,
}: {
  rows: readonly LibraryTableRow[];
  groupOf: ReadonlyMap<string, IssuerGroup>;
  completeness?: Readonly<Record<string, CompletenessRecord>>;
  signalState?: "ok" | "empty" | "unavailable";
  pin?: LibraryCellRender["pin"];
  mark?: LibraryCellRender["mark"];
}): ReactElement {
  const [view, setView] = useState<LibraryView>("metrics");
  const [sort, setSort] = useState<LibrarySort | null>(null);
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(new Set());
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());
  const [measured, setMeasured] = useState<Measured>(FIRST_MEASURE);
  const [runsHeights, setRunsHeights] = useState<Record<string, number>>({});
  const [boxHeight, setBoxHeight] = useState(MIN_BOX_HEIGHT);
  const load = useScopedSnapshots();
  const hasSignal = useHasSignal();

  const fullDisplay = useMemo(
    () =>
      libraryDisplayRows(groupLibraryRows(sortLibraryRows(rows, sort)), { collapsed, expanded }),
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
              (shown.row.coverageKey !== undefined || hasSignal ? 1 : 0) +
              qualifierSentences(shown.row.nextEvent).length +
              (shown.row.runSector === undefined ? 0 : 1)) *
              RUN_LINE_HEIGHT
        );
      return ISSUER_ROW_HEIGHT;
    },
    [display, measured, runsHeights, hasSignal],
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

  // The box follows window resizes and height changes of bars above it (the initial fit ran above).
  useLayoutEffect(() => {
    const fit = () => {
      const element = box.current;
      if (!element) return;
      const next = readBoxHeight(element, BOTTOM_GAP, MIN_BOX_HEIGHT);
      setBoxHeight((held) => (held === next ? held : next));
    };
    window.addEventListener("resize", fit);
    // Anything drawn above the wrapper (legend, notice, filter bar as it wraps) moves its top.
    const resizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(fit);
    if (box.current) resizes?.observe(box.current);
    const table = box.current?.querySelector("table");
    if (table) resizes?.observe(table);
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
  }, [capped, completeness, display.length, view]); // track layout, filter bar, and view changes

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
      mark,
      toggleRow: (id) => {
        setExpanded((held) => toggled(held, id));
      },
    }),
    [groupOf, hasSignal, completeness, signalState, pin, mark],
  );
  const toggleGroup = (l1: string) => {
    setCollapsed((held) => toggled(held, l1));
  };
  const columns = useMemo(
    () => libraryColumns(cellRender(context, load), view),
    [context, load, view],
  );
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
    start: rowWindow.start,
    end: rowWindow.end,
  });

  return (
    <>
      {capped ? (
        <p role="status" className="m-0 text-small text-text-small-strong">
          Showing the first {MAX_WINDOW_ROWS.toLocaleString("en-US")} rows. Narrow the filters to
          see the rest.
        </p>
      ) : null}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Segmented
          label="Library table view"
          current={view}
          onSelect={(next) => {
            if (next !== "metrics" && next !== "status") return;
            setView(next);
            if (sort && !inView(next, sort.column)) setSort(null);
          }}
          segments={[
            { key: "metrics", label: "Credit metrics" },
            { key: "status", label: "Status & schedule" },
          ]}
        />
        {view === "metrics" ? (
          <p className="m-0 text-caption text-text-small-strong">Metric changes are YoY</p>
        ) : completeness ? (
          <StageBadgeLegend />
        ) : null}
      </div>
      <div className="relative min-w-0">
        <div
          ref={setBox}
          role="region"
          aria-label="Library"
          // The grid inside is the one tab stop (Home and End act on it); a second stop here would repeat its name.
          style={{
            height: boxHeight,
            ...(measured.pinned > 0 ? { scrollPaddingLeft: measured.pinned } : {}),
          }}
          // Scroll anchoring would move scrollTop when the spacers change; the window owns it.
          className='min-w-0 overflow-auto outline-focus-ring [overflow-anchor:none] [&_tbody_tr:has([role="rowheader"]_button[aria-expanded])]:cursor-pointer [&_tbody_tr:has([role="rowheader"]_button[aria-expanded]):hover]:bg-surface-subtle/50 [&_table:focus-visible]:outline-2 [&_table:focus-visible]:outline-focus-ring'
          {...keys}
        >
          {/* Keep the scroll range while the spacers and React Aria's rows commit separately. */}
          <div style={{ minHeight: rowWindow.contentHeight }}>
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
        </div>
      </div>
    </>
  );
}
