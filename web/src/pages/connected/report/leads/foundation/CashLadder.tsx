import { useState } from "react";
import { Segmented } from "@/components/kit/Segmented";
import { periodLabel } from "@/utils/periodLabel";
import type { WaterfallRow } from "../kit/marks";
import { unplacedNotes } from "../kit/tables";
import { CardFigureTile, CardGapTile } from "../parts";

import { GapChip, Measured, Waterfall } from "../kit/marks";
import type { LeadProps } from "../types";
import { cashLadder, figureGap, type CashLadder } from "./foundationData";
import {
  alone,
  allGaps,
  gapReasons,
  LEVELS_AS_STATED,
  ladderKicker,
  ladderPeriods,
  ladderReading,
  ladderRows,
  ladderTable,
  levelsBreak,
  unplacedItems,
  noBar,
  type LadderPeriods,
} from "./ladderGeometry";

const LABEL = "Cash conversion";
const NO_PERIOD = "This page could not read a period for the ladder's rows.";

/** One ladder: a Waterfall of one period's stated rows, the earlier period beneath where given. */
function Ladder({
  data,
  periods,
  rows,
}: {
  data: CashLadder;
  periods: LadderPeriods;
  rows: readonly WaterfallRow[];
}) {
  return (
    <Measured fallback={640}>
      {(width) => (
        <Waterfall
          rows={rows}
          unit={data.unit}
          width={width}
          label={ladderReading(rows, data, periods)}
          legend={{
            level: `${periodLabel(periods.current)} level`,
            gap: "Not stated",
            ...(periods.prior ? { prior: periodLabel(periods.prior) } : {}),
          }}
        />
      )}
    </Measured>
  );
}

/**
 * Tile 2: the handoff's own cash ladder, from its first level (Adjusted EBITDA, or Reported EBITDA
 * in a period that writes no Adjusted EBITDA, named so per period) through cash interest and taxes,
 * cash from operations, capex, free cash flow after capex, distributions and the module's own
 * after-distributions level to acquisitions: each as written, the later of two compared periods
 * as bars, the earlier beneath (a beneath figure on another basis than its bar's name carries its
 * own basis word), stated gaps hatched with their reasons. Any other set of periods
 * is a ladder per stated period, in the one period order; a period stated only as gaps is its
 * reason in words.
 */
const isAllGapView = (rows: readonly WaterfallRow[]) =>
  allGaps(rows) && !rows.some(({ prior }) => prior && "value" in prior);

const tabLabel = (periods: LadderPeriods) =>
  periods.prior
    ? `${periodLabel(periods.prior)} · ${periodLabel(periods.current)}`
    : periodLabel(periods.current);

function collapseGapViews(
  views: readonly { each: LadderPeriods; rows: readonly WaterfallRow[] }[],
): { periods: string[]; reason: string }[] {
  const groups: { periods: string[]; reason: string }[] = [];
  for (const { each, rows } of views) {
    const reason = gapReasons(rows).join(" ");
    const existing = groups.find((group) => group.reason === reason);
    if (existing) existing.periods.push(each.current);
    else groups.push({ periods: [each.current], reason });
  }
  return groups;
}

export function CashLadderTile({ lead }: { lead: LeadProps }) {
  const [selectedPeriod, setSelectedPeriod] = useState<string | null>(null);
  const data = cashLadder(lead.entry);
  const periods = data && ladderPeriods(data);
  if (!data || !periods)
    return (
      <CardGapTile span={7} label={LABEL} kicker={LABEL}>
        {figureGap(lead.entry, "ladder") ?? NO_PERIOD}
      </CardGapTile>
    );
  const drawn = [periods, ...periods.others.map(alone)].map((each) => ({
    each,
    rows: ladderRows(data, each),
  }));
  if (noBar(drawn.map(({ rows }) => rows)))
    // No bar can be placed: no axis, no zero rule, no plot; every row as text and the table view.
    return (
      <CardFigureTile
        props={lead}
        span={7}
        label={LABEL}
        kicker={ladderKicker(data, periods)}
        title={LABEL}
        line={data.line}
        source="cash conversion"
        table={ladderTable(data)}
      >
        <ul data-gap-lines="" className="flex flex-col gap-2">
          {unplacedItems(drawn.map(({ each, rows }) => ({ periods: each, rows }))).map((item) =>
            item.kind === "figure" ? (
              <li
                key={item.text}
                data-unplaced=""
                className="text-small wrap-anywhere text-text-primary"
              >
                {item.text}
              </li>
            ) : (
              <li
                key={item.reason}
                data-gap-line={item.labels.join("; ")}
                className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1"
              >
                <span className="text-small font-medium wrap-anywhere text-text-primary">
                  {item.labels.join("; ")}
                </span>
                <GapChip reason={item.reason} />
              </li>
            ),
          )}
        </ul>
      </CardFigureTile>
    );
  const breaks = drawn.some(({ rows }) => !allGaps(rows) && levelsBreak(rows));
  const drawable = drawn.filter(({ rows }) => !isAllGapView(rows));
  const expandedGaps = drawn
    .filter(({ rows }) => isAllGapView(rows))
    .flatMap(({ each, rows }) =>
      each.prior !== null
        ? [alone(each.prior), alone(each.current)].map((single) => ({
            each: single,
            rows: ladderRows(data, single),
          }))
        : [{ each, rows }],
    );
  const periodOrder = new Map(data.periods.map((period, index) => [period.label, index]));
  expandedGaps.sort(
    (a, b) =>
      (periodOrder.get(a.each.current) ?? Number.MAX_SAFE_INTEGER) -
      (periodOrder.get(b.each.current) ?? Number.MAX_SAFE_INTEGER),
  );
  const gapGroups = collapseGapViews(expandedGaps);
  const tabbed = data.periods.length >= 3 && drawable.length > 1;
  const active = drawable.find(({ each }) => each.current === selectedPeriod) ?? drawable[0];
  const visible = tabbed && active ? [active] : drawable;
  return (
    <CardFigureTile
      props={lead}
      span={7}
      label={LABEL}
      kicker={ladderKicker(data, periods)}
      title={LABEL}
      line={data.line}
      source="cash conversion"
      notes={[
        ...(breaks ? [LEVELS_AS_STATED] : []),
        ...unplacedNotes(data.unplaced, data.periods.length),
      ]}
      table={ladderTable(data)}
    >
      {tabbed && active && (
        <Segmented
          label="Cash conversion periods"
          segments={drawable.map(({ each }) => ({
            key: each.current,
            label: tabLabel(each),
          }))}
          current={active.each.current}
          onSelect={setSelectedPeriod}
        />
      )}
      {visible.map(({ each, rows }) => (
        <div key={each.current} data-ladder={each.current} className="flex flex-col gap-1">
          {!tabbed && drawable.length > 1 && (
            <h4 className="text-caption font-medium text-text-primary">
              {periodLabel(each.current)}
            </h4>
          )}
          <Ladder data={data} periods={each} rows={rows} />
        </div>
      ))}
      {gapGroups.map((group) => (
        <p
          key={group.periods.join(", ")}
          data-ladder-gap={group.periods.join(", ")}
          className="text-caption wrap-anywhere text-gap-text"
        >
          {`${group.periods.map((period) => periodLabel(period)).join(", ")}: ${group.reason}`}
        </p>
      ))}
    </CardFigureTile>
  );
}
