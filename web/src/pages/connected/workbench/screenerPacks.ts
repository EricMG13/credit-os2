import { compareDecimal, readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { serviceText } from "../api";
import type { QueryRow } from "./workbenchTypes";

export type ScreenerMode = "issuers" | "instruments";
export type ScreenerPackId =
  | "credit_overview"
  | "full_financials"
  | "market_rv"
  | "credit_scorecard"
  | "risk_covenants_posture";
export type SortDirection = "asc" | "desc";
export type ScreenerColumn = ReturnType<typeof colDef>;
type Scalar = string | number | null | undefined;

const FACTORS =
  "Scale|Market position|Regulatory exposure|Technology|Barriers to entry|Leverage|Free cash flow|Liquidity|Rating trend|Geographic diversification|Product diversification|Market share|Customer concentration|Market access|Maturity profile|Interest cover|Financial policy".split(
    "|",
  );
const SPEC =
  "issuer.name|Issuer|Issuer;run.sector|Sector|Issuer;run.state|Run state|Issuer;currency|Currency|Issuer;rating.rank|Composite rating|Rating;cp1.ratio.net_lev|Net leverage|Financials|x;cp1.ratio.gross_lev|Gross leverage|Financials|x;cp1.ratio.int_cov|Interest coverage|Financials|x;cp1.ratio.gross_margin|Gross margin|Financials|%;cp1.ratio.ebitda_margin|EBITDA margin|Financials|%;cp1.ratio.fcf_conversion|FCF conversion|Financials|%;cp1.ratio.revenue_growth|Revenue growth|Financials|%;cp1.ratio.capex_pct|CapEx % revenue|Financials|%;cp1.ratio.debt_to_cap|Debt / cap|Financials|%;asset_class|Asset class|Market & RV;rv.Loan Type|Loan type|Market & RV;rv.Ranking|Ranking|Market & RV;rv.Maturity|Maturity|Market & RV;rv.Size|Size|Market & RV||right;rv.mid_3y_dm|Mid 3Y DM|Market & RV|bps;rv.mid_ytm|Mid YTM|Market & RV|%;rv.ytw|YTW|Market & RV|%;rv.oas|OAS|Market & RV|bps;rv.z_spread|Z-Spread|Market & RV|bps;rv.bid|Bid|Market & RV|pts;rv.Δ1M|Δ1M price|Market & RV|pts;rv.ΔYTD|ΔYTD price|Market & RV|pts;rv.Bloomberg|Bloomberg|Identifiers||left|1;rv.FIGI|FIGI|Identifiers||left|1;rec.credit_score|Credit score|Scorecard||right;rec.valuation_score|Valuation score|Scorecard||right;rec.final|Proposed rec|Scorecard;covenant.headroom_x|Covenant headroom (×)|Risk & Posture|x;covenant.headroom_pct|Covenant headroom (%)|Risk & Posture|%;clearance.status|Clearance|Risk & Posture;posture.status|Portfolio posture|Risk & Posture;trend.direction|Trend direction|Risk & Posture".split(
    ";",
  );
const colDef = (e: string) => {
  const [id = "", label = "", group = "", unit, align, inst] = e.split("|");
  return {
    id,
    field: id,
    label,
    group,
    unit: unit || undefined,
    align: align === "right" || unit ? "right" : "left",
    sortable: true,
    instrumentsOnly: inst === "1" || undefined,
  };
};
const ALL_COLUMNS: readonly ScreenerColumn[] = [
  ...SPEC.map(colDef),
  ...FACTORS.map((n) => colDef(`cp2.factor.${n}|${n}|Scorecard||right`)),
];
const BY_ID = new Map(ALL_COLUMNS.map((c) => [c.id, c]));
export const SCREENER_PACKS = [
  "credit_overview:Credit Overview:issuer.name|run.sector|rating.rank|cp1.ratio.net_lev|cp1.ratio.int_cov|rv.mid_3y_dm|rv.Δ1M|rec.credit_score|rec.final",
  "full_financials:Full Financials:issuer.name|currency|cp1.ratio.net_lev|cp1.ratio.gross_lev|cp1.ratio.int_cov|cp1.ratio.gross_margin|cp1.ratio.ebitda_margin|cp1.ratio.fcf_conversion|cp1.ratio.revenue_growth|cp1.ratio.capex_pct|cp1.ratio.debt_to_cap",
  "market_rv:Market & RV:issuer.name|rating.rank|asset_class|rv.Loan Type|rv.Ranking|rv.Maturity|rv.Size|rv.mid_3y_dm|rv.mid_ytm|rv.ytw|rv.oas|rv.z_spread|rv.bid|rv.Δ1M|rv.ΔYTD",
  `credit_scorecard:Credit Scorecard:issuer.name|rating.rank|rec.credit_score|rec.valuation_score|rec.final|${FACTORS.map((n) => `cp2.factor.${n}`).join("|")}`,
  "risk_covenants_posture:Risk, Covenants & Posture:issuer.name|rating.rank|covenant.headroom_x|covenant.headroom_pct|clearance.status|posture.status|trend.direction|run.state",
].map((line) => {
  const [id = "", label = "", fields = ""] = line.split(":");
  return { id: id as ScreenerPackId, label, columnIds: fields.split("|") };
});
export const availableColumnsForMode = (m: ScreenerMode) =>
  m === "instruments" ? ALL_COLUMNS : ALL_COLUMNS.filter((c) => !c.instrumentsOnly);
function sanitizeColumnsForMode(ids: readonly string[], mode: ScreenerMode): string[] {
  const ok = ids.filter((id, i) => {
    const c = BY_ID.get(id);
    return Boolean(c && (mode !== "issuers" || !c.instrumentsOnly) && ids.indexOf(id) === i);
  });
  return ok.length ? ok : ["issuer.name"];
}
export function resolveColumns(ids: readonly string[] | null, id: ScreenerPackId, m: ScreenerMode) {
  const raw =
    ids ?? (SCREENER_PACKS.find((p) => p.id === id) ?? SCREENER_PACKS[0])?.columnIds ?? [];
  return sanitizeColumnsForMode(raw, m).flatMap((x) => BY_ID.get(x) ?? []);
}
export const packColumns = (id: ScreenerPackId, m: ScreenerMode) => resolveColumns(null, id, m);
export function toggleCustomColumn(ids: readonly string[], colId: string, m: ScreenerMode) {
  const cur = sanitizeColumnsForMode(ids, m);
  const col = BY_ID.get(colId);
  if (!col || (m === "issuers" && col.instrumentsOnly)) return cur;
  const nxt = cur.includes(colId) ? cur.filter((x) => x !== colId) : [...cur, colId];
  return sanitizeColumnsForMode(nxt, m);
}
const SCALE = new Map<string, number>([
  ...[
    "AAA AA+ AA AA- A+ A A- BBB+ BBB BBB- BB+ BB BB- B+ B B- CCC+ CCC CCC- CC C",
    "Aaa Aa1 Aa2 Aa3 A1 A2 A3 Baa1 Baa2 Baa3 Ba1 Ba2 Ba3 B1 B2 B3 Caa1 Caa2 Caa3 Ca C",
  ].flatMap((l) => l.split(" ").map((s, i): [string, number] => [s.toLowerCase(), i + 1])),
  ...(["sd", "rd", "sd/rd"] as const).map((s): [string, number] => [s, 22]),
  ["d", 23],
]);
const MISSING = new Set(
  "|-|–|—|unclassified|nr|n/a|not supplied|not stated|not applicable|not calculated".split("|"),
);
const strCmp = (x: string, y: string) => (x < y ? -1 : x > y ? 1 : 0);
const bottomNull = <T>(a: T | null, b: T | null, d: SortDirection, c: (x: T, y: T) => number) => {
  if (a === null || b === null) return a === b ? 0 : a === null ? 1 : -1;
  return (d === "desc" ? -1 : 1) * c(a, b);
};
const rankOf = (v: Scalar) => {
  if (typeof v === "number") return Number.isInteger(v) && v >= 1 && v <= 23 ? v : null;
  if (typeof v !== "string") return null;
  const s = v
    .trim()
    .replace(/\s*\*[+-]?$/, "")
    .toLowerCase();
  return SCALE.get(s) ?? null;
};
const isoOf = (v: Scalar) => {
  const m = /^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?(?:T.*)?$/.exec(v == null ? "" : String(v).trim());
  return m?.[1] ? `${m[1]}-${m[2] ?? "12"}-${m[3] ?? "31"}` : null;
};
const normOf = (v: Scalar) => {
  const s = v == null ? "" : String(v).trim().toLowerCase();
  return s && !MISSING.has(s) ? s : null;
};
const decOf = (v: Scalar) => (v == null ? null : readDecimal(String(v)));
const compareRatingRank = (a: Scalar, b: Scalar, d: SortDirection = "asc") =>
  bottomNull(rankOf(a), rankOf(b), d, (x, y) => x - y);
const compareIsoMaturity = (a: Scalar, b: Scalar, d: SortDirection = "asc") =>
  bottomNull(isoOf(a), isoOf(b), d, strCmp);
const compareTextBottomNull = (a: Scalar, b: Scalar, d: SortDirection = "asc") =>
  bottomNull(normOf(a), normOf(b), d, strCmp);
const compareNumericBottomNull = (a: Scalar, b: Scalar, d: SortDirection = "asc") =>
  bottomNull(decOf(a), decOf(b), d, compareDecimal);
const ALIAS: Record<string, readonly string[]> = {
  net_lev: ["net_debt_to_ebitda", "net_leverage"],
  gross_lev: ["total_debt_to_ebitda"],
  int_cov: ["ebitda_to_cash_interest"],
};
const DIRECT = new Map(
  "issuer.name:name,run.sector:runSector,run.state:runState,currency:currency,asset_class:assetClass,rec.credit_score:creditScore,rec.valuation_score:valuationScore,clearance.status:clearanceStatus,posture.status:postureStatus,trend.direction:trendDirection"
    .split(",")
    .map((p) => p.split(":") as [string, keyof QueryRow]),
);
const covU = (u?: string) =>
  ({ "×": "x", pp: "%" })[u?.trim().toLowerCase() ?? ""] ?? u?.trim().toLowerCase();
const ISO_CCY =
  typeof Intl.supportedValuesOf === "function" ? new Set(Intl.supportedValuesOf("currency")) : null;
const ratioCell = (row: QueryRow, field: string, pk: string | null) => {
  const k = field.slice(10);
  const r = pk ? (row.ratios?.[pk] ?? row.cp1?.ratios?.[pk]) : row.cp1?.ratio;
  return [k, ...(ALIAS[k] ?? [])].map((n) => r?.[n]).find(Boolean);
};
const sizeUnit = (row: QueryRow) => {
  const c0 = row.rv?.size_currency ?? row.rv?.sizeCurrency;
  const raw = c0 ?? row.size_currency ?? row.sizeCurrency ?? row.currency ?? "";
  const c = String(raw).trim().toUpperCase();
  return (ISO_CCY ? ISO_CCY.has(c) : /^[A-Z]{3}$/.test(c)) ? `${c} millions` : undefined;
};
function readScreenerField(row: QueryRow, field: string, pk: string | null): Scalar {
  const prop = DIRECT.get(field);
  if (prop) return row[prop] as Scalar;
  if (field === "rating.rank") return row.composite === "NR" ? null : row.composite;
  if (field === "rec.final")
    return row.status === "blank" || row.status === "na" ? null : row.finalRecommendation;
  if (field.startsWith("cp2.factor.")) return row.factors?.[field.slice(11)];
  if (field.startsWith("cp1.ratio.")) return ratioCell(row, field, pk)?.value;
  if (field.startsWith("covenant.headroom_")) {
    const w = field.endsWith("_x") ? "x" : "%";
    return row.covenants?.tests?.find(
      (t) => t.applies === true && covU(t.unit) === w && decOf(t.headroom) !== null,
    )?.headroom;
  }
  if (!field.startsWith("rv.")) return null;
  const k = field.slice(3);
  if (k === "Maturity") {
    const m = row.maturity;
    return (typeof m === "string" ? m : m?.text) ?? row.rv?.Maturity;
  }
  return row.rv?.[k] ?? row.rv?.[k.toLowerCase()];
}
export function screenerCell(row: QueryRow, col: ScreenerColumn, pk: string | null) {
  const raw = readScreenerField(row, col.field, pk);
  if (raw == null || raw === "") return { text: "–", computed: false };
  const u = col.id === "rv.Size" ? sizeUnit(row) : col.unit;
  const text = serviceText(
    col.align === "right" ? displayNumber(String(raw), u, "grid") : String(raw).trim() || "–",
  );
  const cp = text !== "–" && col.field.startsWith("cp1.ratio.");
  return { text, computed: cp && ratioCell(row, col.field, pk)?.origin === "computed" };
}
export function sortScreenerRows(
  rows: readonly QueryRow[],
  col: ScreenerColumn | undefined,
  dir: SortDirection,
  pk: string | null,
) {
  if (!col) return [...rows];
  const fn =
    col.id === "rv.Maturity"
      ? compareIsoMaturity
      : col.align === "right"
        ? compareNumericBottomNull
        : compareTextBottomNull;
  const cmp = (a: QueryRow, b: QueryRow) =>
    col.id === "rating.rank"
      ? compareRatingRank(a.ratingRank ?? a.composite, b.ratingRank ?? b.composite, dir)
      : fn(readScreenerField(a, col.field, pk), readScreenerField(b, col.field, pk), dir);
  return [...rows].sort((a, b) => cmp(a, b) || a.key.localeCompare(b.key));
}
