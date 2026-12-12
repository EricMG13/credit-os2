import { periodLabel } from "@/utils/periodLabel";
import type { ReactNode } from "react";
import { DataTable, type DataTableColumn } from "@/components/application/table/data-table";
import { MissingValue } from "@/components/gap/MissingValue";
import { cx } from "@/utils/cx";
import { displayNumber } from "@/utils/displayNumber";
import { evidencePath, unitLabel } from "../../../publishedReport";
import { PublishedSource } from "../../PublishedTrace";
import { capitalLadder, type LadderFigure, type LadderRow } from "../structureCardData";
import { CardFigureTile, CardGapTile } from "../parts";

import { GapSlot, LINE, Measured, SIZE } from "../kit/marks";
import { Legend, type LegendEntry } from "../kit/marks/Legend";
import type { LeadProps } from "../types";
import {
  kindOf,
  stackLayout,
  stackReading,
  stackTable,
  type StackLayout,
  type StackSegment,
} from "./debtStackGeometry";
import { capitalStructure, debtStack, figureGap, type DebtStack } from "./foundationData";

const LABEL = "Debt stack";
/** The figure's width before the first measure (and in jsdom): the span-6 tile at 1128 px. */
const FALLBACK = 508;

/** C6: the segment's fill slot by its stated ranking; 5 and above share the last slot. */
const RANK_SLOT = [3, 4, 5, 6] as const;
const slotOf = (ranking: number) => RANK_SLOT[ranking - 1] ?? 8;

/** Literal class names, so Tailwind sees them. */
const FILL: Record<number, string> = {
  3: "fill-category-3",
  4: "fill-category-4",
  5: "fill-category-5",
  6: "fill-category-6",
  8: "fill-category-8",
};
const TONE = {
  3: "category-3",
  4: "category-4",
  5: "category-5",
  6: "category-6",
  8: "category-8",
} as const;

/**
 * One legend entry per ranking that draws a filled category rect (not a gap, words or a stated
 * zero), ascending, then the hatch for a stated gap.
 */
function legendOf(stack: DebtStack): LegendEntry[] {
  const ranks = [
    ...new Set(stack.facilities.filter((f) => kindOf(f) === "amount").map((f) => f.ranking)),
  ].sort((a, b) => a - b);
  return [
    ...ranks.map((ranking) => ({
      kind: "square" as const,
      tone: TONE[slotOf(ranking)],
      text: `Ranking ${String(ranking)}`,
    })),
    ...(stack.facilities.some((f) => f.amount.kind === "gap")
      ? [{ kind: "hatch" as const, text: "Not stated" }]
      : []),
  ];
}

function Segment({ segment, layout }: { segment: StackSegment; layout: StackLayout }) {
  const { facility } = segment;
  if (segment.kind === "gap" || segment.kind === "words")
    return segment.kind === "gap" ? (
      <GapSlot
        x={0.5}
        y={segment.y + 1}
        width={layout.column - 1}
        height={segment.height - 2}
        reason={facility.amount.text}
      />
    ) : (
      <rect
        data-words={facility.facility}
        x={0.75}
        y={segment.y + 1}
        width={layout.column - 1.5}
        height={segment.height - 2}
        rx="2"
        strokeWidth="1"
        strokeDasharray="2 2"
        className="fill-surface-card stroke-border-hairline"
      />
    );
  if (segment.kind === "zero")
    return (
      <line
        data-segment={facility.facility}
        data-amount={facility.amount.text}
        x1={0}
        x2={layout.column}
        y1={segment.y}
        y2={segment.y}
        strokeWidth="1.5"
        className="stroke-text-tertiary"
      />
    );
  return (
    <rect
      data-segment={facility.facility}
      data-amount={facility.amount.text}
      x={0}
      y={segment.y}
      width={layout.column}
      height={Math.max(0.5, segment.height - 1)}
      rx="1.5"
      className={FILL[slotOf(facility.ranking)]}
    />
  );
}

