import { useContext, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { MissingMark } from "@/components/gap/MissingValue";
import { cx } from "@/utils/cx";
import { BarCell } from "@/components/kit/BarCell";
import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import { DataTable, type DataTableColumn } from "@/components/application/table/data-table";
import { exactDifference, readDecimal } from "@/utils/decimalText";
import { displayNumber, type NumberContext } from "@/utils/displayNumber";
import {
  blocked,
  containsReference,
  type OutputEntry,
  type Table,
  unitLabel,
} from "../publishedReport";
import { namedRow, namedTable } from "../reportView";
import { amount, distinct, sharePosition, ticks } from "../visuals/visualData";
import { changeSign, changeText, tone } from "../signal";
import { share } from "./Downside";
import { hedgeTerms, type HedgeTerm, type LabelledFigure } from "./leads/rateShockData";
import { sourceOf, writtenTable } from "./leads/written";
import { Bento, Figure } from "./overview/Tile";
import {
  CompactGap,
  Disclosure,
  GapCell,
  LeadFigure,
  LeadGap,
  LeadTile,
  NamedCard,
  statedGap,
  Trace,
} from "./leads/parts";
import { readerCell, registerTable } from "./leads/read";

const RATE = [
  "Shock",
  "Rate shock",
  "Added annual interest before hedges",
  "Added annual interest after hedges",
  "Cash interest after the shock",
  "Interest coverage after the shock",
  "Change in interest coverage",
  "Free cash flow after the shock",
  "Added interest as share of EBITDA",
];
const FX = [
  "Shock",
  "Currency move",
  "Change in debt",
  "Total debt after the move",
  "Change in EBITDA",
  "Total leverage after the move",
];

function canonicalTable(entry: OutputEntry, id: string, title: string, headers: string[]) {
  const matches = (id ? [title, `${id} ${title}`] : [title]).flatMap(
    (name) => namedTable(entry, name, headers) ?? [],
  );
  const matched = matches.length === 1 ? matches[0] : undefined;
  const signature = matched?.headers.join("|");
  const expected = headers.join("|");
  return signature === expected || signature === `${expected}|Source` ? matched : undefined;
}

export function retainedRate(entry: OutputEntry) {
  const ledger = canonicalTable(entry, "", "Calculations", [
    "ID",
    "Calculation",
    "Inputs",
    "Result",
    "Source",
  ]);
  const source = namedTable(entry, "Macro-exposure summary", [
    "Exposure",
    "Measure",
    "Hedge or offset",
    "Cash effect",
    "Creditor consequence",
    "Source",
  ]);
  if (!hasRetainedRateHeaders(source)) return null;
  const floating = namedRow(source, ({ cells }) => cells[0] === "Floating-rate debt (Term SOFR)");
  const impact = namedRow(ledger, ({ cells }) => cells[0] === "R4");
  const cover = namedRow(ledger, ({ cells }) => cells[0] === "R9");
  const parsed = retainedRateInputs(floating, cover);
  if (!impact || !cover || !floating || !parsed) return null;
  if (!retainedRateRowsMatch(floating, impact, cover, parsed)) return null;
  const { currency, money, bp, after, before } = parsed;
  const basis = entry.sections
    .filter(({ heading }) => heading === "Calculations")
    .flatMap(({ blocks }) => blocks)
    .find(
      (block) =>
        block.type === "text" &&
        block.text.startsWith(`All amounts are ${currency} million`) &&
        !containsReference(block.text),
    );
  return {
    currency,
    money,
    bp,
    after,
    before,
    cashLine: impact.line,
    coverLine: cover.line,
    basis: basis?.type === "text" ? basis.text : undefined,
  };
}

function hasRetainedRateHeaders(source: Table | undefined) {
  return (
    source?.headers.join("|") ===
    "Exposure|Measure|Hedge or offset|Cash effect|Creditor consequence|Source"
  );
}

function retainedRateInputs(
  floating: Table["rows"][number] | undefined,
  cover: Table["rows"][number] | undefined,
) {
  const cash = /^([A-Z]{3}) ([\d,.]+) million a year per (\d+) bp$/.exec(floating?.cells[3] ?? "");
  const ratio = /^(\d+(?:\.\d+)?)x; ratio \d+(?:\.\d+)?; (\d+(?:\.\d+)?)x before the shock$/.exec(
    cover?.cells[3] ?? "",
  );
  const [, currency, money, bp] = cash ?? [];
  const [, after, before] = ratio ?? [];
  if (!currency || !money || !bp || !after || !before || amount(money) === null) return null;
  return { currency, money, bp, after, before };
}

function retainedRateRowsMatch(
  floating: Table["rows"][number],
  impact: Table["rows"][number],
  cover: Table["rows"][number],
  parsed: NonNullable<ReturnType<typeof retainedRateInputs>>,
) {
  const { money, bp, after, before } = parsed;
  return (
    floating.cells[2] === "None disclosed" &&
    floating.cells[4] === `All-in cover ${before}x to ${after}x` &&
    impact.cells[1] === `${bp} bp cash-interest impact on unhedged floating debt` &&
    impact.cells[3] === money &&
    cover.cells[1] === "All-in cover after the shock (reported EBITDA over debt interest plus rent)"
  );
}

export function macroCurrency(entry: OutputEntry) {
  const operands = canonicalTable(entry, "T2F.1", "Sourced operands", [
    "Operand",
    "Value",
    "Basis",
  ]);
  const statedCurrency =
    namedRow(operands, ({ cells }) => cells[0] === "Reporting currency")?.cells[1] ?? "";
  return /^[A-Z]{3}$/.test(statedCurrency) ? statedCurrency : "";
}

export function macroShockTable(entry: OutputEntry, measure: "rate" | "fx") {
  return measure === "rate"
    ? canonicalTable(entry, "T2F.3", "Interest rate shock", RATE)
    : canonicalTable(entry, "T2F.4", "Currency shock", FX);
}

export function macroTerms(entry: OutputEntry) {
  const hedges =
    canonicalTable(entry, "T2F.5", "Hedging", ["Item", "Value", "Convention"]) ??
    namedTable(entry, "T2F.3 — Hedging register", [
      "Hedge Type",
      "Notional",
      "Instrument Covered",
      "Rate / Strike",
      "Maturity",
      "Coverage Status",
      "Limitation",
      "Source",
    ]) ??
    registerTable(entry, "T2F.3", ["Hedge Type", "Notional"]);
  const fxExposure =
    namedTable(entry, "T2F.6 — FX exposure and mismatch register", [
      "Exposure Type",
      "Natural Hedge?",
      "Limitation",
      "Source",
    ]) ?? registerTable(entry, "T2F.6", ["Exposure Type", "Natural Hedge?", "Limitation"]);
  return { hedges, fxExposure };
}

export function macroView(entry: OutputEntry) {
  if (
    entry.output.module !== "CP-2E" ||
    entry.output.parseError ||
    entry.output.state?.established === false ||
    blocked(entry)
  )
    return null;
  const currency = macroCurrency(entry);
  const rate = macroShockTable(entry, "rate");
  const fx = macroShockTable(entry, "fx");
  const { hedges, fxExposure } = macroTerms(entry);
  const fxGap = foreignGap(entry);
  const retained = rate?.rows.length ? null : retainedRate(entry);
  if (
    !retained &&
    !rate?.rows.length &&
    !fx?.rows.length &&
    !hedges?.rows.length &&
    !fxExposure?.rows.length
  )
    return null;
  return { currency, rate, fx, hedges, fxExposure, fxGap, retained, terms: hedgeTerms(entry) };
}

/** The module's stated limitation on foreign-currency exposure: its words and the row's line. */
type ForeignGap = { line: number; text: string };

const FOREIGN_WORDS = /\b(?:currenc(?:y|ies)|foreign|FX)\b/i;

/**
 * The Gaps register's FX row. The contract's register labels it ("FX register" under Affected
 * analysis, the limitation under Effect); a run's register writes "Gap | Why it matters |
 * Conclusion affected | Severity", where the one gap that names currency or foreign sales is it.
 */
function foreignGap(entry: OutputEntry): ForeignGap | undefined {
  const labelled = namedTable(entry, "Gaps", [
    "Gap",
    "Severity",
    "Affected analysis",
    "Effect",
    "Remediation",
    "Source",
  ]);
  const row = namedRow(labelled, ({ cells }) => cells[2] === "FX register" && Boolean(cells[3]));
  if (row?.cells[3]) return { line: row.line, text: row.cells[3] };
  const stated = namedTable(entry, "Gaps", ["Gap", "Why it matters", "Conclusion affected"]);
  const gap = stated?.headers.indexOf("Gap") ?? -1;
  const named = namedRow(stated, ({ cells }) => FOREIGN_WORDS.test(cells[gap] ?? ""));
  return named?.cells[gap] ? { line: named.line, text: named.cells[gap] } : undefined;
}

function moneyPosition(text: string, currency: string) {
  if (!currency) return null;
  const normalized = text.replaceAll("−", "-");
  const standard = amount(normalized);
  if (standard !== null) return standard;
  const stated = /^(-?)([A-Z]{3})\s*(-?[\d,]+(?:\.\d+)?)\s*(?:million|m)$/.exec(normalized);
  return stated?.[2] === currency ? amount(`${stated[1] ?? ""}${stated[3] ?? ""}`) : null;
}

function missingCell(text: string) {
  return (
    !text ||
    /^(?:—|n\.a\.|Not (?:stated|supplied|calculated|calculable|applicable)\b.*|∅ G\d+(?: n\.m\.)?)$/i.test(
      text,
    )
  );
}

type Href = (line: number) => string;
type Span = 4 | 6 | 8 | 12;
export type MacroData = NonNullable<ReturnType<typeof macroView>>;

/** A rate-shock row the figure can place: a positive bp step, before hedges and after on one basis. */
function rateRow(cells: readonly string[], currency: string) {
  const step = /^(\d+)(?:\s*bp)?$/.exec(cells[1] ?? "")?.[1];
  const gross = cells[2] ?? "";
  const net = cells[3] ?? "";
  const before = moneyPosition(gross, currency);
  const after = moneyPosition(net, currency);
  if (
    !step ||
    !Number.isSafeInteger(Number(step)) ||
    Number(step) <= 0 ||
    before === null ||
    before < 0 ||
    (after === null && !missingCell(net)) ||
    (after !== null && (after < 0 || after > before))
  )
    return null;
  return { step: `+${step} bp`, gross, net, before, after };
}

const AFTER = "After hedges";

const ONE_AMOUNT = /^([+−-]?)([A-Z]{3})\s*([+−-]?[\d,]+(?:\.\d+)?)\s*(?:million|m)$/;

/**
 * A shock cell that is one amount in the reporting currency's millions, in whole millions
 * (D-18); any other cell as the reader reads it. The table view and the pane keep it as written.
 */
function drawnMillions(text: string, currency: string, context: NumberContext = "inline") {
  const read = readerCell(text);
  const [, sign = "", code, digits = ""] = ONE_AMOUNT.exec(read) ?? [];
  const figure = `${sign}${digits}`;
  return code === currency && readDecimal(figure)
    ? displayNumber(figure, `${currency} millions`, context)
    : read;
}

/** A cell that is one multiple, at two places (D-18); any other cell as the reader reads it. */
function drawnMultiple(text: string, context: NumberContext) {
  const read = readerCell(text);
  const figure = /^(.*\d)\s*x$/.exec(read)?.[1] ?? "";
  return readDecimal(figure) ? displayNumber(figure, "x", context) : read;
}

const MILLIONS = /(?:\d|\b)(?:million|m)$/;

/**
 * The unit of a grid's money cells as the table states it: the currency and its millions when every
 * stated cell writes them ("USD 8.00m"), else the reporting currency alone; the page adds no magnitude.
 */
function statedMoneyUnit(texts: readonly string[], currency: string) {
  const stated = texts.map((text) => text.trim()).filter((text) => text && !missingCell(text));
  return stated.length && stated.every((text) => MILLIONS.test(text))
    ? unitLabel(`${currency} millions`)
    : currency;
}

type RateRow = NonNullable<ReturnType<typeof rateRow>> & { line: number };

const BEFORE = "Before hedges";

/** A cell's amount as plain digits when it is one amount in the reporting currency's millions. */
function plainMillions(text: string, currency: string) {
  const [, sign = "", code, digits = ""] = ONE_AMOUNT.exec(readerCell(text)) ?? [];
  return code === currency && readDecimal(`${sign}${digits}`)
    ? `${sign}${digits.replaceAll(",", "")}`
    : null;
}

/**
 * The change after hedges against before hedges, as the kit badge: `changeText` on the two written
 * amounts. The tone is `tone()`'s answer for the written change; nothing is classified here. Null when either
 * amount is not one stated amount or the base is not positive.
 */
function hedgeChange(row: RateRow, currency: string) {
  const before = plainMillions(row.gross, currency);
  const after = row.after === null ? null : plainMillions(row.net, currency);
  if (before === null || after === null) return null;
  const change = exactDifference(after, before);
  if (change === null) return null;
  const text = changeText(change, `${currency} millions`, {
    priorPeriod: "before hedges",
    currentPeriod: "after hedges",
    priorValue: before,
  });
  const sign = changeSign(change);
  if (text === null || sign === null) return null;
  return deltaBadgeProps({
    text,
    sign,
    tone: tone("added_interest", change),
  });
}

/** One bar of a shock's pair: its label, the stated figure, then the bar at its share of the scale. */
function ShockBar({
  label,
  figure,
  at,
  tone,
}: {
  label: string;
  figure: string;
  at: number;
  tone: string;
}) {
  return (
    <span className="grid grid-cols-[7rem_4.5rem_1fr] items-center gap-x-2">
      <span className="text-caption text-text-secondary">{label}</span>
      <Figure className="text-small">{figure}</Figure>
      <span aria-hidden="true" className="flex h-3 min-w-0">
        <span
          data-case={label}
          className={`h-full rounded-ds-xs ${tone}`}
          style={{ width: share(at) }}
        />
      </span>
    </span>
  );
}

/** Each shock's two bars, before and after hedges, grouped; a missing after figure is its gap, not a bar. */
function ShockGroups({
  rows,
  currency,
  top,
  label,
  href,
}: {
  rows: readonly RateRow[];
  currency: string;
  top: number;
  label: string;
  href: Href;
}) {
  return (
    <ul aria-label={label} className="flex flex-col">
      {rows.map((row) => {
        const badge = hedgeChange(row, currency);
        const net = readerCell(row.net);
        const gap = row.after === null ? statedGap(net) : null;
        return (
          <li
            key={row.line}
            className="flex items-start justify-between gap-3 border-t border-border-hairline py-3 first:border-t-0 first:pt-0"
          >
            <span className="flex min-w-0 flex-1 flex-col gap-1.5">
              <span className="text-small font-medium text-text-primary">{row.step}</span>
              <ShockBar
                label={BEFORE}
                figure={drawnMillions(row.gross, currency)}
                at={row.before / top}
                tone="bg-chart-1"
              />
              {row.after === null ? (
                <GapCell
                  word={gap?.word ?? (net || "Not stated")}
                  reason={gap?.reason}
                  className="font-body"
                />
              ) : (
                <ShockBar
                  label={AFTER}
                  figure={drawnMillions(row.net, currency)}
                  at={row.after / top}
                  tone="bg-chart-2"
                />
              )}
              {badge && <DeltaBadge {...badge} />}
            </span>
            <Trace href={href(row.line)} name={row.step} />
          </li>
        );
      })}
    </ul>
  );
}

/** Deploy VII's rate-shock grid: added annual interest per shock, as a before and an after bar. */
export function RateLadderTile({
  table,
  currency,
  href,
  span,
  title = "Added annual interest",
}: {
  table: Table;
  currency: string;
  href: Href;
  span: Span;
  title?: string;
}) {
  const read = table.rows.map(({ cells, line }) => ({
    line,
    row: rateRow(cells, currency),
    cells,
  }));
  const drawn = read.flatMap(({ line, row }) => (row ? [{ line, ...row }] : []));
  const placed = drawn.length > 0 && distinct(drawn.map(({ step }) => step));
  const top = ticks([0, ...drawn.map(({ before }) => before)]).at(-1)?.value || 1;
  const unit = statedMoneyUnit(
    drawn.flatMap(({ gross, net }) => [gross, net]),
    currency,
  );
  const reading = drawn
    .map(
      ({ step, gross, net }) =>
        `${step}: before hedges ${drawnMillions(gross, currency)}, after hedges ${net ? drawnMillions(net, currency) : "not stated"}`,
    )
    .join("; ");
  const left = read
    .filter(({ row }) => !row)
    .map(
      ({ cells }) =>
        `This page could not place ${readerCell(cells[0] ?? "")}; the table has it as written.`,
    );
  return (
    <LeadFigure
      span={span}
      label={title}
      title={title}
      basis={placed ? unit : undefined}
      // The grid has no row control, so its pane carries every row as written (D-18).
      trace={<Trace href={href(table.line)} name="Added annual interest" written={placed} />}
      figure={
        placed ? (
          <ShockGroups
            rows={drawn}
            currency={currency}
            top={top}
            label={`Added annual interest by rate shock, in ${unit}: ${reading}.`}
            href={href}
          />
        ) : (
          <CompactGap>
            This page could not read comparable added annual interest for each rate shock.
          </CompactGap>
        )
      }
      table={writtenTable(sourceOf(table), href)}
      notes={placed ? left : []}
    />
  );
}

/** A currency-shock move the figure can place: the stated strengthening share. */
function fxMove(cells: readonly string[]) {
  const text = cells[1] ?? "";
  const pct = /^(\d+(?:\.\d+)?)%$/.exec(text);
  const position = pct ? Number(pct[1]) / 100 : sharePosition(text);
  const direction = /^Foreign currency strengthens, (?:first|second|third) move$/.test(
    cells[0] ?? "",
  );
  return direction && position !== null && position > 0 && position <= 1
    ? { position, text }
    : null;
}

/** Each measure of the grid: its cells by move, a bar only for a number on the measure's own unit. */
function fxRows(table: Table, currency: string) {
  return FX.slice(2).map((measure, index) => {
    const column = index + 2;
    const leverage = index === 3;
    const unit = leverage ? "x" : currency;
    const read = (text: string) =>
      leverage ? amount(text.replace(/x$/, "")) : moneyPosition(text, currency);
    const shown = leverage
      ? unit
      : statedMoneyUnit(
          table.rows.map(({ cells: row }) => row[column] ?? ""),
          currency,
        );
    const cells = table.rows.map(({ cells: row }) => {
      const text = row[column] ?? "";
      return { text, value: unit ? read(text) : null };
    });
    const placed = cells.flatMap(({ value }) => (value !== null && value >= 0 ? [value] : []));
    const top = Math.max(0, ...placed);
    // Bars only where they tell the moves apart: a range under a tenth of the scale is figures only.
    const bars = top > 0 && Math.max(...placed) - Math.min(...placed) >= top / 10;
    return {
      measure: shown ? `${measure} (${shown})` : measure,
      bars,
      cells: cells.map(({ text, value }) => ({
        text: leverage ? drawnMultiple(text, "grid") : drawnMillions(text, currency, "grid"),
        share: value === null || value < 0 ? null : top > 0 ? value / top : 0,
      })),
    };
  });
}

const FX_TITLE = "Foreign-currency strengthening";

/** Deploy VII's currency-shock grid: every measure against every stated move, in one compact table. */
export function FxShocksTile({
  table,
  currency,
  href,
  span,
}: {
  table: Table;
  currency: string;
  href: Href;
  span: Span;
}) {
  const moves = table.rows.map(({ cells }) => fxMove(cells));
  const readable =
    moves.length > 1 &&
    moves.every(Boolean) &&
    new Set(moves.map((item) => item?.position)).size === moves.length;
  const rows = readable ? fxRows(table, currency) : [];
  return (
    <LeadFigure
      span={span}
      label={FX_TITLE}
      title={FX_TITLE}
      // The grid has no row control, so its pane carries every row as written (D-18).
      trace={<Trace href={href(table.line)} name={FX_TITLE} written={readable} />}
      figure={
        readable ? (
          <table className="w-full max-w-3xl border-collapse text-small">
            <caption className="sr-only">{`${FX_TITLE}, by currency move`}</caption>
            <thead>
              <tr className="border-b border-border-hairline">
                {moves.map((move, at) => (
                  <th
                    key={at}
                    scope="col"
                    className="px-2 pb-2 text-left text-caption font-medium text-text-tertiary"
                  >
                    {move?.text}
                  </th>
                ))}
              </tr>
            </thead>
            {rows.map((row) => (
              <tbody key={row.measure} className="border-b border-border-hairline">
                <tr>
                  <th
                    scope="colgroup"
                    colSpan={moves.length}
                    className="pt-2.5 text-left text-small font-medium wrap-anywhere text-text-secondary"
                  >
                    {row.measure}
                  </th>
                </tr>
                <tr>
                  {row.cells.map((cell, at) =>
                    row.bars ? (
                      <td key={at} data-bar-cell="" className="px-2 pt-1 pb-2.5">
                        <BarCell text={cell.text} share={cell.share} />
                      </td>
                    ) : (
                      <td key={at} className="px-2 pt-1 pb-2.5">
                        <Figure className="text-small">{cell.text}</Figure>
                      </td>
                    ),
                  )}
                </tr>
              </tbody>
            ))}
          </table>
        ) : (
          <CompactGap>This page could not read two or more distinct currency moves.</CompactGap>
        )
      }
      table={writtenTable(sourceOf(table), href)}
    />
  );
}

/** The retained one-step rate test: all-in cover before and after, and the added cash interest. */
export function RetainedCoverTile({
  retained,
  href,
  span,
}: {
  retained: NonNullable<MacroData["retained"]>;
  href: Href;
  span: Span;
}) {
  const { before, after, bp, currency, money } = retained;
  const shock = `+${bp} bp`;
  const measure = "Reported EBITDA over debt interest plus rent";
  const figures = [
    { name: "Before the shock", text: displayNumber(before, "x") },
    { name: shock, text: displayNumber(after, "x") },
  ];
  return (
    <LeadFigure
      span={span}
      label="All-in cover"
      title="All-in cover"
      basis={measure}
      trace={<Trace href={href(retained.coverLine)} name="All-in cover" />}
      figure={
        <div
          role="img"
          aria-label={`All-in cover: ${figures.map(({ name, text }) => `${name} ${text}`).join(", ")}.`}
          className="flex flex-wrap items-end gap-x-6 gap-y-2"
        >
          {figures.map(({ name, text }, at) => (
            <span key={name} className="flex items-end gap-6">
              {at > 0 && (
                <span aria-hidden="true" className="pb-1 text-text-tertiary">
                  →
                </span>
              )}
              <span aria-hidden="true" className="flex flex-col gap-0.5">
                <span className="text-caption text-text-tertiary">{name}</span>
                <Figure className="text-h3 font-medium">{text}</Figure>
              </span>
            </span>
          ))}
        </div>
      }
      table={{
        head: ["Measure", "Before the shock", shock],
        rows: [{ label: measure, cells: [`${before}x`, `${after}x`] }],
      }}
      notes={[
        <span key="cash" className="flex flex-wrap items-center gap-2">
          <span>
            Annual cash interest increases by{" "}
            <strong className="font-mono font-medium text-text-primary">
              {displayNumber(money, `${currency} millions`)}
            </strong>{" "}
            under the recorded shock.
          </span>
          <Trace href={href(retained.cashLine)} name="Added annual cash interest" />
        </span>,
        <span key="after" role="note">
          No separate after-hedges result was established.
        </span>,
        ...(retained.basis ? [retained.basis] : []),
      ]}
    />
  );
}

/** What share of the business is in foreign currency: the module's own limitation, or the gap. */
function ForeignShareTile({
  fxGap,
  href,
  span,
}: {
  fxGap: MacroData["fxGap"];
  href: Href;
  span: Span;
}) {
  const reason = fxGap?.text
    ? readerCell(fxGap.text)
    : "This page could not read a foreign-currency share.";
  return (
    <LeadGap
      span={span}
      label="Foreign-currency share"
      title="Foreign-currency share"
      reason={reason}
      trace={fxGap && <Trace href={href(fxGap.line)} name="Currency exposure limitation" />}
    />
  );
}

type TermRow = { id: string; cells: readonly ReactNode[] };

const HEDGE_COLUMNS = ["Instrument", "Notional", "Covered", "Rate / Strike", "Maturity"];

const missing = (reason: string | null) => (
  <MissingMark label={reason ? `Not supplied: ${reason}` : "Value not available"} />
);

/** The hedge terms as the module writes them, in its column order; a gap is a dash with its reason. */
function hedgeRows(terms: readonly HedgeTerm[], currency: string): TermRow[] {
  return terms.map((term) => ({
    id: String(term.line),
    cells: [
      readerCell(term.instrument),
      term.notional.reason !== null || !term.notional.text.trim()
        ? missing(term.notional.reason)
        : drawnMillions(term.notional.text, currency),
      readerCell(term.covered),
      readerCell(term.rateStrike),
      readerCell(term.maturity),
    ],
  }));
}

/** Any other written hedge register: its own headings and cells, no source column. */
function writtenRows(table: Table): { columns: string[]; rows: TermRow[] } {
  const keep = table.headers.flatMap((header, at) => (header === "Source" ? [] : [at]));
  return {
    columns: keep.map((at) => table.headers[at] ?? ""),
    rows: table.rows.map((row) => ({
      id: String(row.line),
      cells: keep.map((at) => readerCell(row.cells[at] ?? "") || null),
    })),
  };
}

function TermsTable({
  label,
  columns,
  rows,
}: {
  label: string;
  columns: readonly string[];
  rows: readonly TermRow[];
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const [overflows, setOverflows] = useState(false);

  useLayoutEffect(() => {
    const wrap = wrapRef.current;
    if (!wrap) return;
    const measure = () => {
      const region = wrap.querySelector<HTMLElement>("[role='region']");
      setOverflows(Boolean(region && region.scrollWidth > region.clientWidth + 1));
    };
    measure();
    const resizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    resizes?.observe(wrap);
    const region = wrap.querySelector<HTMLElement>("[role='region']");
    if (region) resizes?.observe(region);
    return () => {
      resizes?.disconnect();
    };
  }, [columns.length, rows.length]);

  const defined: DataTableColumn<TermRow>[] = columns.map((header, at) => {
    const numeric = header === "Notional";
    return {
      key: String(at),
      header,
      numeric,
      cell: (row) => {
        const value = row.cells[at];
        if (value === null || value === undefined || value === "") return value;
        return (
          <div
            className={cx(
              "py-2 leading-snug",
              numeric
                ? "whitespace-nowrap"
                : "max-w-[32ch] min-w-[7rem] whitespace-normal wrap-break-word",
            )}
          >
            {value}
          </div>
        );
      },
    };
  });
  // Inside a card of the same name the table's own region would be a second one (G-6).
  const inCard = useContext(NamedCard) === label;
  return (
    <div
      ref={wrapRef}
      data-overflows={overflows ? "true" : undefined}
      className="cs-mod-table-wrap relative w-full max-w-full min-w-0 overflow-hidden [&>div[role='region']]:w-full [&>div[role='region']]:max-w-full [&>div[role='region']]:min-w-0 [&_[role='grid']_tr]:h-auto [&_[role='grid']_tr]:min-h-10 [&_[role='grid']_td]:align-top [&_[role='grid']_th]:py-2.5"
    >
      <DataTable
        label={inCard ? `${label} table` : label}
        columns={defined}
        rows={rows}
        rowId={(row) => row.id}
      />
      {overflows && (
        <>
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-0 right-0 bottom-7 w-6 bg-gradient-to-l from-surface-card/90 to-transparent"
          />
          <p className="border-t border-border-hairline bg-surface-subtle px-3 py-1.5 text-caption text-text-secondary">
            Scroll horizontally to view all hedge term columns →
          </p>
        </>
      )}
    </div>
  );
}

/** The hedge register (always open, a table in the module's column order) and any currency exposure register. */
export function HedgeTermsTile({
  hedges,
  terms,
  currency = "",
  exposures,
  href,
}: {
  hedges: Table | undefined;
  terms?: readonly HedgeTerm[] | null;
  currency?: string;
  exposures?: Table | undefined;
  href: Href;
}) {
  const exposed = exposures ? writtenTable(sourceOf(exposures), href) : undefined;
  const line = hedges?.line ?? exposures?.line;
  if ((!hedges && !exposed) || line === undefined) return null;
  const other = hedges && !terms?.length ? writtenRows(hedges) : null;
  return (
    <LeadTile
      span={12}
      label="Hedge terms"
      title="Hedge terms"
      trace={<Trace href={href(line)} name="Hedge terms" />}
      className="w-full self-start"
    >
      {terms?.length ? (
        <TermsTable label="Hedge terms" columns={HEDGE_COLUMNS} rows={hedgeRows(terms, currency)} />
      ) : (
        other && <TermsTable label="Hedge terms" columns={other.columns} rows={other.rows} />
      )}
      {exposed && (
        <Disclosure
          label="Published currency exposures"
          summary="Show the published currency exposures"
          table={exposed}
        />
      )}
    </LeadTile>
  );
}

/** A figure CP-2E writes under a label (all-in cover, currency share), as written, with its trace. */
export function WrittenFigureTile({
  title,
  figure,
  href,
  span,
}: {
  title: string;
  figure: LabelledFigure;
  href: Href;
  span: Span;
}) {
  return (
    <LeadFigure
      span={span}
      label={title}
      title={title}
      trace={<Trace href={href(figure.line)} name={title} />}
      figure={<Figure className="text-h3 font-medium">{readerCell(figure.text)}</Figure>}
    />
  );
}

/** CP-2E's figures that the Deploy VII tables carry: rate grid, currency grid, retained test, terms. */
export function MacroSensitivity({ data, href }: { data: MacroData; href: Href }) {
  const { retained, rate, fx, fxExposure, fxGap, hedges, currency, terms } = data;
  return (
    <Bento>
      {rate?.rows.length ? (
        <RateLadderTile table={rate} currency={currency} href={href} span={12} />
      ) : null}
      {retained && <RetainedCoverTile retained={retained} href={href} span={12} />}
      {fx?.rows.length ? (
        <FxShocksTile table={fx} currency={currency} href={href} span={12} />
      ) : null}
      {fxGap && <ForeignShareTile fxGap={fxGap} href={href} span={12} />}
      <HedgeTermsTile
        hedges={hedges}
        terms={terms}
        currency={currency}
        exposures={fxExposure}
        href={href}
      />
    </Bento>
  );
}
