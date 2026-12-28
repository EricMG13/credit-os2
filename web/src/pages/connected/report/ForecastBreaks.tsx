import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import type { ReactNode } from "react";
import { useForecastWidth } from "../visuals/useForecastWidth";
import { cx } from "@/utils/cx";
import { moduleName } from "../api";
import { evidencePath, unitLabel, type OutputEntry } from "../publishedReport";
import type { ReportView } from "../reportView";
import {
  drawnCellText,
  drawnGapReason,
  drawnGapText,
  wroteGap,
  cellsOf,
  absentText,
  cp1LiquidityFallback,
  covenantTests,
  fundingGap,
  NOT_STATED_IN_ROW,
  writtenLiquiditySeries,
  type MeasureRead,
  type MeasureCell,
  type ScheduleYear,
} from "./forecastData";
import { record, word } from "../visuals/visualData";
import { gapLine } from "./gapLine";
import { ForecastGapChip, ModuleGap } from "./ForecastGaps";
import {
  GapSlot,
  LINE as MARK_LINE,
  Measured,
  niceAxis,
  SIZE,
  textWidth,
  wrap,
} from "./leads/kit/marks";
import { gapSlotHeight } from "./leads/kit/marks/GapSlot";
import { XScrollFrame, YGrid } from "./leads/kit/marks/parts";
import { moduleSource } from "./overview/figureData";
import { amount } from "../visuals/visualData";
import { cellWord, gapReading, stressNoteText } from "./overview/notes";
import {
  downsideNotes,
  downsidePanels,
  stressLabel,
  type DownsidePanel,
} from "./overview/stressData";
import { Figure, Tile } from "./overview/Tile";
import { PublishedSource } from "./PublishedTrace";
import {
  downsideReferences,
  referencesFor,
  levelLabel,
  referenceCaption,
  nearestReference,
  reachedReference,
  proFormaMark,
  isFractionMeasure,
  type DownsideReference,
} from "./downsideReferences";
import type { ForecastSource } from "./ForecastRecord";

/** The maturity schedule as the page reads it, with the reason when there is none. */
export type BreaksSchedule = {
  years: ScheduleYear[];
  offAxis: ScheduleYear[];
  unit?: string;
  reason: string | null;
  entry?: OutputEntry;
  trace?: ReactNode;
};

function Part({
  title,
  detail,
  trace,
  children,
}: {
  title: string;
  detail?: string;
  trace?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      aria-label={title}
      data-trace-item={trace ? true : undefined}
      className="grid min-w-0 gap-2 border-t border-border-hairline pt-3"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="grid min-w-0 gap-0.5">
          <h4 className="text-small font-medium text-text-primary">{title}</h4>
          {detail && <p className="text-caption text-text-small-strong">{detail}</p>}
        </div>
        {trace}
      </div>
      {children}
    </section>
  );
}

function rowTrace(
  folder: string,
  entry: OutputEntry | undefined,
  line: number | undefined,
  name: string,
  linkLabel = `Source for ${name}`,
) {
  if (!entry) return undefined;
  return (
    <PublishedSource href={evidencePath(folder, entry, line)} name={name} linkLabel={linkLabel}>
      View source
    </PublishedSource>
  );
}

function FundingGapPart({ view, folder }: { view: ReportView; folder: string }) {
  const { gaps, looked } = fundingGap(view);
  if (!gaps.length)
    return (
      <Part title="Funding gap">
        <ModuleGap>{looked.join(" ")}</ModuleGap>
      </Part>
    );
  return (
    <Part title="Funding gap">
      <ul className="grid gap-3">
        {gaps.map((gap) => (
          <li data-trace-item key={gap.module} className="grid gap-1">
            <div className="flex items-start justify-between gap-2">
              <span className="text-caption text-text-small-strong">{gapLine(gap)}</span>
              {rowTrace(folder, gap.entry, gap.line, `${gap.name}'s ${gap.label}`)}
            </div>
            <dl className="flex flex-wrap gap-x-5 gap-y-1">
              {gap.figures.map((figure) => (
                <div key={figure.header || figure.text} className="grid gap-0.5">
                  {figure.header && (
                    <dt className="text-caption text-text-tertiary">{figure.header}</dt>
                  )}
                  <dd>
                    {/* A figure is drawn as written; only a row that states none is a gap. */}
                    {figure.text === NOT_STATED_IN_ROW ? (
                      <ForecastGapChip>{figure.text}</ForecastGapChip>
                    ) : (
                      <Figure className="text-h4">{displayNumber(figure.text, gap.unit)}</Figure>
                    )}
                  </dd>
                </div>
              ))}
            </dl>
            {gap.notes.map((note) => (
              <p key={note} className="text-caption text-text-small-strong">
                {note}
              </p>
            ))}
          </li>
        ))}
      </ul>
    </Part>
  );
}

type ColumnItem = {
  key: string;
  label: string;
  text: string;
  value: number | null;
  reason?: string;
  trace?: ReactNode;
};

/** A gap's drawn words, then its recorded reason as the reader rule draws it, when it has one. */
const reasoned = (text: string, reason = "") => {
  const why = drawnGapReason(reason);
  if (!text) return why;
  return why ? `${text}: ${why}` : text;
};

