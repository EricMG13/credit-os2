import type { ReactNode } from "react";
import { isSourceReference } from "@/pages/library/parts/TraceParts";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { withoutInstrumentCode } from "../drawnNames";
import {
  blocked,
  classifySections,
  displayColumns,
  evidencePath,
  type OutputEntry,
  type Row,
  type Table,
} from "../publishedReport";
import { PublishedSource, type PublishedTraceContext } from "./PublishedTrace";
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
const NET_DEBT = "Net debt data";
const LIQUIDITY = "Chart data: liquidity";
const COVERAGE = "Coverage data";
const INTEREST_COVER = "Chart data: interest cover";
const DEBT_RECONCILIATION = "Debt principal to carrying value";
const TBLS = [
  DEBT_STACK,
  NET_DEBT,
  LIQUIDITY,
  COVERAGE,
  INTEREST_COVER,
  DEBT_RECONCILIATION,
] as const;
const CARRYING_COLS = ["Carrying Value", "Carrying value"];
const NAME_COLS = ["Facility", "Instrument", "Tranche"];
const PERIOD_COLS = ["Period ID", "Period"];
const UNIT_COLS = ["Reporting unit", "Currency"];
const BASIS_COLS = ["EBITDA basis", "Basis and limitation", "Basis"];
const TABLE_LOCATOR =
  /^(?:sources?|source\(s\)|evidence|references?|citations?|locators?|sha256)$/i;
const MIXED_LIMITATION = /^sources?\s*\/\s*limitation$/i;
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
  const unitScale =
    rawAt(t, row, ["Reporting unit"]) || declaredFor(declared, rawAt(t, row, ["Currency"]));
  const currency = rawAt(t, row, ["Currency"]);
  const principalRaw = row.cells[uniqueColumnOf(t, "Principal")];
  const carryingRaw = rawAt(t, row, CARRYING_COLS);
  const principalKind = readCell((principalRaw ?? "").trim()).kind;
  const carryingKind = readCell(carryingRaw).kind;
  const principalCell =
    principalKind !== "number" && carryingKind === "number"
      ? `${principalText(carryingRaw, unitScale, currency, pw)} (carrying)`
      : principalText(principalRaw, unitScale, currency, pw);
  return {
    name,
    line: row.line,
    period: safeText(rawAt(t, row, PERIOD_COLS), pw),
    amount: amountColumn >= 0 ? fmt(row.cells[amountColumn], unit, pw) : undefined,
    leverage: lev.observations,
    basis: basisText(rawAt(t, row, BASIS_COLS)),
    cells: [
      principalCell,
      spreadText(t, row, pw),
      fmt(rawAt(t, row, ["Maturity"]), undefined, pw),
      fmt(rawAt(t, row, ["Ranking"]), undefined, pw),
      ...lev.named,
    ],
  };
}

function rowNotes(t: Table, row: Row) {
  const rawBasis = rawAt(t, row, BASIS_COLS);
  const basis = rawBasis && !/^[—–-]$/.test(rawBasis) ? rawBasis : undefined;
  const retained = displayColumns(t.headers, true, t.rows);
  const visible = new Set(displayColumns(t.headers, false, t.rows));
  const references = [
    ...new Set(
      retained.flatMap((index) => {
        const header = t.headers[index]?.trim() ?? "";
        const cell = (row.cells[index] ?? "").trim();
        if (!cell || /^[—–-]$/.test(cell)) return [];
        if (!visible.has(index) || TABLE_LOCATOR.test(header)) return [cell];
        if (MIXED_LIMITATION.test(header) && isSourceReference(cell)) return [cell];
        return [];
      }),
    ),
  ];
  return { basis, references };
}

type Val = { text: string; period: string; line: number; basis?: string; references: string[] };

