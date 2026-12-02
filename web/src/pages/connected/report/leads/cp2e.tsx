import type { ReactNode } from "react";
import type { OutputEntry, Table } from "../../publishedReport";
import { unitLabel } from "../../publishedReport";
import { ticks } from "../../visuals/visualData";
import { Ladder } from "../BreakPoints";
import { share } from "../Downside";
import {
  ForeignShareTile,
  foreignGap,
  FxShocksTile,
  HedgeTermsTile,
  macroCurrency,
  macroShockTable,
  macroTerms,
  retainedRate,
  RateLadderTile,
  RetainedCoverTile,
  WrittenFigureTile,
} from "../MacroSensitivity";
import type { Cell } from "../overview/figureData";
import { allInCover, currencyShare, hedgeSplit, hedgeTerms } from "./rateShockData";
import { Key } from "../overview/figureParts";
import { Figure } from "../overview/Tile";
import { withDraws } from "./draws";
import { sourceOf, writtenTable } from "./written";
import { CompactGap, GapCell, LeadFigure, statedGap, Trace } from "./parts";
import { slotSections } from "./foundation/financialSlots";
import { datedSlot, slotPassages } from "./kit/slotContent";
import { displayNumber } from "@/utils/displayNumber";
import { readCell } from "./kit/numbers";
import {
  uniqueColumnOf,
  leadHref,
  leadingMillions,
  readerCell,
  registerTable,
  drawsNothing,
} from "./read";
import type { LeadProps, ModuleSlot, ModuleSlotContent } from "./types";

type Href = (line: number) => string;

