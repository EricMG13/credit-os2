import type { ReactNode } from "react";
import { ArrowDown, ArrowUp } from "@untitledui/icons";
import { basisTag } from "@/utils/basisTag";
import { cx } from "@/utils/cx";
import { periodLabel } from "@/utils/periodLabel";
import { changeSign, changeText, movedColour } from "../signal";
import { withUnit } from "../publishedReport";
import { ToneMark } from "../report/ToneMark";
import { stated } from "../reportView";

type Figure = {
  value?: number | string | null;
  unit?: string | null;
  period?: string | null;
  basis?: string;
  label?: string;
  prior?: { value: string; period: string };
  change?: string;
};

/** The label a figure carries: coverage read as reported EBITDA over cash interest keeps that name. */
export function figureName(key: string, name: string, figure: Figure | undefined): string {
  const debtCashInterest =
    key === "coverage" &&
    /^LTM reported EBITDA over LTM cash interest for debt(?: [\d.,]+)?(?:;|$)/iu.test(
      figure?.basis ?? "",
    );
  if (debtCashInterest) return "Reported EBITDA / cash interest on debt";
  const stated = figure?.label?.trim();
  return stated && stated !== name ? stated : name;
}

/** The mark colour goes on the glyphs only (the arrow and the ToneMark shape); words stay in ink. */
const SHAPE_MARK = {
  better: "**:data-shape:text-better-mark",
  worse: "**:data-shape:text-worse-mark",
  flat: "",
} as const;
const CELL = "cs-figure-cell";

/**
 * What a figure's change draws: its tone (the owner's table, `signal.ts`), and the sign of the
 * change. Undefined when the figure has no prior value to change from.
 */
export function figureChange(metricKey: string, figure: Figure | undefined) {
  if (!stated(figure)) return undefined;
  const prior = figure.prior?.value.trim() ? figure.prior : undefined;
  const change = prior && figure.change != null ? figure.change : undefined;
  if (!prior || change === undefined) return undefined;
  const { tone: kind, mark, direction } = movedColour(metricKey, change, figure.value, prior.value);
  return {
    kind,
    mark,
    direction,
    sign: changeSign(change),
    prior,
    change,
  };
}

/**
 * One headline figure of a library row: the value in mono with its period, and the change from the
 * prior value, written, with its direction word where the owner's table gives the measure one. No
 * bar is drawn: a bar scaled to each row's own pair would look comparable across rows and is not. A figure the catalogue does not quote is the gap cell ("Not shown here",
 * as the report's own headline tiles say), never zero.
 */
export function FigureMark({
  name,
  metricKey,
  figure,
  className,
  trace,
  showLabel = false,
  definitionTerm = false,
}: {
  name: string;
  metricKey: string;
  figure: Figure | undefined;
  className?: string;
  /** The figure's single source control; drawn at the cell's top right. */
  trace?: ReactNode;
  /** Draw the label in the cell on a wide screen: its column header does not carry it. */
  showLabel?: boolean;
  /** Render `<dt>` and `<dd>` inside the cell so a `<dl>` strip reuses the same figure mark. */
  definitionTerm?: boolean;
}) {
  const label = figureName(metricKey, name, figure);
  const HeadTag = definitionTerm ? "dt" : "div";
  const period = figure?.period ? periodLabel(figure.period) : null;
  const caption = [period, basisTag(figure?.basis)].filter(Boolean).join(" · ");
  const termLabel = definitionTerm && caption ? `${label}, ${caption}` : label;
  const head = (
    <HeadTag className={cx("flex items-center justify-between gap-1", !showLabel && "lg:sr-only")}>
      <span
        className={cx(
          "text-xs font-medium text-[var(--cs-ink-secondary)]",
          !showLabel && "lg:sr-only",
        )}
      >
        {termLabel}
      </span>
    </HeadTag>
  );
  const change = figureChange(metricKey, figure);
  const delta = change
    ? changeText(change.change, figure?.unit, {
        priorPeriod: change.prior.period,
        currentPeriod: figure?.period,
        priorValue: change.prior.value,
        context: "grid",
      })
    : null;
  const kind = delta ? (change?.kind ?? "none") : "none";
  const Direction = change?.direction === "up" ? ArrowUp : ArrowDown;
  const body = !stated(figure) ? (
    <>
      <span
        data-line="figure"
        className="flex min-h-9 items-center font-mono text-[18px] leading-6 font-semibold"
      >
        {withUnit(null, figure?.unit, "grid")}
      </span>
      <span data-line="change" className="text-caption text-gap-text">
        Not shown here
      </span>
    </>
  ) : (
    <>
      <div data-line="figure" className="flex min-h-9 min-w-0 items-center justify-between gap-1.5">
        <span className="flex min-w-0 flex-wrap items-baseline gap-x-1.5">
          <span className="cs-num font-mono text-[18px] leading-6 font-semibold wrap-anywhere text-text-primary tabular-nums">
            {withUnit(figure.value, figure.unit, "grid")}
          </span>
          {!definitionTerm && caption && (
            <span className="text-caption text-text-secondary">{caption}</span>
          )}
        </span>
        {trace}
      </div>
      {change && delta ? (
        <span
          data-line="change"
          className="flex min-w-0 flex-wrap items-center gap-x-1 text-caption text-text-secondary tabular-nums"
        >
          {change.direction && (
            <Direction aria-hidden className={cx("size-3.5 shrink-0", change.mark)} />
          )}
          <span className="font-mono">{delta}</span>
          {kind === "none" && change.direction && <span>{change.direction}</span>}
          {kind !== "none" && (
            <span className={SHAPE_MARK[kind]}>
              <ToneMark tone={kind} />
            </span>
          )}
          <span>
            from {withUnit(change.prior.value, figure.unit, "grid")} in{" "}
            {periodLabel(change.prior.period)}
          </span>
        </span>
      ) : (
        <span data-line="change" className="text-caption text-text-secondary">
          {change?.prior.period ? "Change not stated" : "No prior period stated"}
        </span>
      )}
    </>
  );
  return (
    <div data-tone={kind} data-metric={metricKey} className={cx(CELL, className)}>
      {head}
      {definitionTerm ? <dd className="flex min-w-0 flex-col gap-0.5">{body}</dd> : body}
    </div>
  );
}