function liquidityNotes(cash: Val, undrawn: Val): PublishedTraceContext["notes"] | undefined {
  const seen = new Set([...(undrawn.basis ? [undrawn.basis] : []), ...undrawn.references]);
  const basis = cash.basis && !seen.has(cash.basis) ? [cash.basis] : [];
  const references = cash.references.filter((ref) => !seen.has(ref));
  if (!basis.length && !references.length) return undefined;
  return {
    ...(basis.length ? { basis } : {}),
    ...(references.length ? { references } : {}),
  };
}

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
    return { text, period: period(picked), line: picked.line, ...rowNotes(t, picked) };
  };
  const cash =
    pick(NET_DEBT, ["Cash"]) ?? pick(LIQUIDITY, ["Cash"]) ?? pick(COVERAGE, ["Value"], "cash");
  const undrawn =
    pick(COVERAGE, ["Value"], "undrawn committed facilities") ??
    pick(LIQUIDITY, ["Undrawn committed facilities"]);
  const icCols = ["EBITDA / cash interest", "Adjusted EBITDA / cash interest"];
  const ic =
    pick(INTEREST_COVER, icCols, undefined, "x") ?? pick(COVERAGE, ["Value"], "interest cover");
  const datesDiffer = cash && undrawn && cash.period !== undrawn.period;
  const tag = (v: Val) => {
    if (!datesDiffer || !v.period) return "";
    return ` (${/^FY\d{4}$/i.test(v.period) ? periodLabel(v.period) : v.period})`;
  };
  const liq =
    [cash && `Cash ${cash.text}${tag(cash)}`, undrawn && `Undrawn ${undrawn.text}${tag(undrawn)}`]
      .filter(Boolean)
      .join(" · ") || "–";
  const liqContext: PublishedTraceContext | undefined =
    cash && undrawn && cash.line !== undrawn.line
      ? {
          heading: "Liquidity",
          statement: liq,
          details: [
            { label: "Cash", value: `${cash.text}${tag(cash)}` },
            { label: "Undrawn committed facilities", value: `${undrawn.text}${tag(undrawn)}` },
          ],
          notes: liquidityNotes(cash, undrawn),
        }
      : undefined;
  const cp1dRaw =
    entries.find((e) => e.output.module === "CP-1D" && e.selected) ??
    entries.find((e) => e.output.module === "CP-1D");
  const cp1d = cp1dRaw && !blocked(cp1dRaw) && !cp1dRaw.output.parseError ? cp1dRaw : undefined;
  const qa = cp1d ? pick(COVERAGE, ["Value"], "quality-adjusted leverage", undefined, cp1d) : null;
  const metrics: {
    label: string;
    value: string;
    entry: OutputEntry;
    line?: number;
    context?: PublishedTraceContext;
  }[] = [
    { label: "Interest Coverage", value: ic?.text ?? "–", entry, line: ic?.line },
    {
      label: "Liquidity",
      value: liq,
      entry,
      line: undrawn?.line ?? cash?.line,
      context: liqContext,
    },
    ...(qa && cp1d
      ? [{ label: "Quality-adjusted leverage", value: qa.text, entry: cp1d, line: qa.line }]
      : []),
  ];
  return {
    cash: cash?.text ?? "–",
    cashLine: cash?.line,
    metrics,
  };
}

type ReconciliationRow = { name: string; value: string; note?: string | null; line?: number };

const compactPeriodTag = (raw: string, pw?: string | null) => {
  const cleanPeriod = /^FY\d{4}$/i.test(raw) ? periodLabel(raw) : safeText(raw, pw);
  return cleanPeriod ? ` (${cleanPeriod})` : "";
};

function latestRow(t: Table) {
  const dateCols = ["Observation date", "As-of date", "As of date", "Date", ...PERIOD_COLS];
  const period = (row: Row) => dateCols.map((key) => rawAt(t, row, [key])).find(Boolean) ?? "";
  const row = col(t, dateCols) >= 0 ? latestReportedItem(t.rows, period) : t.rows.at(-1);
  return row ? { row, period: period(row) } : null;
}

const unitFor = (t: Table, row: Row) =>
  rawAt(t, row, ["Reporting unit", "Unit"]) || rawAt(t, row, ["Currency"]) || undefined;

function reconciliationData(entry: OutputEntry, pw?: string | null): ReconciliationRow[] {
  let grossPeriod = "";
  let grossValue = "–";
  let grossLine: number | undefined;
  const netDebtTable = tableUnder(entry, NET_DEBT);
  if (netDebtTable) {
    const grossPicked = latestRow(netDebtTable);
    if (grossPicked) {
      grossPeriod = grossPicked.period;
      grossLine = grossPicked.row.line;
      grossValue = fmt(
        rawAt(netDebtTable, grossPicked.row, ["Gross debt"]),
        unitFor(netDebtTable, grossPicked.row),
        pw,
      );
    }
  }

  const table = tableUnder(entry, DEBT_RECONCILIATION);
  const picked = table ? latestRow(table) : null;
  if (table && picked) {
    const unit = unitFor(table, picked.row);
    const tag = compactPeriodTag(picked.period, pw);
    const contractual = fmt(rawAt(table, picked.row, ["Contractual principal"]), unit, pw);
    const items = fmt(rawAt(table, picked.row, ["Reconciling items"]), unit, pw);
    const carrying = fmt(rawAt(table, picked.row, ["Carrying value"]), unit, pw);
    const note = basisText(rawAt(table, picked.row, BASIS_COLS));
    const total = carrying !== "–" ? carrying : grossValue;
    const rows: ReconciliationRow[] = [];
    if (contractual !== "–")
      rows.push({ name: `Contractual principal${tag}`, value: contractual, line: picked.row.line });
    if (items !== "–" || note)
      rows.push({ name: `Reconciling items${tag}`, value: items, note, line: picked.row.line });
    if (total !== "–") {
      rows.push({
        name: `Carrying total debt${carrying !== "–" ? tag : compactPeriodTag(grossPeriod, pw)}`,
        value: total,
        line: carrying !== "–" ? picked.row.line : grossLine,
      });
    }
    if (rows.length > 0) return rows;
  }

  if (grossValue !== "–") {
    return [
      {
        name: `Carrying total debt${compactPeriodTag(grossPeriod, pw)}`,
        value: grossValue,
        line: grossLine,
      },
    ];
  }
  return [];
}

