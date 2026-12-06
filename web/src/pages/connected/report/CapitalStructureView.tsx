import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { withoutInstrumentCode } from "../drawnNames";
import { blocked, evidencePath, type OutputEntry, type Row, type Table } from "../publishedReport";
import { PublishedSource } from "./PublishedTrace";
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
const AMT_COLS = ["Principal", "Drawn", "Carrying Value", "Amount"];
const UNIT_COLS = ["Reporting unit", "Currency"];
const PAD = Array<string>(6).fill("–");
const col = (t: Table, ns: readonly string[]) =>
  ns.map((n) => columnOf(t, n)).find((i) => i >= 0) ?? -1;
const rawAt = (t: Table, r: Row, ns: readonly string[]) => {
  const i = col(t, ns);
  return i >= 0 ? (r.cells[i] ?? "").trim() : "";
};
const clean = (s: string, pw?: string | null) => safeText(withoutInstrumentCode(s), pw) || "–";

function latestRows(t: Table): Row[] {
  const p = col(t, ["Period ID", "Period"]);
  if (p < 0) return t.rows;
  const ps = [...new Set(t.rows.map((r) => (r.cells[p] ?? "").trim()).filter(Boolean))];
  const latest = ps.length > 1 ? latestReportedItem(ps, (s) => s) : undefined;
  return latest ? t.rows.filter((r) => (r.cells[p] ?? "").trim() === latest) : t.rows;
}

function normUnit(rawU: string, t: Table, fb: string): string {
  if (!rawU || !/^[A-Z]{3}$/.test(rawU)) return rawU || fb;
  const hdr = AMT_COLS.map((n) => t.headers[columnOf(t, n)] ?? "").join(" ");
  return /\b(?:bn|billions?|k|thousands?|000s?)\b/i.test(hdr) ? rawU : `${rawU} millions`;
}

function fmt(raw: string | undefined, unit?: string, pw?: string | null): string {
  const text = (raw ?? "").trim();
  const parsed = readCell(text);
  if (!text || parsed.kind === "gap") return "–";
  if (unit && parsed.kind === "number") return displayNumber(parsed.text, unit, "table");
  return safeText(financialCell(text), pw) || "–";
}

function rowLev(t: Table, row: Row, pw?: string | null): Record<BasisKey, string> {
  const out: Record<BasisKey, string> = { reported: "–", adjusted: "–", covenant: "–" };
  for (const [k, re] of BASES) {
    const i = t.headers.findIndex((h) => re.test(h.trim()));
    if (i >= 0) out[k] = fmt(row.cells[i], "x", pw);
  }
  const g = columnOf(t, "Cumulative leverage");
  const pos = rawAt(t, row, ["EBITDA basis", "Basis and limitation", "Basis"])
    .split(/;|\.\s+/)
    .map((c) => c.replace(/\b(?:not|exclud\w*|vs\.?|versus|rather than)\b.*/i, ""))
    .join(" ");
  const tok = /\b(reported|issuer[- ]adjusted|adjusted|covenant)\b/i.exec(pos)?.[1];
  const inf = tok ? BASES.find(([, re]) => re.test(`${tok} EBITDA`))?.[0] : undefined;
  if (g >= 0 && inf && out[inf] === "–") out[inf] = fmt(row.cells[g], "x", pw);
  return out;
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
  const tRows = t418 ? latestRows(t418) : [];
  const src = st?.rows.length ? st : t418;
  const rows = src === st ? st.rows : tRows;
  if (!src || !rows.length) return [];
  const stU = st?.rows[0] ? normUnit(rawAt(st, st.rows[0], UNIT_COLS), st, "") : "";
  const f = (raw: string, u?: string) => fmt(raw, u, pw);
  const findT = (low: string) =>
    t418 && tRows.find((r) => clean(rawAt(t418, r, NAME_COLS), pw).toLowerCase() === low);
  return rows.map((row, idx) => {
    const name = clean(rawAt(src, row, NAME_COLS) || row.cells[0] || "", pw);
    const m = src === st ? findT(name.toLowerCase()) : undefined;
    const unit = normUnit(rawAt(src, row, UNIT_COLS), src, src === st ? stU : "");
    const [mT, mR] = m && t418 ? [t418, m] : [src, row];
    const mAmt = m ? rawAt(mT, m, AMT_COLS) : "";
    const useM = Boolean(mAmt && readCell(mAmt).kind !== "gap");
    const prin = useM
      ? f(mAmt, normUnit(rawAt(mT, mR, UNIT_COLS), mT, unit))
      : f(rawAt(src, row, AMT_COLS), unit);
    const lev = rowLev(src, row, pw);
    const rM = f(rawAt(mT, mR, ["Ranking"]));
    const rank = rM !== "–" ? rM : f(rawAt(src, row, ["Ranking"]));
    const [sp, mat] = [spreadText(mT, mR, pw), f(rawAt(mT, mR, ["Maturity"]))];
    const cells = [prin, sp, mat, rank, lev.reported, lev.adjusted, lev.covenant];
    return { id: `${String(row.line)}-${String(idx)}`, name, cash: false, line: row.line, cells };
  });
}