/** A cell as the page draws it: a value as written, a gap with its reason rule. */
const drawnCell = (cell: { text: string; reason: string | null }) =>
  wroteGap(cell) ? drawnGapText(cell.text) : drawnCellText(cell.text);

const COL_FALLBACK = 360;
const COL_PLOT = 112;
const COL_TOP = 22;
const COL_RIGHT = 6;
const COL_BREAK = 26;
const COL_GAP_MIN = 22;
const COL_THIN = 2;

function columnNeed(item: ColumnItem) {
  const valNeed = item.value !== null ? textWidth(item.text, SIZE.value) : 0;
  const gapNeed =
    item.value === null
      ? Math.min(132, Math.max(68, textWidth(reasoned(item.text, item.reason), SIZE.tick) / 2 + 20))
      : 0;
  const lines = wrap(item.label, Math.max(88, valNeed, gapNeed), SIZE.tick);
  const labelNeed = Math.max(...lines.map((line) => textWidth(line, SIZE.tick)));
  return Math.max(52, valNeed + 10, gapNeed + 8, labelNeed + 10);
}

function columnLayout(dated: ColumnItem[], offAxis: ColumnItem[], width: number) {
  const all = [...dated, ...offAxis];
  const values = all.flatMap((item) => item.value ?? []);
  const axis = niceAxis(values, { zero: true });
  const from = Math.max(24, ...axis.ticks.map((tick) => textWidth(tick.label, SIZE.tick))) + 10;
  const split = dated.length > 0 && offAxis.length > 0;
  const needDated = Math.max(0, ...dated.map(columnNeed));
  const needOff = Math.max(0, ...offAxis.map(columnNeed));
  const canvasWidth = Math.max(
    width,
    Math.ceil(
      from +
        COL_RIGHT +
        (split ? COL_BREAK : 0) +
        dated.length * needDated +
        offAxis.length * needOff,
    ),
  );
  const to = canvasWidth - COL_RIGHT;
  const room = to - from - (split ? COL_BREAK : 0);
  const even = room / Math.max(1, all.length);
  const maxOff = offAxis.length ? (room - dated.length * needDated) / offAxis.length : 0;
  const offSlot = offAxis.length ? Math.min(maxOff, Math.max(even, needOff)) : 0;
  const datedSlot = dated.length ? (room - offAxis.length * offSlot) / dated.length : 0;
  const gaps = all.map((item, at) => {
    if (item.value !== null) return null;
    const slotWidth = at >= dated.length ? offSlot : datedSlot;
    const gapWidth = Math.min(132, Math.max(36, slotWidth - 8));
    const text = reasoned(item.text, item.reason);
    return { width: gapWidth, height: gapSlotHeight(gapWidth, COL_GAP_MIN, text), text };
  });
  const maxGap = Math.max(0, ...gaps.map((gap) => gap?.height ?? 0));
  const zeroRatio = axis.end / Math.max(1e-9, axis.end - axis.start);
  const plotTop = maxGap > 0 && zeroRatio <= 0 ? COL_TOP + maxGap + 8 : COL_TOP;
  const plotHeight =
    maxGap > 0 && zeroRatio > 0
      ? Math.max(COL_PLOT, Math.ceil((maxGap + 8) / zeroRatio))
      : COL_PLOT;
  const plotBottom = plotTop + plotHeight;
  const y = (value: number) => axis.place(value, plotBottom, plotTop);
  const zero = y(0);
  const labelTop = plotBottom + (values.some((value) => value < 0) ? 30 : 18);
  const barWidth = Math.min(36, (dated.length ? datedSlot : offSlot) * 0.62);
  const columns = all.map((item, at) => {
    const off = at >= dated.length;
    const slotWidth = off ? offSlot : datedSlot;
    const start = off
      ? from + dated.length * datedSlot + (split ? COL_BREAK : 0) + (at - dated.length) * offSlot
      : from + at * datedSlot;
    const centre = start + slotWidth / 2;
    const labelLines = wrap(item.label, Math.max(1, slotWidth - 6), SIZE.tick);
    const span = item.value === null ? 0 : Math.abs(y(item.value) - zero);
    const barHeight = item.value === null || item.value === 0 ? 0 : Math.max(COL_THIN, span);
    return { item, off, centre, labelLines, barHeight, gap: gaps[at] ?? null };
  });
  const maxLines = Math.max(1, ...columns.map((col) => col.labelLines.length));
  return {
    canvasWidth,
    height: labelTop + (maxLines - 1) * MARK_LINE + 8,
    from,
    to,
    plotTop,
    zero,
    labelTop,
    barWidth,
    breakAt: split ? from + dated.length * datedSlot + COL_BREAK / 2 : null,
    ticks: axis.ticks.map((tick) => ({ value: tick.value, label: tick.label, at: y(tick.value) })),
    columns,
  };
}

/**
 * The same figures as one row each, for a column too narrow for the column chart: the label, a
 * bar on the shared zero-based scale and the amount as written, wrapping and never clipped. A
 * period off the axis sits under a dashed rule, as its column sits past the axis break.
 */
