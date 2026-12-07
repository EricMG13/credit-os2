import type { ReactNode } from "react";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { withoutInstrumentCode } from "../drawnNames";
import {
  blocked,
  classifySections,
  evidencePath,
  type OutputEntry,
  type Row,
  type Table,
} from "../publishedReport";
import { PublishedSource } from "./PublishedTrace";
import { basisText } from "./leads/foundation/foundationData";
import { financialCell } from "./leads/foundation/financialSlots";
import { readCell } from "./leads/kit/numbers";
import { safeText } from "./leads/kit/reader";
import { columnOf, latestReportedItem, tableUnder } from "./leads/kit/tables";
import { registerCandidates, uniqueColumnOf } from "./leads/read";
import type { LeadProps } from "./leads/types";
import { scrollRegion } from "./overview/useFrameWidth";

const BASES = [
  ["Reported EBITDA"],
  ["Issuer-Adjusted EBITDA", "Issuer Adjusted EBITDA", "Adjusted EBITDA"],
  ["Covenant EBITDA"],
] as const;
const LEVERAGE_HEADERS = BASES.map((names) =>
  names.flatMap((name) => [name.toLowerCase(), `cumulative leverage (${name.toLowerCase()})`]),
);
const CUMULATIVE_LEVERAGE = /^cumulative leverage(?:\s*\(.+\))?$/i;
const COLS_L = "Tranche|Principal|Spread / Margin|Maturity|Ranking".split("|");
const HEADERS = [...COLS_L, ...BASES.map(([name]) => name)];
const DEBT_STACK = "Chart data: debt stack";
const TBLS = [
  DEBT_STACK,
  "Net debt data",
  "Chart data: liquidity",
  "Coverage data",
  "Chart data: interest cover",
] as const;
const NAME_COLS = ["Facility", "Instrument", "Tranche"];
const PERIOD_COLS = ["Period ID", "Period"];
const UNIT_COLS = ["Reporting unit", "Currency"];
const BASIS_COLS = ["EBITDA basis", "Basis and limitation", "Basis"];
const GROUP_REGISTER = "Facility register";
const GROUP_CHART = "Debt stack";
const PAD = Array<string>(HEADERS.length - 2).fill("–");
const col = (t: Table, ns: readonly string[]) =>
  ns.map((n) => columnOf(t, n)).find((i) => i >= 0) ?? -1;
const rawAt = (t: Table, r: Row, ns: readonly string[]) => {
  const i = col(t, ns);
  return i >= 0 ? (r.cells[i] ?? "").trim() : "";
};
const clean = (s: string, pw?: string | null) => safeText(withoutInstrumentCode(s), pw) || "–";

// Mirrors credit_snapshot_formulas.py: `_DEBT_RECONCILIATION_NOTE` and `_DEBT_FIXED_RATE_NOTE`.
const RECONCILIATION_NOTE =
  "Individual term-tranche carrying values are not allocated; their combined carrying value " +
  "is disclosed. The aggregate financing adjustment reconciles principal-equivalent instrument " +
  "balances to total carrying-value debt without treating either net proceeds or commitments " +
  "as debt.";
const FIXED_RATE_NOTE =
  "Fixed-rate notes have no scheduled principal payments before maturity; their annual " +
  "amortisation is therefore zero. The term facility is shown at aggregate carrying value " +
  "because tranche-level carrying values are not stated.";
const MONEY_UNIT =
  /^(?:[A-Z]{3}|US\$|[$€£])\s*(?:millions?|m|mn|mm|billions?|bn|thousands?|k|units?)$|^[A-Z]{3}m$/i;
const STRICT_DECLARATION = /^All money columns below are (.+?)(?: at the annual end)?$/;
const WIDE_DECLARATION = /^All monetary entries in this table are (.+)$/;
const CITATION_BASIS =
  /^Basis:\s*(?:[\w.-]+\.\w+, pages? \d+(?:[–-]\d+)?|calculation C\d+)(?:\s*;\s*(?:[\w.-]+\.\w+, pages? \d+(?:[–-]\d+)?|calculation C\d+))*$/;

/** The unit T4.18's own declaration gives its money columns, read as the Credit Snapshot reads
 * it; empty when the register states none. */
