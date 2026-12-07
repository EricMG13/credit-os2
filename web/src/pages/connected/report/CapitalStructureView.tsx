import { Fragment } from "react";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { withoutInstrumentCode } from "../drawnNames";
import { blocked, evidencePath, type OutputEntry, type Row, type Table } from "../publishedReport";
import { namedRow } from "../reportView";
import { PublishedSource } from "./PublishedTrace";
import { basisText } from "./leads/foundation/foundationData";
import { financialCell } from "./leads/foundation/financialSlots";
import { readCell } from "./leads/kit/numbers";
import { safeText } from "./leads/kit/reader";
import { columnOf, latestReportedItem, tableUnder } from "./leads/kit/tables";
import { registerTable } from "./leads/read";
import type { LeadProps } from "./leads/types";
import { scrollRegion } from "./overview/useFrameWidth";

const bRe = (p: string) => new RegExp(`^${p}\\s+ebitda\\b|^cumulative\\s+leverage\\s*\\(${p}`, "i");
const BASES = [
  ["reported", bRe("reported"), "Reported EBITDA"],
  ["adjusted", bRe("(?:issuer[- ]adjusted|adjusted)"), "Issuer-Adjusted EBITDA"],
  ["covenant", bRe("covenant"), "Covenant EBITDA"],
] as const;
type BasisKey = (typeof BASES)[number][0];
const COLS_L = "Tranche|Principal|Spread / Margin|Maturity|Ranking".split("|");
const HEADERS = [...COLS_L, ...BASES.map((b) => b[2]), "Source"];
const TBLS = [
  "Chart data: debt stack",
  "Net debt data",
  "Chart data: liquidity",
  "Coverage data",
  "Chart data: interest cover",
] as const;
const NAME_COLS = ["Facility", "Instrument", "Tranche"];
const PERIOD_COLS = ["Period ID", "Period"];
const UNIT_COLS = ["Reporting unit", "Currency"];
const BASIS_COLS = ["EBITDA basis", "Basis and limitation", "Basis"];
const EBITDA_BASIS = "(?:reported|issuer[- ]adjusted|adjusted|covenant)\\s+EBITDA";
const NAMED_BASIS = new RegExp(`\\b${EBITDA_BASIS}\\b`, "gi");
const BASIS_CELL = new RegExp(
  `^${EBITDA_BASIS}(?:\\s+[\\d,.]+(?:\\s+\\S+(?:\\s+millions?)?)?)?[.!]?$`,
  "i",
);
const DIVISOR = new RegExp(
  `(?:/|\\b(?:divided by|over|denominator(?:\\s+is|\\s+of|:)?))\\s*(?:the\\s+)?(?=${EBITDA_BASIS}\\b)`,
  "i",
);
const EXCLUDED_BASIS = /\b(?:not|never|exclud\w*|instead of|rather than)\b/i;
const PAD = Array<string>(6).fill("–");
const col = (t: Table, ns: readonly string[]) =>
  ns.map((n) => columnOf(t, n)).find((i) => i >= 0) ?? -1;
const rawAt = (t: Table, r: Row, ns: readonly string[]) => {
  const i = col(t, ns);
  return i >= 0 ? (r.cells[i] ?? "").trim() : "";
};
const clean = (s: string, pw?: string | null) => safeText(withoutInstrumentCode(s), pw) || "–";

function latestRows(t: Table): Row[] {
  const p = col(t, PERIOD_COLS);
  if (p < 0) return t.rows;
  const ps = [...new Set(t.rows.map((r) => (r.cells[p] ?? "").trim()).filter(Boolean))];
  const latest = ps.length > 1 ? latestReportedItem(ps, (s) => s) : undefined;
  return latest ? t.rows.filter((r) => (r.cells[p] ?? "").trim() === latest) : t.rows;
}

const principalUnit = (unit: string) => (/^[A-Z]{3}$/.test(unit) ? `${unit} millions` : unit);

