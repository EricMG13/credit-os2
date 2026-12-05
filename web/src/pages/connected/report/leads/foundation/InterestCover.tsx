import { periodLabel } from "@/utils/periodLabel";
import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { cx } from "@/utils/cx";
import { CardFigureTile, CardGapTile } from "../parts";

import { GapSlot, LINE, Measured, SIZE } from "../kit/marks";
import { Legend } from "../kit/marks/Legend";
import { HALO, HALO_CLASS, XScrollFrame, YGrid } from "../kit/marks/parts";
import type { LeadProps } from "../types";
import {
  coverChange,
  coverLayout,
  coverLegend,
  coverNotes,
  coverReading,
  coverTable,
  type CoverLayout,
} from "./coverGeometry";
import { figureGap, interestCover, type InterestCover } from "./foundationData";

const LABEL = "Interest cover";
/** The figure's width before the first measure (and in jsdom): the span-6 tile at 1128 px. */
const FALLBACK = 508;

function Column({ col, layout }: { col: CoverLayout["columns"][number]; layout: CoverLayout }) {
  const { mark } = col;
  const label = (
    <text
      data-part="label"
      x={col.x}
      y={layout.labelTop}
      textAnchor="middle"
      fontSize={SIZE.label}
      className={cx(
        "font-body",
        col.latest ? "fill-text-primary font-medium" : "fill-text-secondary",
      )}
    >
      {col.labelLines.length <= 1
        ? periodLabel(col.label)
        : col.labelLines.map((line, at) => (
            <tspan key={`${String(at)}-${line}`} x={col.x} y={layout.labelTop + at * LINE}>
              {line}
            </tspan>
          ))}
    </text>
  );
  if (mark.kind === "gap") {
    return (
      <g data-period={col.label}>
        {label}
        <GapSlot
          x={col.x - col.gapWidth / 2}
          y={layout.base - col.gapHeight}
          width={col.gapWidth}
          height={col.gapHeight}
          reason={mark.reason}
          text={mark.reason}
        />
      </g>
    );
  }
  if (mark.kind === "words") {
    const first = layout.base - 8 - (col.lines.length - 1) * LINE;
    return (
      <g data-period={col.label}>
        {label}
        <text
          data-part="words"
          x={col.x}
          y={first}
          textAnchor="middle"
          fontSize={SIZE.label}
          className="fill-text-secondary font-body"
        >
          {col.lines.length <= 1
            ? mark.text
            : col.lines.map((line, at) => (
                <tspan key={`${String(at)}-${line}`} x={col.x} y={first + at * LINE}>
                  {line}
                </tspan>
              ))}
        </text>
      </g>
    );
  }
  const cy = layout.y(mark.value);
  const valueY = mark.value < 0 ? cy + 19 : cy - 10;
  return (
    <g data-period={col.label}>
      {label}
      {col.latest ? (
        <circle
          data-mark="current"
          data-value={mark.value}
          cx={col.x}
          cy={cy}
          r="6"
          className="fill-chart-1"
        />
      ) : (
        <circle
          data-mark="prior"
          data-value={mark.value}
          cx={col.x}
          cy={cy}
          r="5"
          strokeWidth="2"
          className="fill-surface-card stroke-chart-3"
        />
      )}
      <text
        data-part="value"
        x={col.x}
        y={valueY}
        textAnchor="middle"
        fontSize={SIZE.value}
        {...HALO}
        className={cx(
          "font-mono",
          HALO_CLASS,
          col.latest ? "fill-text-primary font-medium" : "fill-text-secondary",
        )}
      >
        {mark.text}
      </text>
    </g>
  );
}

function CoverPlot({ cover, width }: { cover: InterestCover; width: number }) {
  const layout = coverLayout(cover, width);
  const scrolls = layout.width > width + 1;
  return (
    <XScrollFrame scrolls={scrolls} label="Interest cover figure, scrolls sideways">
      <svg
        viewBox={`0 0 ${String(layout.width)} ${String(layout.height)}`}
        width={scrolls ? layout.width : "100%"}
        role="img"
        aria-label={coverReading(cover)}
        data-layout={layout.layout}
        className="block"
      >
        <YGrid ticks={layout.ticks} from={layout.from} to={layout.to} strong={null} />
        <line
          data-part="baseline"
          x1={layout.from}
          y1={layout.base}
          x2={layout.to}
          y2={layout.base}
          className="stroke-connector"
        />
        {layout.links.map(({ from, to }) => (
          <line
            key={`${String(from[0])}-${String(from[1])}-${String(to[0])}-${String(to[1])}`}
            data-part="link"
            x1={from[0]}
            y1={from[1]}
            x2={to[0]}
            y2={to[1]}
            strokeWidth="1.5"
            strokeDasharray="3 3"
            className="stroke-chart-3"
          />
        ))}
        {layout.columns.map((col) => (
          <Column key={col.label} col={col} layout={layout} />
        ))}
      </svg>
    </XScrollFrame>
  );
}

/**
 * Interest cover: EBITDA / cash interest for every period the module states, in the one period
 * order, on one scale from zero (the latest reported period as the dot, the others as rings, a
 * line by period),
 * each figure as written. The one change printed is the kit's rule (`changeBetween`: the latest
 * two periods of one kind exactly a year apart), its better/worse tone from signal.ts only, drawn as a badge.
 */
export function InterestCoverTile({ lead }: { lead: LeadProps }) {
  const cover = interestCover(lead.entry);
  if (!cover)
    return (
      <CardGapTile span={6} label={LABEL} kicker={LABEL}>
        {figureGap(lead.entry, "cover") ?? "This page could not read interest cover."}
      </CardGapTile>
    );
  const change = coverChange(cover);
  const separated = new Set(cover.separations.flatMap(({ from, to }) => [from, to]));
  const table = coverTable(cover);
  const details: string[] = [];
  table.rows = table.rows.map(([label = "", value = "", basis = ""], at) => {
    const detail = cover.periodDetails[at];
    if (!separated.has(cover.values[at]?.label ?? label) && !detail?.qualified)
      return [label, value, basis];
    // A qualified period keeps the module's own words; a plain one is drawn compactly.
    const written = cover.values[at]?.label;
    const period = detail && detail.text !== written ? detail.text : label;
    details.push([period, basis].filter(Boolean).join(" · "));
    return [period, value, basis];
  });
  return (
    <CardFigureTile
      props={lead}
      span={6}
      label={LABEL}
      kicker={`${cover.label} · ${cover.unit}`}
      title="Interest cover"
      line={cover.tableLine}
      source="interest cover"
      table={table}
      notes={coverNotes(cover)}
    >
      <Legend items={coverLegend(cover)} />
      {change && (
        <p
          data-part="change"
          className="flex items-center gap-1.5 text-caption text-text-secondary"
        >
          {change.period}:{" "}
          {change.badge ? <DeltaBadge {...change.badge} /> : <span>{change.text}</span>}
        </p>
      )}
      <Measured fallback={FALLBACK}>
        {(width) => <CoverPlot cover={cover} width={width} />}
      </Measured>
      {details.length > 0 && (
        <ul className="flex flex-col gap-1 text-caption text-text-secondary">
          {details.map((detail) => (
            <li key={detail}>{detail}</li>
          ))}
        </ul>
      )}
    </CardFigureTile>
  );
}
