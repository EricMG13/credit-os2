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
export type ScreenerColumn = {
  id: string;
  field: string;
  label: string;
  group: string;
  unit?: string;
  align: "left" | "right";
  sortable: boolean;
  instrumentsOnly?: boolean;
};

type Scalar = string | number | null | undefined;

const FACTORS =
  "Scale|Market position|Regulatory exposure|Technology|Barriers to entry|Leverage|Free cash flow|Liquidity|Rating trend|Geographic diversification|Product diversification|Market share|Customer concentration|Market access|Maturity profile|Interest cover|Financial policy".split(
    "|",
  );
const SPEC =
  "issuer.name|Issuer|Issuer;run.sector|Sector|Issuer;run.state|Run state|Issuer;currency|Currency|Issuer;rating.rank|Composite rating|Rating;cp1.ratio.net_lev|Net leverage|Financials|x;cp1.ratio.gross_lev|Gross leverage|Financials|x;cp1.ratio.int_cov|Interest coverage|Financials|x;cp1.ratio.gross_margin|Gross margin|Financials|%;cp1.ratio.ebitda_margin|EBITDA margin|Financials|%;cp1.ratio.fcf_conversion|FCF conversion|Financials|%;cp1.ratio.revenue_growth|Revenue growth|Financials|%;cp1.ratio.capex_pct|CapEx % revenue|Financials|%;cp1.ratio.debt_to_cap|Debt / cap|Financials|%;asset_class|Asset class|Market & RV;rv.Loan Type|Loan type|Market & RV;rv.Ranking|Ranking|Market & RV;rv.Maturity|Maturity|Market & RV;rv.Size|Size|Market & RV|$m;rv.mid_3y_dm|Mid 3Y DM|Market & RV|bps;rv.mid_ytm|Mid YTM|Market & RV|%;rv.ytw|YTW|Market & RV|%;rv.oas|OAS|Market & RV|bps;rv.z_spread|Z-Spread|Market & RV|bps;rv.bid|Bid|Market & RV|pts;rv.Δ1M|Δ1M price|Market & RV|pts;rv.ΔYTD|ΔYTD price|Market & RV|pts;rv.Bloomberg|Bloomberg|Identifiers||left|1;rv.FIGI|FIGI|Identifiers||left|1;rec.credit_score|Credit score|Scorecard||right;rec.valuation_score|Valuation score|Scorecard||right;rec.final|Proposed rec|Scorecard;covenant.headroom_x|Covenant headroom (×)|Risk & Posture|x;covenant.headroom_pct|Covenant headroom (%)|Risk & Posture|%;clearance.status|Clearance|Risk & Posture;posture.status|Portfolio posture|Risk & Posture;trend.direction|Trend direction|Risk & Posture".split(
    ";",
  );