const thC = (i: number) =>
  `py-1.5 font-medium whitespace-nowrap ${i ? "px-2" : "pr-3"} ${[1, 5, 6, 7].includes(i) ? "text-right" : ""}`;
const tdC = (c: boolean, i: number, value = "") => {
  const wrap =
    value.length > 40
      ? "min-w-40 max-w-64 wrap-anywhere"
      : i === 1
        ? "max-w-64 wrap-anywhere"
        : "whitespace-nowrap";
  if (c && i) return `px-2 py-1.5 text-text-small-strong ${wrap}`;
  if ([0, 4, 5, 6].includes(i)) return `px-2 py-1.5 text-right font-mono tabular-nums ${wrap}`;
  return `px-2 py-1.5 text-text-small-strong ${i === 2 ? "font-mono tabular-nums" : ""} ${wrap}`;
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
      <tr data-trace-item className={cash ? "bg-surface-subtle" : undefined}>
        <th
          scope="row"
          className={`${ROW_HEADING} ${PINNED_TRANCHE} ${cash ? "bg-surface-subtle" : "bg-surface-card"}`}
        >
          {groupContext}
          {heading}
        </th>
        {cells.map((value, i) => (
          <td key={HEADERS[i + 1]} className={tdC(cash, i, value)}>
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
        <tr key={column} data-trace-item>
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
  const reconciliation = reconciliationData(lead.entry, lead.run.pathway);
  const showAmount = groups.some(({ tables }) => tables.some((t) => columnOf(t, "Amount") >= 0));
  const headers = [...HEADERS, ...(showAmount ? ["Amount and basis"] : []), "Source"];
  const src = (
    e: OutputEntry,
    line: number | undefined,
    name: string,
    context?: PublishedTraceContext,
  ) =>
    line !== undefined && (
      <PublishedSource
        href={evidencePath(lead.run.folder, e, line)}
        name={name}
        context={context}
        labelWithState={false}
      >
        Source
      </PublishedSource>
    );
  const rowSource = (line: number | undefined, name: string) => src(lead.entry, line, name);
  return (
    <div className="grid grid-cols-1 min-w-0 gap-3 border-t border-border-hairline pt-4">
      <div
        className="cs-cov-table-wrap w-full max-w-full min-w-0 overflow-x-auto"
        {...scrollRegion(true, "Multi-basis capital structure table")}
      >
        <table className="w-full min-w-max border-collapse text-small text-text-primary">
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
          {reconciliation.length > 0 && (
            <tbody
              aria-label="Principal-to-carrying reconciliation"
              className="divide-y divide-border-hairline"
            >
              <tr>
                <th scope="rowgroup" colSpan={headers.length} className={ROW_HEADING}>
                  <span className="sticky left-0 block w-fit bg-surface-card">
                    Principal-to-carrying reconciliation
                  </span>
                </th>
              </tr>
              {reconciliation.map((item) => (
                <tr key={item.name} data-trace-item>
                  <th scope="row" className={`${ROW_HEADING} ${PINNED_TRANCHE} bg-surface-card`}>
                    {item.name}
                  </th>
                  <td className={tdC(false, 0, item.value)}>{item.value}</td>
                  {item.note ? (
                    <td
                      colSpan={PAD.length + Number(showAmount)}
                      className="px-2 py-1.5 text-text-small-strong"
                    >
                      <div className="max-w-md wrap-anywhere">{item.note}</div>
                    </td>
                  ) : (
                    <>
                      {PAD.map((dash, idx) => (
                        <td key={HEADERS[idx + 2]} className={tdC(false, idx + 1, dash)}>
                          {dash}
                        </td>
                      ))}
                      {showAmount && <td className="px-2 py-1.5 text-text-small-strong" />}
                    </>
                  )}
                  <td className="py-1.5 pl-2 text-right">{rowSource(item.line, item.name)}</td>
                </tr>
              ))}
            </tbody>
          )}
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
          <div key={m.label} className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <dt className="text-text-small-strong">{m.label}</dt>
            <dd className="flex flex-wrap items-center gap-x-2 gap-y-1 font-mono font-medium text-text-primary tabular-nums">
              {m.value}
              {src(m.entry, m.line, m.label, m.context)}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
