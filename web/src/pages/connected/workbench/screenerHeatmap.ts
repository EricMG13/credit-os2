import { compareDecimal } from "@/utils/decimalText";
import { DESK_RV_IDS, decOf, rankOf, readScreenerField, screenerUnit } from "./screenerPacks";
import type { ScreenerColumn } from "./screenerPacks";
import { isEligibleRun } from "./workbenchApi";
import type { QueryRow } from "./workbenchTypes";

export type HeatmapMode = "off" | "relative" | "collective";
type Scale = "lower" | "higher" | "sequential";
function mk(step: string, rank: number, count: number, tip: string, cl?: string, bg?: string) {
  return { className: cl, backgroundColor: bg, step, rank, count, tooltip: tip };
}
type CellStyle = ReturnType<typeof mk>;
const s = (v: string) => new Set(v.split("|"));
const NON_NEG = s("cp1.ratio.net_lev|cp1.ratio.gross_lev|cp1.ratio.debt_to_cap|cp1.ratio.int_cov");
const LOWER = s(
  "cp1.ratio.net_lev|cp1.ratio.gross_lev|cp1.ratio.debt_to_cap|rating.rank|rec.credit_score|rec.valuation_score",
);
const HIGHER = s(
  "cp1.ratio.int_cov|cp1.ratio.gross_margin|cp1.ratio.ebitda_margin|cp1.ratio.fcf_conversion|cp1.ratio.revenue_growth|covenant.headroom_x|covenant.headroom_pct",
);
const SEQ = s(
  "rv.mid_3y_dm|rv.mid_ytm|rv.ytw|rv.oas|rv.z_spread|rv.bid|rv.Δ1M|rv.ΔYTD|rv.Size|cp1.ratio.capex_pct",
);
const DIV = [
  ["div-2", "bg-pastel-green-fill text-pastel-green-ink"],
  ["div-1", "bg-pastel-green-soft-fill text-pastel-green-soft-ink"],
  ["div-0", undefined],
  ["div--1", "bg-pastel-red-soft-fill text-pastel-red-soft-ink"],
  ["div--2", "bg-pastel-red-fill text-pastel-red-ink"],
] as const;

function scaleOf(id: string): Scale | null {
  if (DESK_RV_IDS.includes(id)) return null;
  if (LOWER.has(id) || id.startsWith("cp2.factor.")) return "lower";
  return HIGHER.has(id) ? "higher" : SEQ.has(id) ? "sequential" : null;
}

function collectValues(rows: readonly QueryRow[], col: ScreenerColumn, pk: string | null) {
  const entries: { key: string; val: NonNullable<ReturnType<typeof decOf>> }[] = [];
  const sizeUnits = col.id === "rv.Size" ? new Set<string>() : null;
  const isR = col.id === "rating.rank";
  for (const row of rows) {
    const raw = readScreenerField(row, col.field, pk);
    const rk = isR ? rankOf(raw) : null;
    const val = isR ? (rk === null ? null : { n: BigInt(rk), places: 0 }) : decOf(raw);
    if (!val || (NON_NEG.has(col.id) && val.n < 0n)) continue;
    if (sizeUnits) {
      const unit = screenerUnit(row, col, pk)?.trim().toLowerCase().replace(/\s+/g, " ") ?? "";
      if (!unit || sizeUnits.add(unit).size > 1) return null;
    }
    entries.push({ key: row.key, val });
  }
  return entries.length >= 3 ? entries : null;
}

function styleFor(scale: Scale, m: number, d: number, i: number, j: number, basis: string) {
  const n = d / 2 + 1;
  if (scale === "sequential") {
    const tip = `Rank ${String(i + 1)} of ${String(n)} (1 = lowest) · ${basis}`;
    if (4 * m < d) return mk("seq-0", i + 1, n, tip);
    const st = 2 * m < d ? "seq-1" : 4 * m < 3 * d ? "seq-2" : "seq-3";
    const p = 2 * m < d ? 8 : 4 * m < 3 * d ? 16 : 24;
    const bg = `color-mix(in srgb, var(--color-text-link) ${String(p)}%, transparent)`;
    return mk(st, i + 1, n, tip, "text-text-primary", bg);
  }
  const q = scale === "higher" ? m : d - m;
  const idx = 5 * q >= 4 * d ? 0 : 5 * q >= 3 * d ? 1 : 5 * q > 2 * d ? 2 : 5 * q > d ? 3 : 4;
  const [step, cls] = DIV[idx];
  const rank = (scale === "higher" ? n - j : i) + 1;
  return mk(step, rank, n, `Rank ${String(rank)} of ${String(n)} (1 = best) · ${basis}`, cls);
}

export function computeScreenerHeatmap(p: {
  mode: HeatmapMode;
  viewRows: readonly QueryRow[];
  selectedIds: ReadonlySet<string>;
  collectiveRows?: readonly QueryRow[];
  columns: readonly ScreenerColumn[];
  periodKey: string | null;
  unavailableIds: ReadonlySet<string>;
}) {
  if (p.mode === "off") return null;
  const sel = p.mode === "relative" ? p.viewRows.filter((r) => p.selectedIds.has(r.key)) : [];
  let basis: "selected" | "view" | "coverage" = "coverage";
  let source = p.collectiveRows ?? p.viewRows;
  let label = "Collective · coverage";
  if (p.mode === "relative") {
    const useSel = sel.length >= 3;
    basis = useSel ? "selected" : "view";
    source = useSel ? sel : p.viewRows;
    label = useSel ? "Relative · selected" : "Relative · current view";
  }
  const cohortRows = source.filter(isEligibleRun);
  const cells = new Map<string, Map<string, CellStyle>>();
  let [hasDirectional, hasSequential] = [false, false];
  for (const col of p.columns) {
    const scale = p.unavailableIds.has(col.id) ? null : scaleOf(col.id);
    const entries = scale ? collectValues(cohortRows, col, p.periodKey) : null;
    if (!scale || !entries) continue;
    entries.sort((a, b) => compareDecimal(a.val, b.val));
    const n = entries.length;
    const same = (a: number, b: number) => {
      const [x, y] = [entries[a], entries[b]];
      return Boolean(x && y && compareDecimal(x.val, y.val) === 0);
    };
    if (same(0, n - 1)) continue;
    let i = 0;
    while (i < n) {
      let j = i + 1;
      while (j < n && same(i, j)) j += 1;
      const styled = styleFor(scale, i + j - 1, 2 * (n - 1), i, j, label);
      for (const e of entries.slice(i, j))
        cells.set(e.key, (cells.get(e.key) ?? new Map<string, CellStyle>()).set(col.id, styled));
      i = j;
    }
    if (scale === "sequential") hasSequential = true;
    else hasDirectional = true;
  }
  const cell = (rowKey: string, colId: string) => cells.get(rowKey)?.get(colId) ?? null;
  return { basis, cohortRowCount: cohortRows.length, hasDirectional, hasSequential, cell };
}