const colDef = (entry: string): ScreenerColumn => {
  const [id = "", label = "", group = "", unit, align, inst] = entry.split("|");
  return {
    id,
    field: id,
    label,
    group,
    sortable: true,
    ...(unit ? { unit } : {}),
    align: align === "right" || Boolean(unit) ? "right" : "left",
    ...(inst === "1" ? { instrumentsOnly: true } : {}),
  };
};
const ALL_COLUMNS: readonly ScreenerColumn[] = [
  ...SPEC.map(colDef),
  ...FACTORS.map((n): ScreenerColumn => ({
    id: `cp2.factor.${n}`,
    field: `cp2.factor.${n}`,
    label: n,
    group: "Scorecard",
    align: "right",
    sortable: true,
  })),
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
export const availableColumnsForMode = (mode: ScreenerMode) =>
  mode === "instruments" ? ALL_COLUMNS : ALL_COLUMNS.filter((c) => !c.instrumentsOnly);

export function sanitizeColumnsForMode(activeIds: readonly string[], mode: ScreenerMode): string[] {
  const seen = new Set<string>();
  return activeIds.filter((id) => {
    const col = BY_ID.get(id);
    if (!col || (mode === "issuers" && col.instrumentsOnly) || seen.has(id)) return false;
    seen.add(id);
    return true;
  });
}

export const packColumns = (packId: ScreenerPackId, mode: ScreenerMode): ScreenerColumn[] =>
  sanitizeColumnsForMode(
    SCREENER_PACKS.find((p) => p.id === packId)?.columnIds ?? SCREENER_PACKS[0]?.columnIds ?? [],
    mode,
  ).flatMap((id) => BY_ID.get(id) ?? []);

export function toggleCustomColumn(
  ids: readonly string[],
  colId: string,
  mode: ScreenerMode,
): string[] {
  const cur = sanitizeColumnsForMode(ids, mode);
  const col = BY_ID.get(colId);
  if (!col || (mode === "issuers" && col.instrumentsOnly)) return cur;
  const next = cur.includes(colId) ? cur.filter((id) => id !== colId) : [...cur, colId];
  return sanitizeColumnsForMode(next, mode);
}

const SCALE = new Map<string, number>([
  ...[
    "AAA AA+ AA AA- A+ A A- BBB+ BBB BBB- BB+ BB BB- B+ B B- CCC+ CCC CCC- CC C",
    "Aaa Aa1 Aa2 Aa3 A1 A2 A3 Baa1 Baa2 Baa3 Ba1 Ba2 Ba3 B1 B2 B3 Caa1 Caa2 Caa3 Ca C",
  ].flatMap((line) => line.split(" ").map((s, i): [string, number] => [s.toLowerCase(), i + 1])),
  ["sd", 22],
  ["rd", 22],
  ["sd/rd", 22],
  ["d", 23],
]);
const MISSING = new Set(["", "-", "–", "—", "unclassified", "nr", "n/a"]);
const strCmp = (x: string, y: string) => (x < y ? -1 : x > y ? 1 : 0);
const bottomNull = <T>(a: T | null, b: T | null, d: SortDirection, c: (x: T, y: T) => number) => {
  if (a === null || b === null) return a === b ? 0 : a === null ? 1 : -1;
  return (d === "desc" ? -1 : 1) * c(a, b);
};
const rankOf = (v: Scalar) => {
  if (typeof v === "number") return Number.isInteger(v) && v >= 1 && v <= 23 ? v : null;
  if (typeof v !== "string") return null;
  return (
    SCALE.get(
      v
        .trim()
        .replace(/\s*\*[+-]?$/, "")
        .toLowerCase(),
    ) ?? null
  );
};
const strOf = (v: Scalar) => (v == null ? null : String(v));
const isoOf = (v: Scalar) => {
  const s = strOf(v);
  const m = s ? /^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?(?:T.*)?$/.exec(s.trim()) : null;
  return m?.[1] ? `${m[1]}-${m[2] ?? "12"}-${m[3] ?? "31"}` : null;
};
const normOf = (v: Scalar) => {
  const s = strOf(v)?.trim().toLowerCase();
  return s && !MISSING.has(s) ? s : null;
};
const decOf = (v: Scalar) => (v == null ? null : readDecimal(String(v)));

export const compareRatingRank = (a: Scalar, b: Scalar, dir: SortDirection = "asc") =>
  bottomNull(rankOf(a), rankOf(b), dir, (x, y) => x - y);
export const compareIsoMaturity = (a: Scalar, b: Scalar, dir: SortDirection = "asc") =>
  bottomNull(isoOf(a), isoOf(b), dir, strCmp);
export const compareTextBottomNull = (a: Scalar, b: Scalar, dir: SortDirection = "asc") =>
  bottomNull(normOf(a), normOf(b), dir, strCmp);
export const compareNumericBottomNull = (a: Scalar, b: Scalar, dir: SortDirection = "asc") =>
  bottomNull(decOf(a), decOf(b), dir, compareDecimal);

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

export function readScreenerField(row: QueryRow, field: string, periodKey: string | null): Scalar {
  const prop = DIRECT.get(field);
  if (prop) return row[prop] as Scalar;
  if (field === "rating.rank")
    return row.composite === "NR" ? null : (row.composite ?? row.ratingRank);
  if (field === "rec.final")
    return row.status === "blank" || row.status === "na" ? null : row.finalRecommendation;
  if (field.startsWith("cp2.factor.")) return row.factors?.[field.slice(11)];
  if (field.startsWith("cp1.ratio.")) {
    const k = field.slice(10);
    const r = periodKey ? (row.ratios?.[periodKey] ?? row.cp1?.ratios[periodKey]) : row.cp1?.ratio;
    return [k, ...(ALIAS[k] ?? [])].map((n) => r?.[n]).find(Boolean)?.value;
  }
  if (field.startsWith("covenant.headroom_"))
    return row.covenants?.tests?.find(
      (t) => t.applies !== false && t.unit === (field.endsWith("_x") ? "x" : "%"),
    )?.headroom;
  if (!field.startsWith("rv.")) return null;
  const k = field.slice(3);
  return k === "Maturity"
    ? ((typeof row.maturity === "string" ? row.maturity : row.maturity?.text) ?? row.rv?.Maturity)
    : (row.rv?.[k] ?? row.rv?.[k.toLowerCase()]);
}

export const screenerCellText = (row: QueryRow, col: ScreenerColumn, periodKey: string | null) => {
  const raw = readScreenerField(row, col.field, periodKey);
  if (raw == null || raw === "") return "–";
  return serviceText(
    col.align === "right"
      ? displayNumber(String(raw), col.unit, "grid")
      : String(raw).trim() || "–",
  );
};