function fmt(raw: string | undefined, unit?: string, pw?: string | null): string {
  const text = (raw ?? "").trim();
  const parsed = readCell(text);
  if (!text || /^[—–-]$/.test(text) || parsed.kind === "gap") return "–";
  if (unit && parsed.kind === "number") return displayNumber(parsed.text, unit, "table");
  return safeText(financialCell(text), pw) || "–";
}

function denominator(basis: string): BasisKey | undefined {
  const keys = new Set<BasisKey>();
  for (const part of basis.split(/;|\.\s+/)) {
    const clause = part.trim();
    const divisor = DIVISOR.exec(clause);
    if (divisor && EXCLUDED_BASIS.test(clause.slice(0, divisor.index))) continue;
    const after = divisor ? clause.slice(divisor.index + divisor[0].length) : clause;
    const [text = ""] = after.split(EXCLUDED_BASIS, 1);
    if (!divisor && !BASIS_CELL.test(text.trim())) continue;
    for (const [name] of text.matchAll(NAMED_BASIS)) {
      const key = BASES.find(([, re]) => re.test(name))?.[0];
      if (key) keys.add(key);
    }
  }
  return keys.size === 1 ? [...keys][0] : undefined;
}

function rowLev(t: Table, row: Row, pw?: string | null) {
  const columns: Partial<Record<BasisKey, string>> = {};
  for (const [k, re] of BASES) {
    const i = t.headers.findIndex((h) => re.test(h.trim()));
    const written = fmt(row.cells[i], "x", pw);
    if (written !== "–") columns[k] = written;
  }
  const value = fmt(rawAt(t, row, ["Cumulative leverage"]), "x", pw);
  if (value === "–") return { columns };
  const basis = rawAt(t, row, BASIS_COLS);
  const key = denominator(basis);
  if (!key || (columns[key] !== undefined && columns[key] !== value))
    return { columns, detail: { value, basis: basisText(basis), line: row.line } };
  columns[key] = value;
  return { columns };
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

function trancheRows(entry: OutputEntry, pw?: string | null) {
  const st = tableUnder(entry, TBLS[0]);
  const t418 = registerTable(entry, "T4.18", []);
  const src = t418 ?? st;
  if (!src) return [];
  const rows = latestRows(src);
  const chart = t418 && st ? { ...st, rows: latestRows(st) } : undefined;
  const writtenName = (t: Table, row: Row) => rawAt(t, row, NAME_COLS).toLowerCase();
  const selected = { ...src, rows };
  return rows.map((row) => {
    const name = clean(rawAt(src, row, NAME_COLS) || row.cells[0] || "", pw);
    const principal = rawAt(src, row, ["Principal"]);
    const basis = rawAt(src, row, BASIS_COLS);
    const chartPrincipal =
      !t418 &&
      /^principal(?: amount)?(?:, not carrying value)?[.;]?$/i.test(
        basis.split(";")[0]?.trim() ?? "",
      )
        ? rawAt(src, row, ["Amount"])
        : "";
    const prin = fmt(principal || chartPrincipal, principalUnit(rawAt(src, row, UNIT_COLS)), pw);
    const lev = rowLev(src, row, pw);
    const key = writtenName(src, row);
    const period = rawAt(src, row, PERIOD_COLS);
    const match =
      chart && key && namedRow(selected, (r) => writtenName(src, r) === key)
        ? namedRow(chart, (r) => {
            const chartPeriod = rawAt(chart, r, PERIOD_COLS);
            return (
              writtenName(chart, r) === key && (!period || !chartPeriod || chartPeriod === period)
            );
          })
        : undefined;
    const chartLev = chart && match ? rowLev(chart, match, pw) : undefined;
    const rank = fmt(rawAt(src, row, ["Ranking"]), undefined, pw);
    const chartRank =
      rank === "–" && chart && match ? fmt(rawAt(chart, match, ["Ranking"]), undefined, pw) : "–";
    const usedChart =
      chartRank !== "–" || BASES.some(([k]) => !lev.columns[k] && chartLev?.columns[k]);
    return {
      id: String(row.line),
      name,
      cash: false,
      line: row.line,
      chartLine: usedChart ? match?.line : undefined,
      cells: [
        prin,
        spreadText(src, row, pw),
        fmt(rawAt(src, row, ["Maturity"]), undefined, pw),
        rank === "–" ? chartRank : rank,
        ...BASES.map(([k]) => lev.columns[k] ?? chartLev?.columns[k] ?? "–"),
      ],
      details: [lev.detail, chartLev?.detail],
    };
  });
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
  if ([0, 4, 5, 6].includes(i)) return "px-2 py-1.5 text-right font-mono tabular-nums";
  return `px-2 py-1.5 text-text-small-strong ${i === 2 ? "font-mono tabular-nums" : ""}`;
};

export const hasCapitalStructureView = (entry: OutputEntry) => trancheRows(entry).length > 0;
export const capitalStructureLines = (entry: OutputEntry): number[] =>
  TBLS.map((h) => tableUnder(entry, h)?.line)
    .concat(registerTable(entry, "T4.18", [])?.line)
    .filter((n): n is number => n !== undefined);

export function CapitalStructureView({ lead }: { lead: LeadProps }) {
  const rows = trancheRows(lead.entry, lead.run.pathway);
  if (!rows.length) return null;
  const { cash, cashLine, metrics } = summaryData(lead.entry, lead.view.entries, lead.run.pathway);
  const body = [
    ...rows,
    {
      id: "cash",
      name: "Cash",
      cells: [cash, ...PAD],
      cash: true,
      line: cashLine,
      chartLine: undefined,
      details: [],
    },
  ];
  const src = (e: OutputEntry, line: number | undefined, name: string) =>
    line !== undefined && (
      <PublishedSource href={evidencePath(lead.run.folder, e, line)} name={name}>
        Source
      </PublishedSource>
    );
  return (
    <div className="grid min-w-0 gap-3 border-t border-border-hairline pt-4">
      <div
        className="cs-cov-table-wrap overflow-x-auto"
        {...scrollRegion(true, "Multi-basis capital structure table")}
      >
        <table className="w-full min-w-max border-collapse text-small">
          <thead>
            <tr className="border-b border-border-hairline text-left text-caption text-text-small-strong">
              {HEADERS.map((h, i) => (
                <th key={h} scope="col" className={thC(i)}>
                  {h === "Source" ? <span className="sr-only">Source</span> : h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border-hairline">
            {body.map((r) => (
              <Fragment key={r.id}>
                <tr className={r.cash ? "bg-surface-subtle" : undefined}>
                  <th scope="row" className="py-1.5 pr-3 text-left font-medium text-text-primary">
                    {r.name}
                  </th>
                  {r.cells.map((v, i) => (
                    <td key={HEADERS[i + 1]} className={tdC(r.cash, i)}>
                      {v}
                    </td>
                  ))}
                  <td className="py-1.5 pl-2 text-right">
                    {src(lead.entry, r.line, r.name)}
                    {src(lead.entry, r.chartLine, `${r.name} debt stack`)}
                  </td>
                </tr>
                {r.details.map(
                  (detail) =>
                    detail && (
                      <tr key={detail.line}>
                        <th
                          scope="row"
                          className="py-1.5 pr-3 text-left font-medium text-text-primary"
                        >
                          Cumulative leverage · {r.name}
                        </th>
                        <td colSpan={7} className="px-2 py-1.5 text-text-small-strong">
                          {detail.value} · {detail.basis ?? "EBITDA basis not stated"}
                        </td>
                        <td className="py-1.5 pl-2 text-right">
                          {src(lead.entry, detail.line, `${r.name} cumulative leverage`)}
                        </td>
                      </tr>
                    ),
                )}
              </Fragment>
            ))}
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
