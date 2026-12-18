import { temperatureBandLabels, temperatureMark, type CreditBands } from "@/utils/creditColour";
import { compareDecimal, decimalText, readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { serviceText } from "../api";
import type { QueryRow, SortSpec } from "./workbenchTypes";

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
  "issuer.name|Issuer|Issuer;run.sector|Sector|Issuer;run.state|Run state|Issuer;currency|Currency|Issuer;rating.rank|Composite rating|Rating;cp1.ratio.net_lev|Net leverage|Financials|x;cp1.ratio.gross_lev|Gross leverage|Financials|x;cp1.ratio.int_cov|Interest coverage|Financials|x;cp1.ratio.gross_margin|Gross margin|Financials|%;cp1.ratio.ebitda_margin|EBITDA margin|Financials|%;cp1.ratio.fcf_conversion|FCF conversion|Financials|%;cp1.ratio.revenue_growth|Revenue growth|Financials|%;cp1.ratio.capex_pct|CapEx % revenue|Financials|%;cp1.ratio.debt_to_cap|Debt / cap|Financials|%;asset_class|Asset class|Market & RV;rv.Loan Type|Loan type|Market & RV;rv.Ranking|Ranking|Market & RV;rv.Maturity|Maturity|Market & RV;rv.Size|Size|Market & RV||right;rv.mid_3y_dm|Mid 3Y DM|Market & RV|bps;rv.mid_ytm|Mid YTM|Market & RV|%;rv.ytw|YTW|Market & RV|%;rv.oas|OAS|Market & RV|bps;rv.z_spread|Z-Spread|Market & RV|bps;rv.bid|Bid|Market & RV|pts;rv.Δ1M|Δ1M price|Market & RV|pts;rv.ΔYTD|ΔYTD price|Market & RV|pts;rv.Loan Name|Loan name|Market & RV;rv.Issue Date|Issue date|Market & RV;rv.Sponsor|Sponsor|Issuer;rv.Domiciled|Domicile|Issuer;rv.RV Signal|Desk RV signal|Market & RV||left|1;rv.DM vs Peer|Desk DM vs peer (bps)|Market & RV|bps||1;rv.Peer 3Y DM|Desk peer 3Y DM (bps)|Market & RV|bps||1;rv.Peer Basis|Desk peer basis|Market & RV||left|1;rv.Bloomberg|Bloomberg|Identifiers||left|1;rv.FIGI|FIGI|Identifiers||left|1;rec.credit_score|Credit score|Scorecard||right;rec.valuation_score|Valuation score|Scorecard||right;rec.final|Recommendation|Scorecard;covenant.headroom_x|Minimum covenant headroom (x)|Risk & Posture|x;covenant.headroom_pct|Minimum covenant headroom (pp)|Risk & Posture|pp;clearance.status|Clearance|Risk & Posture;posture.status|Portfolio posture|Risk & Posture;trend.direction|Trend direction|Risk & Posture".split(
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
  "market_rv:Market & RV:issuer.name|rating.rank|asset_class|rv.Loan Type|rv.Ranking|rv.Maturity|rv.Size|rv.mid_3y_dm|rv.mid_ytm|rv.ytw|rv.oas|rv.z_spread|rv.bid|rv.Δ1M|rv.ΔYTD|rv.RV Signal|rv.DM vs Peer",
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
const textKey = (v: Scalar): number | string | null => {
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  const s = typeof v === "string" ? v.trim().toLowerCase() : "";
  return s && !MISSING.has(s) ? s : null;
};
const cmpText = (a: number | string, b: number | string) => {
  if (typeof a === "number") return typeof b === "number" ? a - b : -1;
  return typeof b === "string" ? strCmp(a, b) : 1;
};
const SCI = /^([+\-−–]?)(\d+)(?:\.(\d+))?[eE]([+-]?\d+)$/;
const decOf = (v: Scalar) => {
  const s = v == null ? "" : String(v).trim();
  const m = SCI.exec(s);
  if (!m) return readDecimal(s);
  const [, sign, whole = "", fraction = "", exponent] = m;
  const shift = Number(exponent);
  if (Math.abs(shift) > 300) return null;
  const n = BigInt(whole + fraction);
  return { n: sign && sign !== "+" ? -n : n, places: fraction.length - shift };
};
const compareRatingRank = (a: Scalar, b: Scalar, d: SortDirection = "asc") =>
  bottomNull(rankOf(a), rankOf(b), d, (x, y) => x - y);
const compareIsoMaturity = (a: Scalar, b: Scalar, d: SortDirection = "asc") =>
  bottomNull(isoOf(a), isoOf(b), d, strCmp);
const compareTextBottomNull = (a: Scalar, b: Scalar, d: SortDirection = "asc") =>
  bottomNull(textKey(a), textKey(b), d, cmpText);
const compareNumericBottomNull = (a: Scalar, b: Scalar, d: SortDirection = "asc") =>
  bottomNull(decOf(a), decOf(b), d, compareDecimal);
const ALIAS: Record<string, readonly string[]> = {
  net_lev: ["net_debt_to_ebitda", "net_leverage"],
  gross_lev: ["total_debt_to_ebitda"],
  int_cov: ["ebitda_to_cash_interest"],
};
export function compareDelta(deltas: Record<string, string>, id: string) {
  if (!id.startsWith("cp1.ratio.") || deltas[id] !== undefined) return deltas[id];
  return (ALIAS[id.slice(10)] ?? []).map((key) => deltas[`cp1.ratio.${key}`]).find(Boolean);
}
const fieldMap = (pairs: string) =>
  new Map(pairs.split(",").map((p) => p.split(":") as [string, string]));
const DIRECT = fieldMap(
  "issuer.name:name,issuer.ticker:ticker,issuer.country:country,issuer.domicile:domicile,run.caseKind:caseKind,run.pathway:pathway,run.sector:runSector,run.state:runState,currency:currency,run.asOf:runAsOf,rating.bucket:ratingBucket,rating.outlook_watch:ratingOutlookWatch,rating.moodys:ratingMoodys,rating.sp:ratingSp,rating.fitch:ratingFitch,qualitative.text:qualitativeText,asset_class:assetClass,rec.credit_score:creditScore,rec.valuation_score:valuationScore,clearance.status:clearanceStatus,posture.status:postureStatus,trend.direction:trendDirection",
);
const ALIASES = fieldMap(
  "deskGroup:desk_group,subGroup:sub_group,quote_date:quoteDate,zSpread:z_spread,bloomberg:Bloomberg,figi:FIGI,size:Size",
);
const NUMERIC =
  /^(?:cp1\.ratio\.|cp2\.factor\.|rv\.(?:bid|ask|mid_ytm|mid_3y_dm|ytw|oas|z_spread|zSpread|Size|size|Margin|Coupon|Mid|maturity_year|Δ1D|Δ1W|Δ1M|ΔYTD)$)/;
const covU = (u?: string) =>
  ({ "×": "x", pp: "%" })[u?.trim().toLowerCase() ?? ""] ?? u?.trim().toLowerCase();
const ISO_CCY = new Set(Intl.supportedValuesOf("currency"));
export const isoCurrency = (raw: Scalar) => {
  const code = String(raw ?? "")
    .trim()
    .toUpperCase();
  return ISO_CCY.has(code) ? code : undefined;
};
export const instrumentCurrency = (row: QueryRow) => row.rv?.Currency ?? row.rv?.currency;
export const currencyOf = (row: QueryRow) => isoCurrency(instrumentCurrency(row));
export const comparisonName = ({ name, key }: QueryRow) =>
  serviceText(name?.trim() === key ? "Unnamed issuer" : name?.trim() || "Unnamed issuer");
const ratioCell = (row: QueryRow, field: string, pk: string | null) => {
  const k = field.slice(10);
  const r = pk ? (row.ratios?.[pk] ?? row.cp1?.ratios?.[pk]) : row.cp1?.ratio;
  return [k, ...(ALIAS[k] ?? [])].map((n) => r?.[n]).find(Boolean);
};
const rvKey = (key: string) => key.replaceAll("_", "").toLowerCase();
const readRv = <T>(values: Record<string, T> | undefined, key: string) =>
  values?.[key] ?? Object.entries(values ?? {}).find(([name]) => rvKey(name) === rvKey(key))?.[1];
const scaleOf = (s = "") =>
  /^[kt]/i.test(s) ? "thousands" : /^m/i.test(s) ? "millions" : /^b/i.test(s) ? "billions" : "";
export const sizeUnit = (row: QueryRow, defaultScale = "millions") => {
  const { rv, units, size_currency, sizeCurrency, currency, scale: rowScale } = row;
  const declared = rv?.size_currency ?? rv?.sizeCurrency ?? size_currency ?? sizeCurrency;
  const unit = readRv(units, "rv.Size") ?? readRv(rv, "size_unit");
  const scale = readRv(rv, "size_scale") ?? rv?.scale ?? rowScale;
  const pattern = /^(US\$|[$€£]|[a-z]{3})?\s*(bn|mn|k|m|b|thousands?|millions?|billions?)$/i;
  const [, token = "", suffix] = pattern.exec(String(unit ?? scale ?? defaultScale).trim()) ?? [];
  const symbols: Record<string, string> = { $: "USD", US$: "USD", "€": "EUR", "£": "GBP" };
  const code = isoCurrency(symbols[token.toUpperCase()] ?? (token || declared || currency));
  const magnitude = scaleOf(suffix);
  const scaleSuffix = pattern.exec(String(scale ?? "").trim())?.[2];
  if (scale != null && scaleOf(scaleSuffix) !== magnitude) return;
  if (magnitude && code && (!declared || isoCurrency(declared) === code))
    return `${code} ${magnitude}`;
};
export function readScreenerField(row: QueryRow, field: string, pk: string | null): Scalar {
  if (field === "issuer.key") return row.issuerKey ?? row.key;
  if (field === "rating.rank") return row.composite === "NR" ? null : row.composite;
  if (field === "rec.final")
    return row.status === "blank" || row.status === "na" ? null : row.finalRecommendation;
  if (field.startsWith("cp2.factor.")) return row.factors?.[field.slice(11)];
  if (field.startsWith("cp1.ratio.")) return ratioCell(row, field, pk)?.value;
  if (field.startsWith("covenant.headroom_")) {
    const w = field.endsWith("_x") ? "x" : "%";
    const vals = (row.covenants?.tests ?? [])
      .filter((t) => t.applies === true && covU(t.unit) === w && decOf(t.headroom) !== null)
      .map((t) => t.headroom);
    return vals.sort((a, b) => compareNumericBottomNull(a, b, "asc"))[0];
  }
  if (field === "rv.Maturity" || field === "maturity") {
    const m = row.maturity;
    return (typeof m === "string" ? m : m?.text) ?? row.rv?.Maturity;
  }
  const [group = "", key = ""] = field.split(".");
  if (group === "rv") return readRv(row.rv, key) ?? readRv(row.rv, ALIASES.get(key) ?? key);
  const fields: Record<string, unknown> = row;
  const nested = fields[group] as Record<string, unknown> | undefined;
  const value =
    fields[DIRECT.get(field) ?? field] ?? nested?.[key] ?? nested?.[ALIASES.get(key) ?? key];
  return typeof value === "string" || typeof value === "number" ? value : null;
}
export function screenerUnit(row: QueryRow, col: ScreenerColumn, period: string | null) {
  if (col.id === "rv.Size" || col.id === "rv.size")
    return row.sizeUnit === undefined ? sizeUnit(row, "") : (row.sizeUnit ?? undefined);
  // Headroom is the smallest applicable test; the column fixes its unit (x, or percentage points).
  if (col.id.startsWith("covenant.headroom_")) return col.unit;
  if (col.id.startsWith("cp1.ratio.")) return ratioCell(row, col.id, period)?.unit ?? col.unit;
  const stated = col.id.startsWith("rv.") ? readRv(row.units, col.id) : row.units?.[col.id];
  return stated ?? col.unit;
}
const TEMP: Record<string, Parameters<typeof temperatureMark>[0]> = {
  "cp1.ratio.net_lev": "netLeverage",
  "cp1.ratio.gross_lev": "grossLeverage",
  "cp1.ratio.int_cov": "interestCover",
  "covenant.headroom_pct": "covenantHeadroom",
};
export const DESK_RV_HELP =
  "From the desk's RV sheet as saved. It depends on the sheet's filters and settings at that time. Not a Credit OS calculation.";
// The desk four are Instruments only: every Issuers-mode column feeds the compare delta
// against the benchmark and the scatter's fitted line, and nothing may be computed on a desk figure.
export const DESK_RV_IDS: readonly string[] = [
  "rv.RV Signal",
  "rv.DM vs Peer",
  "rv.Peer 3Y DM",
  "rv.Peer Basis",
];
/** Columns drawn against a fixed 1 to 5 scale; the header shows it beside the label. */
export const SCALE_1_5 = new Set(["rec.credit_score", "rec.valuation_score"]);
export function screenerColumnHelp({ id, unit }: ScreenerColumn, bands?: CreditBands) {
  if (DESK_RV_IDS.includes(id)) return DESK_RV_HELP;
  if (id === "rating.rank") return "Composite of the agency ratings.";
  if (id === "rv.Size") return "Size in the instrument’s currency and reported scale.";
  const metric = TEMP[id];
  const scale = SCALE_1_5.has(id) ? "Scale 1–5. " : "";
  const labels = metric && temperatureBandLabels(metric, bands);
  return (
    [
      scale && scale.trim(),
      unit && `Default unit: ${unit}.`,
      labels && `Pastel shading marks ${labels.warm} (amber) or ${labels.hot} (red).`,
      id === "cp1.ratio.net_lev" &&
        "△ above · ▽ below · ○ at the cohort median (three or more issuers).",
    ]
      .filter(Boolean)
      .join(" ") || undefined
  );
}
function shadeOf(id: string, status: QueryRow["status"], text: string, level?: "warm" | "hot") {
  const prop = id === "rec.final" && status === "proposed";
  const clr = id === "clearance.status";
  const red = (prop && text.endsWith("UW")) || (clr && /^(Restricted|Blocked)$/.test(text));
  if (level === "hot" || red) return "bg-pastel-red-fill text-pastel-red-ink";
  if (level === "warm") return "bg-pastel-amber-fill text-pastel-amber-ink";
  if ((prop && text.endsWith("OW")) || (clr && /^(Cleared|Approved)$/.test(text)))
    return "bg-pastel-green-fill text-pastel-green-ink";
  return prop && text === "MW" ? "bg-pastel-blue-fill text-pastel-blue-ink" : "";
}
export function screenerCell(
  row: QueryRow,
  col: ScreenerColumn,
  pk: string | null,
  bands?: CreditBands,
) {
  const raw = readScreenerField(row, col.field, pk);
  if (raw == null || raw === "") return { text: "–", computed: false, mark: null, shade: "" };
  const sRaw = String(raw).trim();
  const sci = SCI.test(sRaw) ? decOf(sRaw) : null;
  const num = sci ? decimalText(sci.n, sci.places) : sRaw;
  const cell = col.field.startsWith("cp1.ratio.") ? ratioCell(row, col.field, pk) : undefined;
  const u = screenerUnit(row, col, pk);
  // Percentage points keep the one-decimal grid precision of a percentage, under their own unit.
  const shown = u === "pp" ? displayNumber(num, "%", "grid").replace("%", " pp") : undefined;
  const text = serviceText(
    shown ?? (col.align === "right" ? displayNumber(num, u, "grid") : sRaw || "–"),
  );
  const tk = TEMP[col.id];
  const okT = tk && text !== "–" && u?.toLowerCase() === (tk === "covenantHeadroom" ? "pp" : "x");
  const mark = okT ? temperatureMark(tk, num, bands) : null;
  return {
    text,
    computed: text !== "–" && cell?.origin === "computed",
    mark,
    shade: shadeOf(col.id, row.status, text, mark?.level),
    ratioCell: cell,
  };
}
export function screenerSeries(row: QueryRow, col: ScreenerColumn): (number | null)[] {
  if (!col.field.startsWith("cp1.ratio.")) return [];
  const k = col.field.slice(10);
  const src = row.cp1?.series ?? row.series;
  const pts = [k, ...(ALIAS[k] ?? [])].map((n) => src?.[n]).find(Boolean) ?? [];
  return pts.map((pt) => {
    const n = pt.value != null && pt.value !== "" ? Number(pt.value) : NaN;
    return Number.isFinite(n) ? n : null;
  });
}
function rowComparator(col: ScreenerColumn, dir: SortDirection, pk: string | null) {
  if (col.id === "rv.Maturity" || col.id === "maturity") {
    const maturity = (row: QueryRow) =>
      (typeof row.maturity === "object" && row.maturity?.value) ||
      readScreenerField(row, col.field, pk);
    return (a: QueryRow, b: QueryRow) => compareIsoMaturity(maturity(a), maturity(b), dir);
  }
  const fn =
    col.id === "run.asOf"
      ? compareIsoMaturity
      : col.align === "right" || NUMERIC.test(col.field)
        ? compareNumericBottomNull
        : compareTextBottomNull;
  return (a: QueryRow, b: QueryRow) =>
    col.id === "rating.rank"
      ? compareRatingRank(a.ratingRank ?? a.composite, b.ratingRank ?? b.composite, dir)
      : fn(readScreenerField(a, col.field, pk), readScreenerField(b, col.field, pk), dir);
}
export function sortScreenerRows(rows: readonly QueryRow[], sort: SortSpec[], pk: string | null) {
  const comparators = sort.map(({ field, dir }) =>
    rowComparator(BY_ID.get(field) ?? colDef(field), dir, pk),
  );
  return [...rows].sort((a, b) => {
    for (const compare of comparators) {
      const order = compare(a, b);
      if (order) return order;
    }
    return (a.issuerKey ?? a.key).localeCompare(b.issuerKey ?? b.key) || a.key.localeCompare(b.key);
  });
}