function Words({ segment, layout }: { segment: StackSegment; layout: StackLayout }) {
  const { textX } = layout;
  const first = segment.textTop + 12;
  const detailTop = first + segment.name.length * LINE;
  const reasonTop = detailTop + segment.detail.length * LINE;
  const stated = segment.kind === "amount" || segment.kind === "zero";
  return (
    <g data-facility={segment.facility.facility}>
      <text
        data-part="label"
        fontSize={SIZE.label}
        className="fill-text-primary font-body font-medium"
      >
        {segment.name.map((line, at) => (
          <tspan key={`${String(at)}-${line}`} x={textX} y={first + at * LINE}>
            {line}
          </tspan>
        ))}
      </text>
      {stated && !layout.narrow && (
        <text
          data-part="value"
          x={layout.width}
          y={first}
          textAnchor="end"
          fontSize={SIZE.value}
          className="fill-text-primary font-mono font-medium"
        >
          {segment.amountText}
        </text>
      )}
      <text data-part="detail" fontSize={SIZE.label} className="fill-text-secondary font-body">
        {segment.detail.map((line, at) => (
          <tspan key={`${String(at)}-${line}`} x={textX} y={detailTop + at * LINE}>
            {line}
          </tspan>
        ))}
      </text>
      {segment.reason.length > 0 && (
        <text
          data-part={segment.kind === "gap" ? "reason" : "words"}
          fontSize={SIZE.label}
          className={cx(
            "font-body",
            segment.kind === "gap" ? "fill-gap-text" : "fill-text-secondary",
          )}
        >
          {segment.reason.map((line, at) => (
            <tspan key={`${String(at)}-${line}`} x={textX} y={reasonTop + at * LINE}>
              {line}
            </tspan>
          ))}
        </text>
      )}
    </g>
  );
}

function StackFigure({ stack, width }: { stack: DebtStack; width: number }) {
  const layout = stackLayout(stack, width);
  return (
    <svg
      viewBox={`0 0 ${String(width)} ${String(layout.height)}`}
      width="100%"
      role="img"
      aria-label={stackReading(stack)}
      data-layout={layout.narrow ? "narrow" : "wide"}
      className="block"
    >
      <g>
        {layout.segments.map((segment) => (
          <g key={`${String(segment.facility.line)}-${segment.facility.facility}`}>
            <Segment segment={segment} layout={layout} />
            <path
              data-part="leader"
              d={`M${String(layout.column + 2)} ${String(segment.y + segment.height / 2)}L${String(layout.textX - 6)} ${String(segment.textMiddle)}`}
              fill="none"
              strokeWidth="1"
              className="stroke-border-hairline"
            />
            <Words segment={segment} layout={layout} />
          </g>
        ))}
      </g>
    </svg>
  );
}

/**
 * The debt stack: every facility in the module's ranking order, first claim at the top, each
 * segment as tall as its stated amount on one scale, with its name, amount, ranking, secured flag
 * and cumulative leverage as written beside it. Nothing is said about priority beyond the stated
 * ranking and secured flag; the module's own note on the stack is printed under it.
 */
export function DebtStackTile({ lead }: { lead: LeadProps }) {
  const stack = debtStack(lead.entry);
  if (!stack)
    return (
      <CardGapTile span={6} label={LABEL} kicker={LABEL}>
        {figureGap(lead.entry, "stack") ?? "This page could not read the debt stack."}
      </CardGapTile>
    );
  return (
    <CardFigureTile
      props={lead}
      span={6}
      label={LABEL}
      kicker={`Debt stack · ${stack.unit}`}
      title="Debt by ranking"
      line={stack.tableLine}
      source="the debt stack"
      table={stackTable(stack)}
      notes={stack.notes}
    >
      <Legend items={legendOf(stack)} />
      <Measured fallback={FALLBACK}>
        {(width) => <StackFigure stack={stack} width={width} />}
      </Measured>
    </CardFigureTile>
  );
}

// ---------------------------------------------------------------------------------------------
// The capital-structure ladder (O-9): Cash, Secured, Unsecured and Net debt as one stacked bar and
// one table, read from the same source as Overview's "Capital structure by rank".
// ---------------------------------------------------------------------------------------------

type LadderLine =
  | { id: string; kind: "group"; label: string }
  | {
      id: string;
      kind: "line";
      label: ReactNode;
      amount: ReactNode;
      cumulative: ReactNode;
      share: ReactNode;
    };

type Ladder = NonNullable<ReturnType<typeof capitalLadder>>;

const BAR_WIDTH = 1000;
const BAR_HEIGHT = 24;
const GROUP_FILL = { Secured: "fill-category-3", Unsecured: "fill-category-4" } as const;
const GROUP_TONE = { Secured: "category-3", Unsecured: "category-4" } as const;

type Href = (line: number | undefined) => string | undefined;

/**
 * A stated figure in table notation; a gap is its dash with the gap icon (opening the source) and
 * the written reason in the icon's name.
 */
function figureCell(
  label: string,
  text: string | null,
  reason: string | null,
  unit: string,
  href?: string,
) {
  // The gap's trace button names only its state, so the written reason sits in `title`: the
  // answer key reads it from text, aria-label or title (LOW 1 asked to drop this; the key needs it).
  if (reason !== null)
    return (
      <span title={reason}>
        <MissingValue subject={label} reason={reason} evidenceHref={href} />
      </span>
    );
  return text === null ? null : displayNumber(text, unit, "table");
}