type Val = { text: string; period: string; line: number };
function summaryData(entry: OutputEntry, entries: readonly OutputEntry[], pw?: string | null) {
  const pick = (h: string, cols: readonly string[], field?: string, u?: string, e = entry) => {
    const t = tableUnder(e, h);
    const [f, p, v] = t
      ? [columnOf(t, "Field"), columnOf(t, "Period"), col(t, cols)]
      : [-1, -1, -1];
    if (!t || v < 0 || (field && f < 0)) return null;
    const rows = field
      ? t.rows.filter((r) => (r.cells[f] ?? "").trim().toLowerCase() === field)
      : t.rows;
    const picked =
      rows.length && p >= 0 ? latestReportedItem(rows, (r) => r.cells[p] ?? "") : rows.at(-1);
    if (!picked) return null;
    const text = fmt(picked.cells[v], rawAt(t, picked, ["Unit", "Reporting unit"]) || u, pw);
    if (text === "–") return null;
    return { text, period: p >= 0 ? (picked.cells[p] ?? "").trim() : "", line: picked.line };
  };
  const cash =
    pick(TBLS[1], ["Cash"]) ?? pick(TBLS[2], ["Cash"]) ?? pick(TBLS[3], ["Value"], "cash");
  const undrawn =
    pick(TBLS[3], ["Value"], "undrawn committed facilities") ??
    pick(TBLS[2], ["Undrawn committed facilities"]);
  const icCols = ["EBITDA / cash interest", "Adjusted EBITDA / cash interest"];
  const ic = pick(TBLS[4], icCols, undefined, "x") ?? pick(TBLS[3], ["Value"], "interest cover");
  const same =
    !cash?.period || !undrawn?.period || periodLabel(cash.period) === periodLabel(undrawn.period);
  const tag = (v: Val) => (!same && v.period ? ` (${periodLabel(v.period)})` : "");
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
      { label: "Liquidity", value: liq, entry, line: cash?.line ?? undrawn?.line },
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
    { id: "cash", name: "Cash", cells: [cash, ...PAD], cash: true, line: cashLine },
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
              <tr key={r.id} className={r.cash ? "bg-surface-subtle" : undefined}>
                <th scope="row" className="py-1.5 pr-3 text-left font-medium text-text-primary">
                  {r.name}
                </th>
                {r.cells.map((v, i) => (
                  <td key={HEADERS[i + 1]} className={tdC(r.cash, i)}>
                    {v}
                  </td>
                ))}
                <td className="py-1.5 pl-2 text-right">{src(lead.entry, r.line, r.name)}</td>
              </tr>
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
          </div>
        ))}
      </dl>
    </div>
  );
}
