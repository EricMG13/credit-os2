import track from "@/components/chart/DivergingRows.module.css";
import { PartDonut } from "@/components/chart/PartDonut";
import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import { cx } from "@/utils/cx";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import type { Table } from "../../publishedReport";
import { changeSign, tone } from "../../signal";
import { readBusinessMix, revenueMovement } from "./businessMix";
import { niceAxis } from "./kit/marks";
import { LeadFigure, LeadGap, Trace } from "./parts";
import { sourceOf, writtenTable } from "./written";

type Href = (line?: number) => string;
type Mix = ReturnType<typeof readBusinessMix>;
type Movement = NonNullable<ReturnType<typeof revenueMovement>>;

const COLORS = [
  "var(--color-chart-1)",
  "var(--color-chart-2)",
  "var(--color-chart-3)",
  "var(--color-chart-4)",
  "var(--color-chart-5)",
  "var(--color-chart-6)",
];

const color = (index: number) => COLORS[index % COLORS.length] ?? COLORS[0] ?? "currentColor";
const moneyLabel = ({ figure, currency, approximate }: NonNullable<Mix["total"]>["amount"]) =>
  `${approximate ? "≈" : ""}${displayNumber(figure, `${currency} millions`)}`;

/** A revenue growth as the kit badge: its text as written, its tone from the owner's revenue direction. */
function GrowthBadge({ change }: { change: Movement }) {
  // Sign and tone come from the written difference, not from the float growth.
  const sign = changeSign(change.difference);
  if (sign === null) return <span className="tabular-nums">{change.text}</span>;
  const plain = change.text.replace(/^≈/u, "");
  const props = deltaBadgeProps({
    text: plain,
    sign,
    tone: tone("revenue", change.difference),
  });
  return (
    <DeltaBadge
      {...props}
      text={change.text}
      label={change.approximate ? `approximately ${props.label}` : props.label}
    />
  );
}

function GrowthBar({
  change: { growth, difference },
  maximum,
}: {
  change: Movement;
  maximum: number;
}) {
  const sign = changeSign(difference);
  return (
    <span className={cx("block", track.divergingTrack)} aria-hidden="true">
      {sign === 0 ? (
        <span
          data-growth={growth}
          className="absolute top-1/2 left-1/2 z-10 size-2 -translate-1/2 rounded-full bg-chart-1"
        />
      ) : (
        <i
          data-growth={growth}
          data-negative={sign === -1 || undefined}
          style={{ width: `${String((Math.abs(growth) / maximum) * 50)}%` }}
        />
      )}
    </span>
  );
}

function SegmentGrowth({ segments, href }: { segments: Mix["segments"]; href: Href }) {
  const comparisons = segments.map((row) => ({ row, change: revenueMovement(row) }));
  const magnitudes = comparisons.flatMap(({ change }) => (change ? [Math.abs(change.growth)] : []));
  const axis = magnitudes.length
    ? niceAxis([Math.max(1, ...magnitudes)], { zero: true, suffix: "%" })
    : undefined;
  const Figure = axis ? "figure" : "div";
  return (
    <section
      aria-label="Segment revenue growth"
      className="grid gap-2 border-t border-border-hairline pt-4"
    >
      <h4 className="text-small font-medium text-text-primary">Segment revenue growth</h4>
      {comparisons.length ? (
        <Figure
          aria-label={axis ? "Segment revenue growth in percent" : undefined}
          className={cx(
            "grid min-w-0 gap-x-3",
            axis
              ? "grid-cols-[minmax(0,1fr)_minmax(0,2fr)_auto_auto]"
              : "grid-cols-[minmax(0,1fr)_auto_auto]",
          )}
        >
          {axis && (
            <figcaption
              aria-hidden="true"
              className="col-start-2 grid grid-cols-3 text-caption text-text-tertiary tabular-nums"
            >
              <span>−{axis.ticks.at(-1)?.label}</span>
              <span className="text-center">0%</span>
              <span className="text-right">{axis.ticks.at(-1)?.label}</span>
            </figcaption>
          )}
          <ul className="col-span-full grid min-w-0 grid-cols-subgrid">
            {comparisons.map(({ row, change }) => (
              <li
                key={row.line}
                className="col-span-full grid min-w-0 grid-cols-subgrid items-center border-b border-border-hairline py-1 text-small"
              >
                <span className="wrap-anywhere">{row.label}</span>
                {axis && (change ? <GrowthBar change={change} maximum={axis.end} /> : <span />)}
                <span className="text-right">
                  {change ? <GrowthBadge change={change} /> : "No comparable growth"}
                </span>
                <Trace href={href(row.line)} name={`${row.label} revenue growth`} />
              </li>
            ))}
          </ul>
        </Figure>
      ) : (
        <p className="text-small text-text-small-strong">
          No comparable segment amounts were stated.
        </p>
      )}
    </section>
  );
}