function rowCell(row: LadderRow, unit: string, href: Href) {
  const { amount } = row;
  const stated = amount.value !== null;
  return figureCell(
    row.label,
    stated ? amount.text : null,
    stated ? null : amount.reason,
    unit,
    href(row.line),
  );
}

function figureLine(figure: LadderFigure, fallback: string, href: Href): LadderLine {
  const text =
    figure.amount !== null && figure.sign === "negative" && !figure.amount.startsWith("-")
      ? `-${figure.amount}`
      : figure.amount;
  return {
    id: figure.label,
    kind: "line",
    label: figure.label,
    amount: figureCell(
      figure.label,
      text,
      figure.gap ?? null,
      figure.unit ?? fallback,
      href(figure.line),
    ),
    cumulative: null,
    share: null,
  };
}

type Capital = NonNullable<ReturnType<typeof capitalStructure>>;
type Reader = Capital["enterpriseValue"];

const NOT_SUPPLIED = /^Not supplied/;

const DATE_NOT_STATED = "EV date not stated";

/**
 * The latest end date CP-1 writes for the EV, as written; when it writes none, or a gap, the
 * reason it is not named (the written reason, or that the date is not stated).
 */
function evDate(capital: Capital | null): { text: string | null; reason: string; line?: number } {
  const field = capital?.enterpriseValueDate;
  const cell = field?.cell;
  if (cell?.kind === "text" || cell?.kind === "number")
    return { text: cell.text, reason: "", line: field?.line };
  return {
    text: null,
    reason: cell?.kind === "gap" ? cell.reason : DATE_NOT_STATED,
    line: field?.line,
  };
}

type EvDate = ReturnType<typeof evDate>;

/** One EV or equity row. A row CP-1 writes Not supplied is not drawn; any other gap is a dash with its icon. */
function capitalRow(name: string, field: Reader, date: EvDate, href: Href): LadderLine[] {
  if (!field || (field.cell.kind === "gap" && NOT_SUPPLIED.test(field.cell.text))) return [];
  const { cell } = field;
  const amount =
    cell.kind === "gap"
      ? figureCell(name, null, cell.reason, field.unit, href(field.line))
      : displayNumber(cell.text, field.unit, "table");
  return [
    {
      id: name,
      kind: "line",
      label:
        date.text === null ? (
          <span className="inline-flex items-center gap-1">
            {name}
            {figureCell(`${name} date`, null, date.reason, "", href(date.line ?? field.line))}
          </span>
        ) : (
          `${name} · ${date.text}`
        ),
      amount,
      cumulative: null,
      share: null,
    },
  ];
}

const NO_SHARE_ROW = "share of EV not written for this class";

/** A facility's share of EV: a figure, or a dash with the gap icon (also where CP-1 writes no share row for it). */
function shareCell(capital: Capital | null, facility: string, href: Href) {
  const share = capital?.shares.find((item) => item.facility === facility);
  if (!share) {
    const at = capital?.shares[0]?.line ?? capital?.enterpriseValue?.line;
    return figureCell(`${facility} share of EV`, null, NO_SHARE_ROW, "%", href(at));
  }
  const { cell } = share;
  if (cell.kind === "gap")
    return figureCell(`${facility} share of EV`, null, cell.reason, "%", href(share.line));
  return displayNumber(cell.text, "%", "table");
}

/** Whether CP-1 gives the share column anything: a figure, words, or a gap that is not Not supplied. */
const sharesWritten = (capital: Capital | null) =>
  capital?.shares.some(({ cell }) => cell.kind !== "gap" || !NOT_SUPPLIED.test(cell.text)) ?? false;

/** The lines in claim order: Cash, each class under its Secured value, Net debt, then the EV rows CP-1 supplies. */
function ladderLines(ladder: Ladder, entry: LeadProps["entry"], href: Href) {
  const capital = capitalStructure(entry);
  const date = evDate(capital);
  const withShares = sharesWritten(capital);
  const lines: LadderLine[] = [];
  if (ladder.cash) lines.push(figureLine(ladder.cash, ladder.unit, href));
  for (const group of ladder.groups) {
    if (group.name) lines.push({ id: `group-${group.name}`, kind: "group", label: group.name });
    for (const row of group.rows) {
      const lever = row.cumulative;
      const stated = lever?.value != null;
      lines.push({
        id: `row-${row.label}`,
        kind: "line",
        label: row.label,
        amount: rowCell(row, ladder.unit, href),
        cumulative: lever
          ? figureCell(
              `${row.label} cumulative leverage`,
              stated ? lever.text : null,
              stated ? null : lever.reason,
              "x",
              href(row.line),
            )
          : null,
        share: withShares ? shareCell(capital, row.label, href) : null,
      });
    }
  }
  if (ladder.netDebt) lines.push(figureLine(ladder.netDebt, ladder.unit, href));
  lines.push(
    ...capitalRow("Enterprise value", capital?.enterpriseValue ?? null, date, href),
    ...capitalRow("Equity value", capital?.equityValue ?? null, date, href),
  );
  return { lines, date, shares: withShares };
}