function declaredUnit(entry: OutputEntry, register: Table): string {
  const section = entry.sections.find(({ blocks }) => blocks.includes(register));
  if (!section) return "";
  const notes = section.blocks.flatMap((block) =>
    block.type !== "text"
      ? []
      : block.text
          .split("\n")
          .map((text) => text.trim())
          .filter((text) => text && !text.startsWith("Lead:") && !CITATION_BASIS.test(text))
          .map((text) => ({ line: block.line, text })),
  );
  const [note] = notes;
  if (notes.length !== 1 || !note || note.line >= register.line) return "";
  const dot = note.text.indexOf(".");
  const sentence = dot < 0 ? note.text : note.text.slice(0, dot);
  const rest = dot < 0 ? "" : note.text.slice(dot + 1).trim();
  const strict = STRICT_DECLARATION.exec(sentence)?.[1];
  if (strict && MONEY_UNIT.test(strict) && ["", RECONCILIATION_NOTE].includes(rest)) return strict;
  const wide = WIDE_DECLARATION.exec(sentence)?.[1];
  const kept = ["", RECONCILIATION_NOTE, FIXED_RATE_NOTE].includes(rest);
  return wide && kept && MONEY_UNIT.test(wide) ? wide : "";
}

const CURRENCY_SYMBOLS: Record<string, string> = { US$: "USD", $: "USD", "€": "EUR", "£": "GBP" };

/** ISO code of a declared unit's currency (`GBP` from `GBP thousands`, `USD` from `US$m`). */
function unitCurrency(unit: string): string {
  const lead = /^(US\$|[A-Z]{3}(?=\s|m$)|[$€£])/i.exec(unit.trim())?.[1] ?? "";
  return CURRENCY_SYMBOLS[lead] ?? lead.toUpperCase();
}

/** A declared unit scales a row only when the row's own currency is the declared currency. */
function declaredFor(declared: string, currency: string): string {
  const code = unitCurrency(declared);
  const own = CURRENCY_SYMBOLS[currency.trim()] ?? currency.trim().toUpperCase();
  return code && code === own ? declared : "";
}

/** Principal takes its scale only from a `Reporting unit` cell or T4.18's declaration; with
 * neither it is drawn as written beside its currency code. */
function principalText(
  raw: string | undefined,
  scale: string,
  currency: string,
  pw?: string | null,
) {
  const text = fmt(raw, scale || undefined, pw);
  const parsed = readCell((raw ?? "").trim());
  return !scale && currency && parsed.kind === "number" ? `${text} ${currency}` : text;
}

function fmt(raw: string | undefined, unit?: string, pw?: string | null): string {
  const text = (raw ?? "").trim();
  const parsed = readCell(text);
  if (!text || /^[—–-]$/.test(text) || parsed.kind === "gap") return "–";
  if (unit && parsed.kind === "number") return displayNumber(parsed.text, unit, "table");
  return safeText(financialCell(text), pw) || "–";
}

function rowLev(t: Table, row: Row, pw?: string | null) {
  const headers = t.headers.map((header) => header.trim());
  const namedColumns = LEVERAGE_HEADERS.map((supported) => {
    const matches = headers.filter((header) => supported.includes(header.toLowerCase()));
    const [header] = matches;
    return matches.length === 1 && header ? uniqueColumnOf(t, header) : -1;
  });
  const observations = headers.flatMap((header, column) => {
    if (namedColumns.includes(column)) return [];
    const supported = LEVERAGE_HEADERS.some((names) => names.includes(header.toLowerCase()));
    if (!supported && !CUMULATIVE_LEVERAGE.test(header)) return [];
    const value = fmt(row.cells[column], "x", pw);
    return value === "–" ? [] : [{ column, label: safeText(header, pw), value }];
  });
  return { named: namedColumns.map((i) => fmt(row.cells[i], "x", pw)), observations };
}

function spreadText(t: Table, row: Row, pw?: string | null): string {
  const c = col(t, ["Spread / Margin", "Coupon or Margin", "Margin", "Spread (bps)"]);
  const raw = c >= 0 ? (row.cells[c] ?? "").trim() : "";
  const parsed = readCell(raw);
  if (!raw || parsed.kind === "gap") return "–";
  return t.headers[c] === "Spread (bps)" && parsed.kind === "number"
    ? `${raw} bps`
    : safeText(raw, pw) || "–";
}