function MixFigures({ data, href }: { data: Mix; href: Href }) {
  const { total, markets, segments } = data;
  const segmentParts = segments.map(({ label: name, amount }, index) => ({
    name,
    amount: amount.value,
    display: moneyLabel(amount),
    color: color(index),
  }));
  return (
    <div
      className={cx(
        "grid min-w-0",
        !markets && !segments.length
          ? "gap-3 rounded-ds-sm border border-border-hairline bg-surface-subtle p-3"
          : "gap-5",
      )}
    >
      <div className="grid min-w-0 gap-5 min-[1280px]:grid-cols-2">
        <section aria-label="Revenue by segment" className="min-w-0">
          <h4 className="mb-2 text-small font-medium text-text-primary">By segment</h4>
          {total && segmentParts.length ? (
            <PartDonut
              parts={segmentParts}
              total={total.amount.value}
              display={periodLabel(total.period)}
              centerLabel="Segments"
            />
          ) : (
            <p className="text-small text-text-small-strong">
              The handoff does not state a complete segment mix.
            </p>
          )}
        </section>
        <section aria-label="Revenue by end market" className="min-w-0">
          <div className="mb-2 flex items-center justify-between gap-2">
            <h4 className="text-small font-medium text-text-primary">By end market</h4>
            {markets && <Trace href={href(markets.line)} name="End-market mix" />}
          </div>
          {markets ? (
            <PartDonut
              parts={markets.parts.map(({ name, figure }, index) => ({
                name,
                amount: Number(figure),
                display: `${markets.approximately ? "≈" : ""}${displayNumber(figure, "%")}`,
                color: color(index),
              }))}
              total={100}
              display={periodLabel(markets.period)}
              centerLabel="End markets"
            />
          ) : (
            <p className="text-small text-text-small-strong">
              The handoff does not state a complete end-market split.
            </p>
          )}
        </section>
      </div>
      <SegmentGrowth segments={segments} href={href} />
    </div>
  );
}

export function BusinessRevenueMix({
  register,
  href,
}: {
  register: Table | undefined;
  href: Href;
}) {
  if (!register)
    return (
      <LeadGap
        span={12}
        label="Revenue mix"
        title="Revenue mix"
        reason="This page could not read the revenue mix."
      />
    );
  const data = readBusinessMix(register);
  const { total } = data;
  const movement = total && revenueMovement(total);
  return (
    <LeadFigure
      span={12}
      label="Revenue mix"
      title={
        <>
          Revenue mix
          {total && (
            <span className="ml-3 inline-flex flex-wrap items-baseline gap-x-2 text-small text-text-secondary">
              <strong className="text-body text-text-primary">{moneyLabel(total.amount)}</strong>
              {movement && <GrowthBadge change={movement} />}
            </span>
          )}
        </>
      }
      trace={<Trace href={href(total?.line ?? register.line)} name="Revenue mix" />}
      table={writtenTable(sourceOf(register), href)}
      figure={<MixFigures data={data} href={href} />}
    />
  );
}