function ColumnRows({
  dated,
  offAxis,
  reading,
}: {
  dated: ColumnItem[];
  offAxis: ColumnItem[];
  reading: string;
}) {
  const most = Math.max(0, ...[...dated, ...offAxis].map((item) => item.value ?? 0));
  const row = (item: ColumnItem, off: boolean) => {
    const value = item.value;
    return (
      <li
        key={item.key}
        data-period={item.label}
        className={cx(
          "grid grid-cols-[minmax(0,6rem)_minmax(0,1fr)] items-center gap-x-2 gap-y-0.5",
          off && "mt-1 border-t border-dashed border-border-hairline pt-1.5",
        )}
      >
        <span data-part="label" className="text-caption text-text-small-strong">
          {item.label}
        </span>
        {value === null ? (
          <ForecastGapChip>{reasoned(item.text, item.reason)}</ForecastGapChip>
        ) : (
          <span className="flex min-w-0 items-center gap-2">
            <span className="h-3 min-w-0 flex-1 rounded-ds-xs bg-surface-subtle">
              <span
                data-bar={item.label}
                {...(off ? { "data-off-axis": "" } : {})}
                className={cx(
                  "block h-full rounded-ds-xs bg-chart-2",
                  off && "border border-text-tertiary",
                )}
                style={{ width: `${String(most > 0 ? (Math.max(0, value) / most) * 100 : 0)}%` }}
              />
            </span>
            <span data-part="value" className="font-mono text-caption text-text-primary">
              {item.text}
            </span>
          </span>
        )}
      </li>
    );
  };
  return (
    <ul aria-label={reading} data-layout="rows" className="grid gap-1.5">
      {dated.map((item) => row(item, false))}
      {offAxis.map((item, at) => row(item, at === 0 && dated.length > 0))}
    </ul>
  );
}