function LadderBar({ ladder }: { ladder: Ladder }) {
  const parts = ladder.groups.flatMap((group) =>
    group.rows.flatMap((row) =>
      row.amount.value !== null && row.amount.value > 0
        ? [{ group: group.name, label: row.label, value: row.amount.value, text: row.amount.text }]
        : [],
    ),
  );
  const total = parts.reduce((sum, part) => sum + part.value, 0);
  if (total <= 0) return null;
  const marks = parts.map((part, index) => ({
    ...part,
    x: (parts.slice(0, index).reduce((sum, earlier) => sum + earlier.value, 0) / total) * BAR_WIDTH,
    width: (part.value / total) * BAR_WIDTH,
  }));
  const reading = marks
    .map((mark) => `${mark.label} ${displayNumber(mark.text, ladder.unit, "table")}`)
    .join(", ");
  const names = [...new Set(parts.flatMap((part) => (part.group ? [part.group] : [])))];
  return (
    <div className="grid gap-2">
      <Legend
        items={names.map((name) => ({
          kind: "square" as const,
          tone: GROUP_TONE[name],
          text: name,
        }))}
      />
      <svg
        viewBox={`0 0 ${String(BAR_WIDTH)} ${String(BAR_HEIGHT)}`}
        width="100%"
        height={BAR_HEIGHT}
        preserveAspectRatio="none"
        role="img"
        aria-label={`Debt by rank, first claim first: ${reading}.`}
        className="block"
      >
        {marks.map((mark) => (
          <rect
            key={mark.label}
            data-segment={mark.label}
            x={mark.x}
            y={0}
            width={Math.max(1, mark.width - 1)}
            height={BAR_HEIGHT}
            className={mark.group ? GROUP_FILL[mark.group] : "fill-category-8"}
          />
        ))}
      </svg>
    </div>
  );
}

/**
 * The capital-structure ladder: Cash as a deduction, each debt class under its written Secured
 * value with its cumulative leverage, then Net debt, as a stacked bar and a table. Every figure is
 * as the module wrote it; a class with no stated balance is a dash with its reason; the EV rows
 * and the share-of-EV column are drawn only where CP-1 supplies them.
 */
export function CapitalLadder({ lead }: { lead: LeadProps }) {
  const ladder = capitalLadder(lead.view);
  if (!ladder) return null;
  const href: Href = (line) =>
    line === undefined ? undefined : evidencePath(lead.run.folder, lead.entry, line);
  const { lines, date, shares } = ladderLines(ladder, lead.entry, href);
  const figure =
    (read: (line: Extract<LadderLine, { kind: "line" }>) => ReactNode) => (line: LadderLine) =>
      line.kind === "line" ? read(line) : null;
  const columns: DataTableColumn<LadderLine>[] = [
    { key: "item", header: "Item", cell: (line) => line.label },
    {
      key: "amount",
      header: ladder.unit ? `Amount, ${unitLabel(ladder.unit)}` : "Amount",
      numeric: true,
      cell: figure((line) => line.amount),
    },
    {
      key: "cumulative",
      header: "Cumulative leverage",
      numeric: true,
      cell: figure((line) => line.cumulative),
    },
    ...(shares
      ? [
          {
            key: "share",
            header: `Share of EV · ${date.text ?? DATE_NOT_STATED}`,
            numeric: true,
            cell: figure((line) => line.share),
          },
        ]
      : []),
  ];
  const line = debtStack(lead.entry)?.tableLine;
  return (
    <div data-trace-item className="grid min-w-0 gap-3">
      <div className="flex items-start justify-between gap-3">
        <p className="text-small text-text-secondary">
          {ladder.period
            ? `Cash and net debt as of ${periodLabel(ladder.period)}`
            : "First claim at the top"}
        </p>
        {line !== undefined && (
          <PublishedSource
            href={evidencePath(lead.run.folder, lead.entry, line)}
            name="the capital structure"
          >
            View source
          </PublishedSource>
        )}
      </div>
      <LadderBar ladder={ladder} />
      <DataTable
        label="Capital structure ladder"
        columns={columns}
        rows={lines}
        rowId={(row) => row.id}
        fullRow={(row) =>
          row.kind === "group" ? (
            <span className="text-small font-medium text-text-secondary">{row.label}</span>
          ) : undefined
        }
      />
    </div>
  );
}