function capitalGroups(entry: OutputEntry) {
  const register = registerCandidates(entry, "T4.18", (table) => table.rows.length > 0).tables;
  const firstTopLevel = entry.sections.findIndex(({ level }) => level === 2);
  const chart = classifySections(entry.sections)
    .filter(({ role, section }, index) => {
      // Older handoffs can write standalone chart headings without a Findings parent.
      const standalone = role === "registers" && (firstTopLevel < 0 || index < firstTopLevel);
      return section.heading === DEBT_STACK && (role === "drawing" || standalone);
    })
    .flatMap(({ section }) =>
      section.blocks.filter(
        (block): block is Table => block.type === "table" && block.rows.length > 0,
      ),
    );
  return [
    { label: GROUP_REGISTER, tables: register },
    { label: GROUP_CHART, tables: chart },
  ].filter(({ tables }) => tables.length > 0);
}

type Observation = {
  name: string;
  line: number | undefined;
  cells: string[];
  period?: string;
  amount?: string;
  leverage?: ReturnType<typeof rowLev>["observations"];
  basis?: string | null;
};

function trancheRow(t: Table, row: Row, pw?: string | null, declared = ""): Observation {
  const name = clean(rawAt(t, row, NAME_COLS) || row.cells[0] || "", pw);
  const unit = rawAt(t, row, UNIT_COLS);
  const amountColumn = columnOf(t, "Amount");
  const lev = rowLev(t, row, pw);
  return {
    name,
    line: row.line,
    period: safeText(rawAt(t, row, PERIOD_COLS), pw),
    amount: amountColumn >= 0 ? fmt(row.cells[amountColumn], unit, pw) : undefined,
    leverage: lev.observations,
    basis: basisText(rawAt(t, row, BASIS_COLS)),
    cells: [
      principalText(
        row.cells[uniqueColumnOf(t, "Principal")],
        rawAt(t, row, ["Reporting unit"]) || declaredFor(declared, rawAt(t, row, ["Currency"])),
        rawAt(t, row, ["Currency"]),
        pw,
      ),
      spreadText(t, row, pw),
      fmt(rawAt(t, row, ["Maturity"]), undefined, pw),
      fmt(rawAt(t, row, ["Ranking"]), undefined, pw),
      ...lev.named,
    ],
  };
}

type Val = { text: string; period: string; line: number };
function summaryData(entry: OutputEntry, entries: readonly OutputEntry[], pw?: string | null) {
  const pick = (h: string, cols: readonly string[], field?: string, u?: string, e = entry) => {
    const t = tableUnder(e, h);
    if (!t) return null;
    const f = columnOf(t, "Field");
    const v = col(t, cols);
    const dateCols = ["Observation date", "As-of date", "As of date", "Date", ...PERIOD_COLS];
    const period = (row: Row) => dateCols.map((key) => rawAt(t, row, [key])).find(Boolean) ?? "";
    if (v < 0 || (field && f < 0)) return null;
    const rows = field
      ? t.rows.filter((r) => (r.cells[f] ?? "").trim().toLowerCase() === field)
      : t.rows;
    const picked = col(t, dateCols) >= 0 ? latestReportedItem(rows, period) : rows.at(-1);
    if (!picked) return null;
    const text = fmt(picked.cells[v], rawAt(t, picked, ["Unit", "Reporting unit"]) || u, pw);
    if (text === "–") return null;
    return { text, period: period(picked), line: picked.line };
  };
  const cash =
    pick(TBLS[1], ["Cash"]) ?? pick(TBLS[2], ["Cash"]) ?? pick(TBLS[3], ["Value"], "cash");
  const undrawn =
    pick(TBLS[3], ["Value"], "undrawn committed facilities") ??
    pick(TBLS[2], ["Undrawn committed facilities"]);
  const icCols = ["EBITDA / cash interest", "Adjusted EBITDA / cash interest"];
  const ic = pick(TBLS[4], icCols, undefined, "x") ?? pick(TBLS[3], ["Value"], "interest cover");
  const datesDiffer = cash && undrawn && cash.period !== undrawn.period;
  const tag = (v: Val) => {
    if (!datesDiffer || !v.period) return "";
    return ` (${/^FY\d{4}$/i.test(v.period) ? periodLabel(v.period) : v.period})`;
  };
  const liq =
    [cash && `Cash ${cash.text}${tag(cash)}`, undrawn && `Undrawn ${undrawn.text}${tag(undrawn)}`]
      .filter(Boolean)
      .join(" · ") || "–";
  const cp1dRaw =
    entries.find((e) => e.output.module === "CP-1D" && e.selected) ??
    entries.find((e) => e.output.module === "CP-1D");
  const cp1d = cp1dRaw && !blocked(cp1dRaw) && !cp1dRaw.output.parseError ? cp1dRaw : undefined;
  const qa = cp1d ? pick(TBLS[3], ["Value"], "quality-adjusted leverage", undefined, cp1d) : null;
  return {
    cash: cash?.text ?? "–",
    cashLine: cash?.line,
    metrics: [
      { label: "Interest Coverage", value: ic?.text ?? "–", entry, line: ic?.line },
      {
        label: "Liquidity",
        value: liq,
        entry,
        line: cash?.line ?? undrawn?.line,
        extraLine: cash && undrawn?.line !== cash.line ? undrawn?.line : undefined,
      },
      ...(qa && cp1d
        ? [{ label: "Quality-adjusted leverage", value: qa.text, entry: cp1d, line: qa.line }]
        : []),
    ],
  };
}