const LADDER = "Rate sensitivity";
const STEP = /(?:^|[\s(])\+\s?(\d+(?:\.\d+)?)\s?bps?\b/i;

const SECOND_AMOUNT = /\b[A-Z]{3} ?[+−-]?\d|\d(?:[\d,]*\d)?(?:\.\d+)? ?(?:million|billion|bn)\b/;
const RANGE_ON = /^\s*(?:to|or|and|[–—-])\s*[+−-]?\d/i;
const QUALIFIED =
  /\b(?:approximately|approx\.?|about|around|roughly|circa|up to|at least|at most)\b/i;

/**
 * The amount a cell opens with when it states exactly one: no second amount, no range ("to", a dash)
 * and no qualifier ("approximately", "about") anywhere; words after the amount are kept as written.
 */
function singleAmount(text: string) {
  const amount = leadingMillions(text);
  if (!amount) return null;
  const rest = text.trim().slice(amount.written.length);
  return SECOND_AMOUNT.test(rest) || RANGE_ON.test(rest) || QUALIFIED.test(text) ? null : amount;
}

/** A cell that is exactly one stated amount ("USD 3,400 million"), nothing after it. */
function soleAmount(text: string) {
  const amount = leadingMillions(text);
  return amount && amount.written === text.trim() ? amount : null;
}

function compactMoney(amount: NonNullable<ReturnType<typeof leadingMillions>>) {
  const digits = /\d[\d,.]*/.exec(amount.written)?.[0];
  const sign = /[+−-]/.exec(amount.written)?.[0] ?? "";
  return digits ? displayNumber(`${sign}${digits}`, `${amount.currency} millions`) : amount.written;
}

/** A ratio written at calculation precision: three or more decimal places. */
const LONG_RATIO = /(?<![\d.,])([−-]?\d+\.\d{3,})(%|x\b)/g;

/** Such a ratio at its display precision (spec 1.2); the table view and the pane keep the cell. */
const shortRatios = (text: string) =>
  text.replace(LONG_RATIO, (_, figure: string, unit: string) => displayNumber(figure, unit));

/** A cash-impact cell that states a result: neither empty, a dash nor a stated gap. */
const stated = (text: string) => Boolean(text) && !/^[—–-]$/.test(text) && !statedGap(text);

/**
 * T2F.5's stated rate cases. A chart compares distinct steps with a common cash basis.
 * The headline is the first row that states a result.
 */
function sensitivityRows(table: Table) {
  const label = uniqueColumnOf(table, "Sensitivity");
  const impact = uniqueColumnOf(table, "Estimated Cash Impact");
  const rows = table.rows.map(({ line, cells }) => {
    const written = cells[impact] ?? "";
    const text = shortRatios(readerCell(written));
    const shock = STEP.exec(cells[label] ?? "")?.[1];
    const single = singleAmount(written);
    return {
      line,
      name: readerCell(cells[label] ?? ""),
      text,
      step: shock === undefined ? null : Number(shock),
      single,
      cashBasis: single ? written.trim().slice(single.written.length).trim().toLowerCase() : null,
    };
  });
  const head = rows.find((row) => stated(row.text));
  const steps = rows.filter((row) => row.step !== null);
  const currencies = new Set(steps.map(({ single }) => single?.currency));
  // Equal shocks describe cases or time points. Keep their written qualifiers beside the values.
  const ladder =
    steps.length >= 3 &&
    new Set(steps.map(({ step }) => step)).size === steps.length &&
    currencies.size === 1 &&
    new Set(steps.map(({ cashBasis }) => cashBasis)).size === 1 &&
    steps.every(
      ({ single, step }) =>
        single && single.value >= 0 && step !== null && Number.isFinite(step) && step > 0,
    )
      ? steps.flatMap(({ single, ...row }) => (single ? [{ ...row, money: single }] : []))
      : null;
  const ordered = head ? [head, ...rows.filter((row) => row !== head)] : rows;
  return { rows: ordered, head, ladder, currency: [...currencies][0] ?? "" };
}

type Read = ReturnType<typeof sensitivityRows>;
type Row = Read["rows"][number];

/** A row's cash impact as written: the gap chip with its reason, or the cell in full. */
function Impact({ row, headline }: { row: Row; headline: boolean }) {
  const gap = statedGap(row.text);
  if (gap) return <GapCell word={gap.word} reason={gap.reason} />;
  if (!row.text) return <GapCell word="Not stated" />;
  // A range, a compound result or a qualified amount stays in the module's words.
  const rest = row.single ? row.text.slice(row.single.written.length).trim() : "";
  if (!headline) {
    const shown = row.single
      ? [compactMoney(row.single), rest].filter(Boolean).join(" ")
      : row.text;
    return <Figure className="text-small wrap-anywhere">{shown}</Figure>;
  }
  return row.single ? (
    <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
      <Figure className="text-h3 font-medium">{compactMoney(row.single)}</Figure>
      {rest && <span className="text-small wrap-anywhere text-text-secondary">{rest}</span>}
    </span>
  ) : (
    <Figure className="text-h4 font-medium wrap-anywhere">{row.text}</Figure>
  );
}

/** Every written case in its original order, with a source pane for each case. */
function StatedSteps({ read, href }: { read: Read; href: Href }) {
  return (
    <ul aria-label={LADDER} className="flex flex-col">
      {read.rows.map((row) => {
        const headline = row === read.head;
        return (
          <li
            key={row.line}
            data-headline={headline ? "" : undefined}
            className="flex min-w-0 items-start justify-between gap-2 border-t border-border-hairline py-3 first:border-t-0 first:pt-0"
          >
            <span className="grid min-w-0 gap-1">
              <span className="text-small wrap-anywhere text-text-secondary">{row.name}</span>
              <Impact row={row} headline={headline} />
            </span>
            <Trace href={href(row.line)} name={row.name} />
          </li>
        );
      })}
    </ul>
  );
}

/** CP-2E's own sensitivity table: the cash cost of each stated shock step, as written. */
function SensitivityTile({ table, href }: { table: Table; href: Href }) {
  const read = sensitivityRows(table);
  const { ladder } = read;
  const trace = <Trace href={href(table.line)} name={LADDER} written={ladder !== null} />;
  const scale = ticks([0, ...(ladder ?? []).map(({ money }) => money.value)]);
  const top = scale.at(-1)?.value || 1;
  const words = ladder ? read.rows.filter((row) => row.step === null) : [];
  return (
    <LeadFigure
      span={12}
      label={LADDER}
      title={LADDER}
      basis={
        ladder ? `Estimated cash impact, in ${unitLabel(`${read.currency} millions`)}` : undefined
      }
      legend={ladder && <Key tone="primary">Estimated cash impact</Key>}
      trace={trace}
      figure={
        ladder ? (
          <Ladder
            label={`${LADDER}: ${ladder.map((row) => `${row.name}: ${compactMoney(row.money)}`).join("; ")}.`}
            ticks={scale.map((tick) => ({ at: tick.value / top, label: tick.label }))}
            rungs={ladder.map((row) => ({
              key: row.line,
              label: row.name,
              at: row.money.value / top,
              figure: compactMoney(row.money),
              bar: { "data-bar": row.money.written },
            }))}
          />
        ) : (
          <StatedSteps read={read} href={href} />
        )
      }
      table={writtenTable(sourceOf(table), href)}
      notes={words.map((row) => (
        <span key={row.line} className="flex min-w-0 items-start justify-between gap-2">
          <span className="wrap-anywhere">{[row.name, row.text].filter(Boolean).join(" · ")}</span>
          <Trace href={href(row.line)} name={row.name} />
        </span>
      ))}
    />
  );
}

/** The sensitivity table, or why there is none. */
function sensitivityTable(entry: OutputEntry) {
  const table = registerTable(entry, "T2F.5", ["Sensitivity", "Estimated Cash Impact"]);
  return table?.rows.length ? table : undefined;
}

const HEDGED = "Hedged and unhedged floating-rate debt";

/** T2F.4's hedged and unhedged floating-rate debt: one bar of the two stated amounts. */
function HedgedTile({
  table,
  unhedgedShare,
  href,
}: {
  table: Table;
  /** The share the handoff writes for unhedged debt ("62.50%"), or null; no hedged share is drawn. */
  unhedgedShare: Cell | null;
  href: Href;
}) {
  const metric = uniqueColumnOf(table, "Metric");
  const amount = uniqueColumnOf(table, "Amount");
  const row = (name: string) => {
    const matches = table.rows.filter(
      ({ cells }) => cells[metric]?.trim().toLowerCase() === name.toLowerCase(),
    );
    return matches.length === 1 ? matches[0] : undefined;
  };
  const parts = [
    ["hedged", "Hedged floating-rate debt"],
    ["unhedged", "Unhedged floating-rate debt"],
  ].map(([key = "", name = ""]) => {
    const found = row(name);
    const text = found?.cells[amount] ?? "";
    return { key, name, line: found?.line, text, value: soleAmount(text) };
  });
  const [hedged, unhedged] = parts;
  const gross = row("Gross floating-rate debt");
  const grossText = gross?.cells[amount] ?? "";
  const grossAmount = soleAmount(grossText);
  const total = (hedged?.value?.value ?? 0) + (unhedged?.value?.value ?? 0);
  const comparable =
    hedged?.value &&
    unhedged?.value &&
    hedged.value.currency === unhedged.value.currency &&
    hedged.value.value >= 0 &&
    unhedged.value.value >= 0 &&
    total > 0;
  const agreesWithGross =
    !grossAmount ||
    (grossAmount.currency === hedged?.value?.currency &&
      Math.abs(total - grossAmount.value) <= Number.EPSILON * Math.max(total, 1) * 2);
  if (!comparable || !agreesWithGross || !hedged.value || !unhedged.value)
    return (
      <LeadFigure
        span={12}
        label={HEDGED}
        title={HEDGED}
        trace={<Trace href={href(table.line)} name={HEDGED} />}
        figure={
          <CompactGap>
            {comparable
              ? "The stated hedged and unhedged amounts do not reconcile to stated gross floating-rate debt."
              : "Comparable hedged and unhedged amounts in one currency are needed for the split."}
          </CompactGap>
        }
        table={writtenTable(sourceOf(table), href)}
      />
    );
  const written =
    unhedgedShare === null ? null : /^(\d+(?:\.\d+)?)%$/.exec(unhedgedShare.text.trim());
  const shareText = written?.[1] ? displayNumber(written[1], "%") : null;
  const rows = [
    hedged,
    unhedged,
    ...(gross ? [{ name: "Gross floating-rate debt", line: gross.line, text: grossText }] : []),
  ];
  return (
    <LeadFigure
      span={12}
      label={HEDGED}
      title={HEDGED}
      legend={
        <>
          <Key tone="primary">Hedged</Key>
          <Key tone="secondary">Unhedged</Key>
        </>
      }
      trace={<Trace href={href(table.line)} name={HEDGED} />}
      figure={
        <div
          role="img"
          aria-label={`Floating-rate debt: Hedged floating-rate debt ${hedged.text}; Unhedged floating-rate debt ${unhedged.text}.`}
          className="flex min-w-0 flex-col gap-2"
        >
          <div aria-hidden="true" className="flex h-4 w-full gap-0.5 overflow-hidden rounded-ds-xs">
            <span
              data-segment="hedged"
              className="h-full bg-chart-1"
              style={{ width: share(hedged.value.value / total) }}
            />
            <span
              data-segment="unhedged"
              className="h-full bg-chart-2"
              style={{ width: share(unhedged.value.value / total) }}
            />
          </div>
          <div aria-hidden="true" className="flex flex-wrap justify-between gap-x-4 gap-y-1">
            <span className="flex flex-col">
              <span className="text-small text-text-secondary">Hedged</span>
              <span className="text-small text-text-primary tabular-nums">
                {compactMoney(hedged.value)}
              </span>
            </span>
            <span className="flex flex-col items-end">
              <span className="text-small text-text-secondary">Unhedged</span>
              <span className="text-small text-text-primary tabular-nums">
                {compactMoney(unhedged.value)}
                {shareText && ` · ${shareText}`}
              </span>
            </span>
          </div>
        </div>
      }
      table={{
        head: ["Metric", "Amount"],
        rows: rows.map((item) => ({
          label: item.name,
          cells: [readerCell(item.text) || null],
          end:
            item.line === undefined ? undefined : <Trace href={href(item.line)} name={item.name} />,
        })),
        endHeading: "Source",
      }}
    />
  );
}

const hasSupplied = (table: ReturnType<typeof macroTerms>["hedges"]) =>
  Boolean(table?.rows.some(({ cells }) => cells.some((cell) => readCell(cell).kind !== "gap")));

function sourcedTile(
  lead: LeadProps,
  lines: readonly (number | undefined)[],
  content: ReactNode,
): ModuleSlotContent {
  return { presentation: "tile", sectionLines: slotSections(lead.entry, lines), content };
}

function rateSlot(lead: LeadProps) {
  const { entry } = lead;
  const href = leadHref(lead);
  const table = macroShockTable(entry, "rate");
  if (table?.rows.length)
    return sourcedTile(
      lead,
      [table.line],
      <RateLadderTile
        table={table}
        currency={macroCurrency(entry)}
        href={href}
        span={12}
        title={LADDER}
      />,
    );
  const sensitivity = sensitivityTable(entry);
  return sensitivity
    ? sourcedTile(lead, [sensitivity.line], <SensitivityTile table={sensitivity} href={href} />)
    : slotPassages(lead, ["chart data: rate sensitivity", "interest rate shock"]);
}

const slots: readonly ModuleSlot[] = [
  { id: "rate-sensitivity", size: "chart", title: LADDER, label: "Rates", read: rateSlot },
  {
    id: "floating-rate-debt",
    size: "list",
    title: HEDGED,
    label: "Floating-rate debt",
    read: (lead) => {
      const table = registerTable(lead.entry, "T2F.4", ["Metric", "Amount"]);
      return table?.rows.length
        ? sourcedTile(
            lead,
            [table.line],
            <HedgedTile
              table={table}
              unhedgedShare={hedgeSplit(lead.entry)?.unhedgedShare ?? null}
              href={leadHref(lead)}
            />,
          )
        : null;
    },
  },
  {
    id: "all-in-cover",
    size: "metric",
    title: "All-in cover",
    label: "All-in cover",
    read: (lead) => {
      const value = macroShockTable(lead.entry, "rate")?.rows.length
        ? null
        : retainedRate(lead.entry);
      if (value)
        return sourcedTile(
          lead,
          [],
          <RetainedCoverTile retained={value} href={leadHref(lead)} span={12} />,
        );
      // G-14: a card only when the handoff writes the figure; otherwise the unfilled-slot path.
      const written = allInCover(lead.entry);
      return written
        ? sourcedTile(
            lead,
            [],
            <WrittenFigureTile
              title="All-in cover"
              figure={written}
              href={leadHref(lead)}
              span={12}
            />,
          )
        : null;
    },
  },
  {
    id: "currency-strengthening",
    size: "chart",
    title: "Foreign-currency strengthening",
    label: "Currency shocks",
    read: (lead) => {
      const table = macroShockTable(lead.entry, "fx");
      return table?.rows.length
        ? sourcedTile(
            lead,
            [table.line],
            <FxShocksTile
              table={table}
              currency={macroCurrency(lead.entry)}
              href={leadHref(lead)}
              span={12}
            />,
          )
        : slotPassages(lead, ["currency shock"]);
    },
  },
  {
    id: "currency-share",
    size: "chart",
    title: "Foreign-currency share",
    label: "Currency share",
    read: (lead) => {
      // G-14: a figure card only when the handoff writes the figure. Without one, the module's own
      // limitation on foreign currency stays as the gap card; with neither, the unfilled-slot path.
      const written = currencyShare(lead.entry);
      if (written)
        return sourcedTile(
          lead,
          [],
          <WrittenFigureTile
            title="Foreign-currency share"
            figure={written}
            href={leadHref(lead)}
            span={12}
          />,
        );
      const gap = foreignGap(lead.entry);
      return gap
        ? {
            ...sourcedTile(
              lead,
              [],
              <ForeignShareTile fxGap={gap} href={leadHref(lead)} span={12} />,
            ),
            indicator: "gap",
          }
        : null;
    },
  },
  {
    id: "hedge-terms",
    size: "table",
    title: "Hedge terms",
    label: "Hedge terms",
    read: (lead) => {
      const { hedges, fxExposure } = macroTerms(lead.entry);
      // G-6: a table whose every cell is a stated "Not supplied" holds nothing to draw.
      return hasSupplied(hedges) || hasSupplied(fxExposure)
        ? sourcedTile(
            lead,
            [hedges?.line, fxExposure?.line],
            <HedgeTermsTile
              hedges={hedges}
              terms={hedgeTerms(lead.entry)}
              currency={macroCurrency(lead.entry)}
              exposures={fxExposure}
              href={leadHref(lead)}
            />,
          )
        : null;
    },
  },
  {
    id: "hedge-dates",
    size: "list",
    title: "Hedge dates",
    label: "Hedge dates",
    read: (lead) => datedSlot(lead, "Hedges", "Hedge dates"),
  },
  {
    id: "macro-and-hedging-view",
    size: "prose",
    title: "Macro and hedging view",
    label: "Macro and hedging view",
    read: (lead) =>
      slotPassages(lead, [
        "macro and hedging view",
        "macro-exposure summary",
        "credit implication",
      ]),
  },
  {
    id: "macro-findings",
    size: "prose",
    title: "Findings",
    label: "Findings",
    read: (lead) =>
      slotPassages(lead, ["key findings", "contrary evidence and what would change the view"]),
  },
];

export const MacroLead = withDraws(() => null, ["figures", "events"]);

MacroLead.slots = slots.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