/** Vertical column chart on a shared zero-based Y-axis with chronological periods on the X-axis. */
function ColumnFigure({
  dated,
  offAxis = [],
  ariaTitle,
  unit,
  scrollLabel,
  rowsWhenNarrow = false,
}: {
  dated: ColumnItem[];
  offAxis?: ColumnItem[];
  ariaTitle: string;
  unit?: string;
  scrollLabel: string;
  /** Draw rows instead of a sideways scroll when the columns do not fit the box. */
  rowsWhenNarrow?: boolean;
}) {
  const all = [...dated, ...offAxis];
  const traced = all.filter((item) => item.trace !== undefined);
  if (all.every((item) => item.value === null)) {
    return (
      <ul className="grid gap-1.5">
        {all.map((item) => (
          <li
            key={item.key}
            data-trace-item={item.trace ? true : undefined}
            className="grid grid-cols-[minmax(0,5.5rem)_minmax(0,1fr)_auto] items-center gap-2"
          >
            <span className="font-mono text-caption text-text-small-strong">{item.label}</span>
            <ForecastGapChip>{reasoned(item.text, item.reason)}</ForecastGapChip>
            <span className="flex min-w-8 justify-end">{item.trace}</span>
          </li>
        ))}
      </ul>
    );
  }
  const reading = `${ariaTitle}${unit ? `, ${unitLabel(unit)}` : ""}: ${all
    .map(
      (item) =>
        `${item.label} ${item.value === null ? reasoned(item.text, item.reason) : item.text}`,
    )
    .join(", ")}.`;
  return (
    <>
      <Measured fallback={COL_FALLBACK}>
        {(width) => {
          const layout = columnLayout(dated, offAxis, width);
          const scrolls = layout.canvasWidth > width + 1;
          if (scrolls && rowsWhenNarrow)
            return <ColumnRows dated={dated} offAxis={offAxis} reading={reading} />;
          const b = layout.breakAt;
          return (
            <XScrollFrame scrolls={scrolls} label={scrollLabel}>
              <svg
                viewBox={`0 0 ${String(layout.canvasWidth)} ${String(layout.height)}`}
                width={scrolls ? layout.canvasWidth : "100%"}
                role="img"
                aria-label={reading}
                data-layout="columns"
                className="block"
              >
                <YGrid ticks={layout.ticks} from={layout.from} to={layout.to} />
                <path
                  d={
                    b === null
                      ? `M${String(layout.from)} ${String(layout.zero)}H${String(layout.to)}`
                      : `M${String(layout.from)} ${String(layout.zero)}H${String(b - 9)}M${String(b + 9)} ${String(layout.zero)}H${String(layout.to)}`
                  }
                  fill="none"
                  className="stroke-connector"
                />
                {b !== null && (
                  <>
                    {layout.zero > layout.plotTop + 9 && (
                      <line
                        x1={b}
                        x2={b}
                        y1={layout.plotTop}
                        y2={layout.zero - 9}
                        strokeDasharray="3 3"
                        className="stroke-border-hairline"
                      />
                    )}
                    <path
                      data-axis-break=""
                      d={`M${String(b - 8)} ${String(layout.zero + 7)} ${String(b - 1)} ${String(layout.zero - 7)}M${String(b + 1)} ${String(layout.zero + 7)} ${String(b + 8)} ${String(layout.zero - 7)}`}
                      strokeWidth="1.25"
                      fill="none"
                      className="stroke-text-tertiary"
                    />
                  </>
                )}
                {layout.columns.map(({ item, off, centre, labelLines, barHeight, gap }) => {
                  const x = centre - layout.barWidth / 2;
                  const val = item.value;
                  const rectY = val !== null && val < 0 ? layout.zero : layout.zero - barHeight;
                  const valueY =
                    val !== null && val < 0
                      ? layout.zero + barHeight + 13
                      : val === 0
                        ? layout.zero - 6
                        : rectY - 5;
                  const inset = off && barHeight > 0 ? 0.75 : 0;
                  return (
                    <g key={item.key} data-period={item.label}>
                      {gap ? (
                        <GapSlot
                          x={centre - gap.width / 2}
                          y={layout.zero - gap.height}
                          width={gap.width}
                          height={gap.height}
                          reason={gap.text}
                          text={gap.text}
                        />
                      ) : (
                        <>
                          <rect
                            data-bar={item.label}
                            data-value={val ?? undefined}
                            {...(off ? { "data-off-axis": "" } : {})}
                            x={x + inset}
                            y={rectY + inset}
                            width={Math.max(0, layout.barWidth - 2 * inset)}
                            height={Math.max(0, barHeight - 2 * inset)}
                            rx={Math.min(2, barHeight / 2, layout.barWidth / 2)}
                            strokeWidth={off ? 1.5 : 1}
                            className={off ? "fill-chart-2 stroke-text-tertiary" : "fill-chart-2"}
                          />
                          {val === 0 && (
                            <line
                              data-zero={item.label}
                              x1={x}
                              x2={x + layout.barWidth}
                              y1={layout.zero}
                              y2={layout.zero}
                              strokeWidth="2"
                              className="stroke-text-secondary"
                            />
                          )}
                          <text
                            data-part="value"
                            x={centre}
                            y={valueY}
                            textAnchor="middle"
                            fontSize={SIZE.value}
                            className="fill-text-primary font-mono"
                          >
                            {item.text}
                          </text>
                        </>
                      )}
                      <text
                        data-part="label"
                        x={centre}
                        y={layout.labelTop}
                        textAnchor="middle"
                        fontSize={SIZE.tick}
                        className="fill-text-small-strong font-body"
                      >
                        {labelLines.length <= 1
                          ? item.label
                          : labelLines.map((line, at) => (
                              <tspan
                                key={`${String(at)}-${line}`}
                                x={centre}
                                y={layout.labelTop + at * MARK_LINE}
                              >
                                {line}
                              </tspan>
                            ))}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </XScrollFrame>
          );
        }}
      </Measured>
      {traced.length > 0 && (
        <ul aria-label={`${ariaTitle} sources`} className="flex flex-wrap gap-x-4 gap-y-1">
          {traced.map((item) => (
            <li
              key={item.key}
              data-trace-item
              className="flex items-center gap-1 text-caption text-text-small-strong"
            >
              <span className="font-mono">{`${item.label}:`}</span>
              {item.trace}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function LiquidityPart({
  view,
  folder,
  liquidity,
  group,
  caseName,
  units,
  source,
}: {
  view: ReportView;
  folder: string;
  liquidity: MeasureRead;
  group: string | undefined;
  caseName: string;
  units?: string;
  source?: ForecastSource;
}) {
  const { measure } = liquidity;
  const cells: MeasureCell[] = measure ? cellsOf(measure, group) : [];
  const title = `Accessible liquidity, ${caseName}`;
  const hasValues = cells.some((cell) => cell.value !== null);
  const modelUnit = units ?? (word(record(record(view.models[0]).cashflow).units) || "");
  const written = !hasValues
    ? writtenLiquiditySeries(view.entries, group, caseName, modelUnit)
    : [];
  const writtenItems: ColumnItem[] = written.flatMap((item) => {
    const val = Number(item.exact);
    if (!Number.isFinite(val)) return [];
    const periodText = periodLabel(item.period);
    return [
      {
        key: `${item.period}-${String(item.line)}`,
        label: periodText,
        text: displayNumber(item.exact, item.unit, "table"),
        value: val,
        trace: rowTrace(
          folder,
          item.entry,
          item.line,
          `${moduleName("CP-2G")} accessible liquidity, ${periodText}`,
        ),
      },
    ];
  });
  if (writtenItems.length > 0) {
    const writtenUnit = written[0]?.unit ?? modelUnit;
    return (
      <Part
        title={title}
        detail={`As written · ${moduleName("CP-2G")}${writtenUnit ? ` · ${unitLabel(writtenUnit)}` : ""}`}
      >
        <ColumnFigure
          ariaTitle={title}
          unit={writtenUnit}
          scrollLabel="Accessible liquidity figure, scrolls sideways"
          dated={writtenItems}
        />
      </Part>
    );
  }
  const stated = !hasValues ? cp1LiquidityFallback(view.entries) : null;
  const statedValue = stated ? Number(stated.accessible) : NaN;
  const historicalReference =
    stated && Number.isFinite(statedValue)
      ? (() => {
          const shown = displayNumber(stated.accessible, stated.unit, "table");
          const periodText = stated.period ? periodLabel(stated.period) : "Latest reported";
          return (
            <div
              data-trace-item
              className="flex flex-wrap items-center justify-between gap-2 rounded-ds-sm border border-border-hairline bg-surface-subtle px-3 py-2 text-caption text-text-small-strong"
            >
              <span>
                {`Latest stated historical accessible liquidity (${moduleName("CP-1")} · ${periodText}): `}
                <span className="font-mono font-medium text-text-primary">{shown}</span>
              </span>
              {rowTrace(
                folder,
                stated.entry,
                stated.line,
                `${moduleName("CP-1")} accessible liquidity, ${periodText}`,
              )}
            </div>
          );
        })()
      : null;
  if (!measure || !cells.length)
    return (
      <Part title={title}>
        <ModuleGap>{absentText(liquidity, caseName)}</ModuleGap>
        {historicalReference}
      </Part>
    );
  return (
    <Part title={title} detail={`By forecast year, as the model publishes it · ${measure.label}`}>
      <ColumnFigure
        ariaTitle={title}
        scrollLabel="Accessible liquidity figure, scrolls sideways"
        dated={cells.map((cell) => ({
          key: cell.period,
          label: cell.period,
          text: cell.value === null ? cell.display || "n.a." : cell.display,
          value: cell.value,
          reason: cell.reason,
          trace: source?.(`${measure.label}, ${cell.period}`, {
            case: caseName,
            rawGroup: group,
            row: measure.label,
            period: cell.period,
          }),
        }))}
      />
      {historicalReference}
    </Part>
  );
}

function SchedulePart({ schedule, folder }: { schedule: BreaksSchedule; folder: string }) {
  const years = [...schedule.years].sort((a, b) => a.year - b.year);
  if (!years.length && !schedule.offAxis.length)
    return (
      <Part title="Debt maturing">
        <ModuleGap entry={schedule.entry}>
          {schedule.reason ?? "The maturity schedule states no amount."}
        </ModuleGap>
      </Part>
    );
  const toItem = (item: ScheduleYear): ColumnItem => {
    const text = drawnCell(item.cell ?? { text: "", reason: null });
    return {
      key: item.key,
      label: item.label,
      text,
      value: item.cell?.value ?? null,
      reason: text ? undefined : (item.cell?.reason ?? undefined),
      trace: rowTrace(folder, schedule.entry, item.line, `debt maturing, ${item.label}`),
    };
  };
  return (
    <Part
      title="Debt maturing"
      detail={`${moduleName("CP-1")}'s schedule, as written${schedule.unit ? ` · ${unitLabel(schedule.unit)}` : ""}`}
      trace={schedule.trace}
    >
      <ColumnFigure
        ariaTitle="Debt maturing"
        unit={schedule.unit}
        scrollLabel="Debt maturing figure, scrolls sideways"
        rowsWhenNarrow
        dated={years.map(toItem)}
        offAxis={schedule.offAxis.map(toItem)}
      />
    </Part>
  );
}

/**
 * A covenant test drawn as value against limit: the current figure as a solid mark and the
 * level as a dashed mark (ruling R1: two marks on one scale, no fill from
 * zero), on the test's own scale. Position only: the figures are the words under it, as the module
 * writes them. A current figure the module does not give draws the level alone.
 */
function LimitBar({ current, level }: { current: number | null; level: number }) {
  // Room past the larger of the two, so the level's mark never sits on the track's end.
  const most = Math.max(level, current ?? 0) * 1.15;
  const at = (value: number) => `${String(Math.round((value / most) * 1000) / 10)}%`;
  return (
    <span
      aria-hidden="true"
      data-limit-bar=""
      className="relative my-1 block h-2 rounded-ds-full bg-surface-subtle"
    >
      {current !== null && (
        <span
          data-current={at(current)}
          className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-ds-full border-2 border-surface-card bg-text-primary"
          style={{ left: at(current) }}
        />
      )}
      <span
        data-level={at(level)}
        className="absolute -inset-y-1 border-l-2 border-dashed border-text-primary"
        style={{ left: at(level) }}
      />
    </span>
  );
}

function CovenantPart({ view, folder }: { view: ReportView; folder: string }) {
  const { tests, reason, source } = covenantTests(view);
  const name = moduleName("CP-4");
  if (!tests.length)
    return (
      <Part title="Covenant tests">
        <ModuleGap entry={source.entry}>{reason ?? `${name} states no covenant test.`}</ModuleGap>
      </Part>
    );
  const table = source.state === "ready" ? source.table : undefined;
  return (
    <Part title="Covenant tests" detail={`As ${name} writes them`}>
      <ul className="grid gap-3">
        {tests.map((test, at) => (
          <li data-trace-item key={`${test.label}-${String(at)}`} className="grid gap-0.5">
            <span className="flex items-start justify-between gap-2">
              <span className="text-small font-medium text-text-primary">{test.label}</span>
              {rowTrace(
                folder,
                source.entry,
                table?.rowLines?.[at] ?? (table ? table.line : undefined),
                `the ${test.label} test`,
              )}
            </span>
            {/* Drawn only where both sit on a scale from zero; else the words alone. */}
            {test.threshold.value !== null &&
              test.threshold.value > 0 &&
              (test.current.value === null || test.current.value >= 0) && (
                <LimitBar current={test.current.value} level={test.threshold.value} />
              )}
            {/* Each cell as the module writes it; its unit column once, joined to no figure. */}
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-text-small-strong">
              <span>
                Level{" "}
                {test.threshold.value === null ? (
                  <ForecastGapChip>{drawnCell(test.threshold)}</ForecastGapChip>
                ) : (
                  <Figure className="text-mono">{drawnCell(test.threshold)}</Figure>
                )}
              </span>
              <span>
                Current{" "}
                {test.current.value === null ? (
                  <ForecastGapChip>{drawnCell(test.current)}</ForecastGapChip>
                ) : (
                  <Figure className="text-mono">{drawnCell(test.current)}</Figure>
                )}
              </span>
              {test.headroom && (
                <span>
                  Headroom <Figure className="text-mono">{test.headroom}</Figure>
                </span>
              )}
              {test.unit && <span>{`Unit ${unitLabel(test.unit)}`}</span>}
              {test.direction && <span>{test.direction}</span>}
            </span>
          </li>
        ))}
      </ul>
      <p className="text-caption text-text-small-strong">
        Each scale has two marks: the solid dot is where the test stands now, the dashed line is its
        level; the words under it carry the figures and the module&apos;s headroom.
      </p>
      <p className="text-caption text-text-small-strong">
        This forecast&apos;s figures are not set against the covenant tests above.
      </p>
    </Part>
  );
}

const ROW = 27;
/** A panel's title row: tall enough for the measure's trace control at its right. */
const HEAD = 34;
const NAMES = 104;
const LABEL = 56;
const GUTTER = 12;
const LINE = 14;
const lead = (text: string) => stressLabel(text).split(" (")[0] ?? text;

/** A cell as the reading says it: its own words, a stated gap as its gap word. */
function cellReading(cell: DownsidePanel["cells"][number] | undefined) {
  if (!cell) return "";
  return cell.value === null && (cell.reason !== null || !cell.text.trim())
    ? gapReading(cell.text)
    : drawnCell(cell);
}

/** A name broken into lines of at most `chars` characters, at spaces; a longer word is broken. */
function wrapName(text: string, chars: number): string[] {
  const lines: string[] = [];
  for (const word of text.split(/\s+/u).filter(Boolean)) {
    const last = lines.at(-1);
    if (last !== undefined && last.length + 1 + word.length <= chars) {
      lines[lines.length - 1] = `${last} ${word}`;
      continue;
    }
    for (let at = 0; at < word.length; at += chars) lines.push(word.slice(at, at + chars));
  }
  return lines.length ? lines : [""];
}

/** The stress scenarios as one small multiple: a row per scenario, a panel per measure, each
 * panel one scale from zero shared by every scenario. Panels sit side by side where they fit and
 * stack where the tile is narrow. */
function StressMultiple({
  cases,
  panels,
  traces,
  levels,
}: {
  levels: readonly DownsideReference[];
  cases: { id: string; name: string; control: boolean }[];
  panels: DownsidePanel[];
  /** Each panel's source control, in panel order. */
  traces: ReactNode[];
}) {
  const { ref, width } = useForecastWidth(400);
  const references = panels.map(({ measure }) => referencesFor(measure, levels));
  const hasReferences = references.some((items) => items.length > 0);
  const across = !hasReferences && (width - NAMES) / panels.length >= 150 ? panels.length : 1;
  // Stacked panels leave room for whole scenario names.
  const names = across === 1 ? Math.min(168, Math.round(width * 0.4)) : NAMES;
  const room = (width - names - GUTTER * across) / across;
  // Whole names, wrapped: a row grows to hold its name's lines.
  const lines = cases.map((item) => wrapName(item.name, Math.max(4, Math.floor(names / 6.5))));
  const distances = panels.map((panel, index) =>
    panel.cells.map((cell) =>
      cell.value === null
        ? ""
        : nearestReference(cell.value, references[index] ?? [], panel.measure),
    ),
  );
  const notes = distances.map((panel) =>
    panel.map((value) => (value ? wrapName(value, Math.max(6, Math.floor(room / 6.5))) : [])),
  );
  const heights = lines.map(
    (name, row) =>
      Math.max(ROW, name.length * LINE + 14) +
      LINE * Math.max(0, ...notes.map((panel) => panel[row]?.length ?? 0)),
  );
  const offsets = heights.map((_, row) => heights.slice(0, row).reduce((sum, h) => sum + h, 0));
  const block = HEAD + heights.reduce((sum, h) => sum + h, 0) + 8;
  const height = Math.ceil(panels.length / across) * block;
  const reading = cases
    .map(
      (item, at) =>
        `${item.name}: ${panels
          .map((panel, index) =>
            [panel.measure, cellReading(panel.cells[at]), distances[index]?.[at]]
              .filter(Boolean)
              .join(" "),
          )
          .join(", ")}`,
    )
    .join(". ");
  return (
    <div ref={ref} className="relative min-w-0">
      <svg
        role="img"
        aria-label={`Point-in-time stress. ${reading}.`}
        width={width}
        height={height}
        viewBox={`0 0 ${String(width)} ${String(height)}`}
        className="block h-auto w-full"
      >
        {panels.map((panel, index) => {
          const top = Math.floor(index / across) * block;
          const left = names + GUTTER + (index % across) * (room + GUTTER);
          // The bars leave room for their figures, so no figure runs past its panel.
          const bars = Math.max(40, room - LABEL);
          const linesForPanel = references[index] ?? [];
          const referenceValues = [
            ...linesForPanel.map(({ value }) => value),
            ...panel.cells.flatMap(({ text }) => proFormaMark(panel.measure, text)?.value ?? []),
          ];
          const min = Math.min(panel.min, ...referenceValues);
          const max = Math.max(panel.max, ...referenceValues);
          const span = max - min || 1;
          const at = (value: number) => left + ((value - min) / span) * bars;
          return (
            <g key={panel.measure}>
              {/* Stacked panels have the full width for their title, above the names. */}
              <text
                x={across === 1 ? 0 : left}
                y={top + 21}
                className="fill-text-small-strong text-caption"
              >
                {panel.measure}
              </text>
              {(across === 1 || index % across === 0) &&
                cases.map((item, row) => (
                  <text
                    key={item.id}
                    y={
                      top +
                      HEAD +
                      (offsets[row] ?? 0) +
                      ((heights[row] ?? ROW) - (lines[row]?.length ?? 1) * LINE) / 2 +
                      11
                    }
                    className={cx(
                      "text-caption",
                      item.control ? "fill-text-small-strong" : "fill-text-primary",
                    )}
                  >
                    {(lines[row] ?? []).map((line, at) => (
                      <tspan key={at} x="0" dy={at ? LINE : 0}>
                        {line}
                      </tspan>
                    ))}
                  </text>
                ))}
              <line
                x1={at(0)}
                x2={at(0)}
                y1={top + HEAD}
                y2={top + block - 6}
                className="stroke-border-container"
              />
              {linesForPanel.map((level) => (
                <line
                  key={level.line}
                  data-reference={level.label}
                  data-reference-value={level.exact}
                  x1={at(level.value)}
                  x2={at(level.value)}
                  y1={top + HEAD}
                  y2={top + block - 6}
                  strokeDasharray="3 3"
                  className="stroke-text-secondary"
                >
                  <title>{levelLabel(level, panel.measure)}</title>
                </line>
              ))}
              {panel.cells.map((cell, row) => {
                const secondary = notes[index]?.[row] ?? [];
                const bandHeight = (heights[row] ?? ROW) - secondary.length * LINE;
                const y = top + HEAD + (offsets[row] ?? 0) + (bandHeight - 16) / 2;
                if (cell.value === null)
                  return (
                    <text key={row} x={left} y={y + 13} className="fill-gap-text text-caption">
                      {cellWord(cell)}
                    </text>
                  );
                // Zero is a tick on the zero line; any other figure is a bar of at least 3px on its
                // own side of the line, so a small figure never reads as zero.
                const mark = proFormaMark(panel.measure, cell.text);
                const zero = cell.value === 0;
                const size = zero ? 0 : Math.max(3, Math.abs(at(cell.value) - at(0)));
                const from = cell.value < 0 ? at(0) - size : at(0);
                const end = cell.value < 0 ? at(0) : at(0) + size;
                return (
                  <g key={row}>
                    {zero ? (
                      <rect
                        data-zero={`${panel.measure} ${cell.text}`}
                        x={at(0) - 1}
                        y={y - 2}
                        width="2"
                        height="20"
                        className="fill-text-secondary"
                      />
                    ) : (
                      <rect
                        data-bar={`${panel.measure} ${cell.text}`}
                        x={from}
                        y={y}
                        width={size}
                        height="16"
                        rx="2"
                        className={
                          cases[row]?.control
                            ? "fill-text-tertiary"
                            : reachedReference(cell.value, linesForPanel)
                              ? "fill-error-mark"
                              : "fill-error-edge"
                        }
                      />
                    )}
                    {mark && (
                      <circle
                        cx={at(mark.value)}
                        cy={y + 8}
                        r="4"
                        data-pro-forma={mark.label}
                        className="fill-surface-card stroke-text-primary"
                      >
                        <title>{`Pro forma ${mark.label}`}</title>
                      </circle>
                    )}
                    <text
                      x={Math.max(end + 4, mark ? at(mark.value) + 6 : 0)}
                      y={y + 12}
                      className="fill-text-primary font-mono text-caption"
                    >
                      {lead(drawnCellText(cell.text))}
                    </text>
                    {secondary.map((line, at) => (
                      <text
                        key={at}
                        x={left}
                        y={y + 27 + at * LINE}
                        className="fill-text-small-strong text-caption"
                      >
                        {line}
                      </text>
                    ))}
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
      {/* Stacked panels: each measure's trace at the right of its own title. */}
      {across === 1 &&
        panels.map((panel, index) => (
          <span
            key={panel.measure}
            className="absolute right-0 flex"
            style={{ top: `${String(index * block + 1)}px` }}
          >
            {traces[index]}
          </span>
        ))}
      {/* Side by side, a title has no room beside it: the traces are listed under the drawing. */}
      {across > 1 && (
        <ul aria-label="Stressed measures" className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
          {panels.map((panel, index) => (
            <li
              key={panel.measure}
              className="flex items-center gap-1 text-caption text-text-small-strong"
            >
              {panel.measure}
              {traces[index]}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function compactFractions(panel: DownsidePanel): DownsidePanel {
  if (!isFractionMeasure(panel.measure)) return panel;
  const cells = panel.cells.map((cell) => {
    const value = amount(cell.text);
    return value === null
      ? cell
      : { ...cell, value, text: displayNumber(cell.text, "fraction", "inline") };
  });
  const values = cells.flatMap(({ value }) => value ?? []);
  return { ...panel, cells, min: Math.min(0, ...values), max: Math.max(0, ...values) };
}

function StressPart({ view, folder }: { view: ReportView; folder: string }) {
  const name = moduleName("CP-2A");
  const { entry, reason } = moduleSource(view, "CP-2A", name);
  if (!entry || reason)
    return (
      <Part title="Point-in-time stress">
        <ModuleGap entry={entry}>{reason ?? `${name} did not run in this run.`}</ModuleGap>
      </Part>
    );
  const data = downsidePanels(entry);
  if (!data)
    return (
      <Part title="Point-in-time stress">
        <ModuleGap
          entry={entry}
        >{`${name} states no stressed metric that can be drawn.`}</ModuleGap>
      </Part>
    );
  const levels = downsideReferences(entry);
  const pictured = levels.flatMap((level) => {
    const on = data.panels.find(({ measure }) => referencesFor(measure, [level]).length > 0);
    return on ? [{ level, measure: on.measure }] : [];
  });
  const assumptions = (downsideNotes(entry) ?? []).map(({ lead, text }) => `${lead}${text}`);
  const limitations = data.panels.flatMap((panel) =>
    panel.cells.flatMap((cell, index) => {
      const label = `${data.cases[index]?.name ?? ""}, ${panel.measure}`;
      const words =
        stressNoteText(cell) ??
        (cell.value !== null && lead(cell.text) !== cell.text ? cell.text : null);
      return words !== null ? [`${label}: ${words}`] : [];
    }),
  );
  return (
    <Part
      title="Point-in-time stress"
      detail="Downside scenarios and their recorded reference levels"
      trace={
        <PublishedSource
          href={evidencePath(folder, entry, data.line)}
          name="Point-in-time stress"
          linkLabel="Source for point-in-time stress"
          context={{
            heading: "Point-in-time stress",
            statement: "",
            details: [],
            notes: { basis: assumptions, limitations },
          }}
        >
          View source
        </PublishedSource>
      }
    >
      <div role="group" aria-label="Point-in-time stress" className="grid gap-2">
        {pictured.length > 0 && (
          <div aria-label="Downside reference levels" className="grid gap-1">
            {pictured.map(({ level, measure }) => (
              <div
                key={level.line}
                data-trace-item
                className="flex min-w-0 items-center gap-2 text-caption"
              >
                <span
                  aria-hidden="true"
                  className="w-4 flex-none border-t border-dashed border-text-secondary"
                />
                <span className="flex-1">{referenceCaption(level, measure)}</span>
                {rowTrace(folder, entry, level.line, level.label)}
              </div>
            ))}
          </div>
        )}
        <StressMultiple
          cases={data.cases}
          panels={data.panels.map(compactFractions)}
          levels={levels}
          traces={data.panels.map((panel) =>
            // The measure's own matrix row; where the table records none, the table, named so.
            panel.line === undefined
              ? rowTrace(
                  folder,
                  entry,
                  data.line,
                  `stress, ${panel.measure}`,
                  `Source table for stress, ${panel.measure}`,
                )
              : rowTrace(folder, entry, panel.line, `stress, ${panel.measure}`),
          )}
        />
      </div>
    </Part>
  );
}

/**
 * What breaks, and when: the funding gap as the liquidity and refinancing modules state it; the
 * model's liquidity path and the maturity schedule, each as its own figure and never set against
 * each other; the covenant tests as the legal module writes them; then the point-in-time stress.
 * No module sentence is picked out to stand between them: the page says what it does, and links to
 * the forward model's own limitations.
 */
export function WhatBreaks({
  view,
  folder,
  liquidity,
  group,
  caseName,
  units,
  schedule,
  source,
  trace,
  showForecastLimitationsLink = true,
}: {
  view: ReportView;
  folder: string;
  liquidity: MeasureRead;
  group: string | undefined;
  caseName: string;
  units?: string;
  schedule: BreaksSchedule;
  source?: ForecastSource;
  trace?: ReactNode;
  showForecastLimitationsLink?: boolean;
}) {
  return (
    <Tile span={4} label="What breaks, and when" title="What breaks, and when" trace={trace}>
      <FundingGapPart view={view} folder={folder} />
      <LiquidityPart
        view={view}
        folder={folder}
        liquidity={liquidity}
        group={group}
        caseName={caseName}
        units={units}
        source={source}
      />
      <p className="grid gap-1 rounded-ds-sm border border-info-edge bg-info-fill p-3 text-caption text-info-text">
        <span>
          This page shows the model&apos;s liquidity and the maturity schedule apart; it does not
          set one against the other.
        </span>
        {showForecastLimitationsLink && (
          <a
            href="#modules/CP-2G"
            className="inline-flex min-h-8 w-fit items-center rounded-ds-xs font-medium underline underline-offset-2 outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2 max-[480px]:min-h-11"
          >
            {`${moduleName("CP-2G")}'s limitations`}
          </a>
        )}
      </p>
      <SchedulePart schedule={schedule} folder={folder} />
      <CovenantPart view={view} folder={folder} />
      <StressPart view={view} folder={folder} />
    </Tile>
  );
}