const thC = (i: number) =>
  `py-1.5 font-medium ${i ? "px-2" : "pr-3"} ${[1, 5, 6, 7].includes(i) ? "text-right" : ""}`;
const tdC = (c: boolean, i: number) => {
  if (c && i) return "px-2 py-1.5 text-text-small-strong";
  if ([0, 4, 5, 6].includes(i))
    return "px-2 py-1.5 text-right font-mono whitespace-nowrap tabular-nums";
  return `px-2 py-1.5 text-text-small-strong ${i === 2 ? "font-mono tabular-nums" : ""}`;
};

export const hasCapitalStructureView = (entry: OutputEntry) => capitalGroups(entry).length > 0;
export const capitalStructureLines = (entry: OutputEntry): number[] =>
  [
    ...capitalGroups(entry).flatMap(({ tables }) => tables.map(({ line }) => line)),
    ...TBLS.slice(1).map((heading) => tableUnder(entry, heading)?.line),
  ].filter((n): n is number => n !== undefined);

const ROW_HEADING = "py-1.5 pr-3 text-left font-medium text-text-primary";
const PINNED_TRANCHE = "sticky left-0 z-10 w-44 max-w-44 min-w-36 wrap-anywhere";

function CapitalRows({
  row,
  showAmount,
  source,
  prefix = "",
  cash = false,
}: {
  row: Observation;
  showAmount: boolean;
  source: (line: number | undefined, name: string) => ReactNode;
  prefix?: string;
  cash?: boolean;
}) {
  const { name, period, cells, amount, leverage, basis, line } = row;
  const heading = period ? `${name} ${period}` : name;
  const sourceHeading = prefix + heading;
  const groupContext = prefix && (
    <>
      <span className="sr-only">{prefix.trimEnd()}</span>{" "}
    </>
  );
  // Keep the basis with each observation when the table is read by row. Show it once per tranche.
  return (
    <>
      <tr className={cash ? "bg-surface-subtle" : undefined}>
        <th
          scope="row"
          className={`${ROW_HEADING} ${PINNED_TRANCHE} ${cash ? "bg-surface-subtle" : "bg-surface-card"}`}
        >
          {groupContext}
          {heading}
        </th>
        {cells.map((value, i) => (
          <td key={HEADERS[i + 1]} className={tdC(cash, i)}>
            {value}
          </td>
        ))}
        {showAmount && (
          <td className="px-2 py-1.5 text-text-small-strong">
            {amount !== undefined && (
              <div className="max-w-52 wrap-anywhere">
                <span className="font-mono whitespace-nowrap tabular-nums">Amount {amount}</span>
                {basis && (
                  <>
                    {" "}
                    <span className={leverage?.length ? "sr-only" : undefined}>· {basis}</span>
                  </>
                )}
              </div>
            )}
          </td>
        )}
        <td className="py-1.5 pl-2 text-right">{source(line, sourceHeading)}</td>
      </tr>
      {leverage?.map(({ column, label, value }, index) => (
        <tr key={column}>
          <th scope="row" className={`${ROW_HEADING} ${PINNED_TRANCHE} bg-surface-card`}>
            {label} · {groupContext}
            {heading}
          </th>
          <td
            colSpan={cells.length + Number(showAmount)}
            className="px-2 py-1.5 text-text-small-strong"
          >
            <div className="max-w-52 wrap-anywhere">
              {value}{" "}
              <span className={index === 0 ? undefined : "sr-only"}>
                · {basis ?? "EBITDA basis not stated"}
              </span>
            </div>
          </td>
          <td className="py-1.5 pl-2 text-right">{source(line, `${sourceHeading} · ${label}`)}</td>
        </tr>
      ))}
    </>
  );
}

export function CapitalStructureView({ lead }: { lead: LeadProps }) {
  const groups = capitalGroups(lead.entry);
  if (!groups.length) return null;
  const { cash, cashLine, metrics } = summaryData(lead.entry, lead.view.entries, lead.run.pathway);
  const showAmount = groups.some(({ tables }) => tables.some((t) => columnOf(t, "Amount") >= 0));
  const headers = [...HEADERS, ...(showAmount ? ["Amount and basis"] : []), "Source"];
  const src = (e: OutputEntry, line: number | undefined, name: string) =>
    line !== undefined && (
      <PublishedSource href={evidencePath(lead.run.folder, e, line)} name={name}>
        Source
      </PublishedSource>
    );
  const rowSource = (line: number | undefined, name: string) => src(lead.entry, line, name);
  return (
    <div className="grid min-w-0 gap-3 border-t border-border-hairline pt-4">
      <div
        className="cs-cov-table-wrap overflow-x-auto"
        {...scrollRegion(true, "Multi-basis capital structure table")}
      >
        <table className="w-full border-collapse text-small">
          <thead>
            <tr className="border-b border-border-hairline text-left text-caption text-text-small-strong">
              {headers.map((h, i) => (
                <th
                  key={h}
                  scope="col"
                  className={i === 0 ? `${thC(i)} ${PINNED_TRANCHE} bg-surface-card` : thC(i)}
                >
                  {h === "Source" ? <span className="sr-only">Source</span> : h}
                </th>
              ))}
            </tr>
          </thead>
          {groups.map(({ label, tables }) => {
            const prefix = groups.length > 1 && label === GROUP_CHART ? `${label} · ` : "";
            return (
              <tbody key={label} aria-label={label} className="divide-y divide-border-hairline">
                <tr>
                  <th scope="rowgroup" colSpan={headers.length} className={ROW_HEADING}>
                    <span className="sticky left-0 block w-fit bg-surface-card">{label}</span>
                  </th>
                </tr>
                {tables.flatMap((t) =>
                  t.rows.map((row) => (
                    <CapitalRows
                      key={row.line}
                      row={trancheRow(t, row, lead.run.pathway, declaredUnit(lead.entry, t))}
                      prefix={prefix}
                      showAmount={showAmount}
                      source={rowSource}
                    />
                  )),
                )}
              </tbody>
            );
          })}
          <tbody>
            <CapitalRows
              row={{ name: "Cash", line: cashLine, cells: [cash, ...PAD] }}
              showAmount={showAmount}
              source={rowSource}
              cash
            />
          </tbody>
        </table>
      </div>
      <dl className="flex flex-wrap gap-x-6 gap-y-2 text-small">
        {metrics.map((m) => (
          <div key={m.label} className="flex items-center gap-2">
            <dt className="text-text-small-strong">{m.label}</dt>
            <dd className="font-mono font-medium text-text-primary tabular-nums">{m.value}</dd>
            {src(m.entry, m.line, m.label)}
            {"extraLine" in m && src(m.entry, m.extraLine, "Undrawn committed facilities")}
          </div>
        ))}
      </dl>
    </div>
  );
}
