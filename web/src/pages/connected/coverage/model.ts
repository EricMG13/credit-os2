import { compareDecimal, decimalText, readDecimal, tenTo } from "@/utils/decimalText";
import { creditTemperature, type CreditBands } from "@/utils/creditColour";
import { displayNumber, fractionUnit } from "@/utils/displayNumber";
import { moneyCode } from "@/utils/moneyNotation";
import { periodLabel } from "@/utils/periodLabel";
import { COVERAGE_COLUMNS, DEFAULT_COLUMN_KEYS } from "../coverageBento/columnChooser";
import { moduleName } from "../api";
import { sectorStated } from "../sectorStated";
import {
  factsOf,
  latestRun,
  type Coverage,
  type Field,
  type Fact,
  type Issuer,
} from "../coverageData";
import { DIRECTION_RULES } from "../directionRule";
import { changeText, tone } from "../signal";
import {
  compare,
  dec,
  sum,
  marketGroup,
  marketTooltip,
  statesCurrency,
  type Dec,
  type MarketPoint,
} from "./coverageMath";
import { commonest, groupStats, type GroupEntry, type GroupStats } from "./cohort";
import { changeTrend as trendOf, type Trend } from "./direction";
import { deskState, rvCellOf, RV_UNITS, sectorOf } from "./rvReply";

/** The reply's own parts, read off `Coverage` (coverageData.ts holds them unexported). */
export type Market = NonNullable<Coverage["market"]>;
export type MarketInstrument = Market["instruments"][number];
export type MarketValue = MarketInstrument["dm"];
export type IssuerRating = Market["issuers"][string];
export type PeriodGroups = NonNullable<Coverage["periodGroups"]>;
export type PeriodGroup = PeriodGroups["groups"][number];
export type Peers = NonNullable<Coverage["peers"]>;
type PeerEntry = Peers[string][string]["peers"][number];
type TypedState = NonNullable<Issuer["typed"]>[string];
export type Reply = Coverage & {
  /** Set when the desk cannot give market data; readers see only this text. */
  marketError?: string | null;
};
/** Seniority as the market groups it (`seniorityGroup`), else as written. */
const seniorityOf = (item: MarketInstrument & { seniorityGroup?: string }) =>
  item.seniorityGroup ?? item.seniority;

const DATA_GROUP = "Coverage data";
export const F_NET = "cp-1/coverage-data/net-leverage";
export const F_GROSS = "cp-1/coverage-data/gross-leverage";
export const F_SECURED = "cp-1/coverage-data/secured-leverage";
export const F_COVER = "cp-1/coverage-data/interest-cover";
const F_CASH = "cp-1/coverage-data/cash";
const F_UNDRAWN = "cp-1/coverage-data/undrawn-committed-facilities";
export const LIQUIDITY = "liquidity";

export type Row = {
  issuer: Issuer;
  member: PeriodGroup["members"][number];
  /** The newest run's facts that joined this period group, by field id. */
  facts: ReadonlyMap<string, readonly Fact[]>;
};

/** The period group a reader is looking at, or null when the reply holds none. */
export function groupOf(groups: PeriodGroups | undefined, id: string | null): PeriodGroup | null {
  const list = groups?.groups ?? [];
  return (
    list.find((item) => item.id === id) ?? list.find((item) => item.id === groups?.opens) ?? null
  );
}

/** One row per issuer of the group; an issuer outside it has no row and is not mentioned. */
export function rowsOf(data: Coverage, group: PeriodGroup): Row[] {
  const byKey = new Map(data.issuers.map((issuer) => [issuer.key, issuer]));
  const seen = new Set<string>();
  const rows: Row[] = [];
  for (const member of group.members) {
    const issuer = byKey.get(member.issuer);
    if (!issuer || seen.has(issuer.key)) continue;
    seen.add(issuer.key);
    const run = latestRun(issuer);
    const facts = new Map<string, Fact[]>();
    for (const fact of run ? factsOf(data, run.key) : []) {
      if (fact.group !== group.id) continue;
      facts.set(fact.field, [...(facts.get(fact.field) ?? []), fact]);
    }
    rows.push({ issuer, member, facts });
  }
  return rows;
}

export type Figure = { fact: Fact; value: Dec | null; unit: string; heading: string };

/** The one fact a row holds for a field in the group; two facts (or none) give no cell. */
export function cellOf(row: Row, field: string, label: string): Figure | null {
  const found = row.facts.get(field) ?? [];
  const fact = found.length === 1 ? found[0] : undefined;
  if (!fact) return null;
  const value = fact.gap || fact.at === null ? null : dec(fact.text);
  return { fact, value, unit: fact.unit ?? "", heading: fact.heading ?? label };
}

/** The numeric Coverage data fields (typed), in the reply's order. */
export function dataFields(data: Coverage): Field[] {
  return data.fields.filter((item) => item.group === DATA_GROUP && item.series !== "row");
}

const RANK = ["1l", "2l", "secured", "unsecured"];
const seniorityRank = (text: string) => {
  const at = RANK.indexOf(text.trim().toLowerCase());
  return at < 0 ? RANK.length : at;
};

export function instrumentsOf(market: Market | null | undefined, issuer: string) {
  return (market?.instruments ?? []).filter((item) => item.issuer === issuer);
}

const sizeOf = (item: MarketInstrument): Dec | null =>
  item.size.missing || item.size.text === undefined ? null : dec(item.size.text);

/**
 * More senior first; the larger size next; the earlier book row last (3.11). The last step is the order the
 * caller passes (`instrumentsOf` keeps `market.instruments`' book order) and `Array.sort` is stable, so no
 * `line` is read: `line` is a number inside one tab, not an order across tabs.
 */
function bySenior(a: MarketInstrument, b: MarketInstrument) {
  const rank = seniorityRank(seniorityOf(a)) - seniorityRank(seniorityOf(b));
  if (rank !== 0) return rank;
  const [x, y] = [sizeOf(a), sizeOf(b)];
  if (x !== null && y !== null) {
    const bigger = compareDecimal(
      readDecimal(y) ?? { n: 0n, places: 0 },
      readDecimal(x) ?? { n: 0n, places: 0 },
    );
    if (bigger !== 0) return bigger;
  } else if (x !== null || y !== null) return x !== null ? -1 : 1;
  return 0;
}

export const TENOR_3Y = "3 to 5 years";

/**
 * R16-1: the issuer's "3Y" instrument: its most senior seniority (over every matched instrument),
 * then that seniority's instrument in the `3 to 5 years` bucket (larger size, then earlier row).
 * None, where the issuer has no such instrument.
 */
export function threeYear(instruments: readonly MarketInstrument[]): MarketInstrument | null {
  const top = [...instruments].sort(bySenior)[0];
  if (!top) return null;
  const same = instruments.filter(
    (item) =>
      seniorityRank(seniorityOf(item)) === seniorityRank(seniorityOf(top)) &&
      item.tenor === TENOR_3Y,
  );
  return same.sort(bySenior)[0] ?? null;
}

/** 3.10 point 3 (proposed, O-19): the reason a 3Y DM with no stated currency carries no mark. */
export const NO_CURRENCY =
  "The RV book states no currency for this instrument, so it joins no market group.";

/**
 * R16-35, R16-40: why a 3Y DM carries no mark against a market group, in the words the grid's cell and the panel
 * share. `own` is every instrument the issuer holds, `held` its 3Y instrument, `place` its position over the group
 * (null where there is none to draw). Null where a mark is drawn, so nothing is explained that is not missing.
 */
function dmReason(
  own: readonly MarketInstrument[],
  held: MarketInstrument | null,
  place: { text: string } | null,
): string | null {
  if (!held) {
    const top = [...own].sort(bySenior)[0];
    return top && own.some((item) => item.tenor === TENOR_3Y)
      ? `No 3–5 year instrument at its most senior seniority (${seniorityOf(top)}).`
      : "No 3–5 year instrument for this issuer.";
  }
  if (marketText(held.dm, "dm") === null) return "The RV book gives no DM for this instrument.";
  if (!statesCurrency(held.currency)) return NO_CURRENCY;
  return place ? null : "No market group of three to compare with.";
}

function noMarketRead(data: Reply): string | null {
  if (data.marketError) return data.marketError;
  if (!data.market) return "The RV book is not set up.";
  if (data.market.readAt === null) return "The RV book has not been read.";
  return null;
}

/** R16-38: the issuer's 3Y DM mark over every matched instrument in the reply (spec §6.5), never the rows, filters or search shown. R16-41: no reason is claimed where no market was read. */
export function dmMark(data: Reply, issuer: string) {
  const unread = noMarketRead(data);
  if (unread !== null || !data.market) return { held: null, place: null, why: unread };
  const own = instrumentsOf(data.market, issuer);
  const held = threeYear(own);
  const place = held ? marketPosition(data.market.instruments, held, "dm") : null;
  return { held, place, why: dmReason(own, held, place) };
}

export type Measure = "dm" | "spread" | "yield";
export const MEASURES: readonly { id: Measure; label: string }[] = [
  { id: "dm", label: "3Y DM" },
  { id: "spread", label: "3Y spread" },
  { id: "yield", label: "3Y yield" },
];

/** Whether any instrument of the RV book carries a 3Y spread; the book writes none today (C-S4-T5b-L3). */
export const rvBookHasSpread = (market: Market | null | undefined): boolean =>
  (market?.instruments ?? []).some((item) => marketText(item.spread, "spread") !== null);

/**
 * A market value as exact decimal text; null if missing or not a plain figure. One trailing percent
 * sign is accepted for yield only (R15-17): a DM or spread written with `%` is not read as bps.
 */
export function marketText(value: MarketValue, measure?: Measure): Dec | null {
  if (value.missing || value.text === undefined) return null;
  const text = value.text.trim();
  return dec(measure === "yield" && text.endsWith("%") ? text.slice(0, -1) : text);
}

export const marketUnit = (measure: Measure): "bps" | "%" => (measure === "yield" ? "%" : "bps");

/** A market value drawn under the display rules: `140bps`, `5.4%`; `–` where the file gave none. */
function marketDrawn(value: MarketValue, measure?: Measure): string {
  const text = marketText(value, measure);
  return text === null ? "–" : displayNumber(text, value.unit ?? "", "grid");
}

/** Issuer, tab and line together: `line` alone repeats across tabs (3.11). */
const pointKey = (item: MarketInstrument) => `${item.issuer}#${item.tab}#${String(item.line)}`;

/** The instrument's distance from its market group's median over the given instruments. */
function marketPosition(
  instruments: readonly MarketInstrument[],
  target: MarketInstrument,
  measure: Measure,
): { text: string; sign: -1 | 0 | 1 } | null {
  if (target.tenor === null) return null;
  const point = (item: MarketInstrument): MarketPoint => ({
    key: pointKey(item),
    seniority: seniorityOf(item),
    tenor: item.tenor ?? "",
    bucket: item.compositeBucket,
    currency: item.currency,
    measure,
    value: marketText(item[measure], measure),
  });
  const group = marketGroup(instruments.map(point), point(target), marketUnit(measure));
  const member = group?.members.find((item) => item.key === point(target).key);
  if (!group || !member) return null;
  const text = marketTooltip(
    member.distance,
    group.count,
    seniorityOf(target),
    target.tenor,
    target.compositeBucket,
    marketUnit(measure),
  );
  return { text, sign: member.distance.startsWith("-") ? -1 : member.distance === "0" ? 0 : 1 };
}

const AGENCY = {
  moodys: /^moody/i,
  sp: /^(?:s&p|sp|standard)/i,
  fitch: /^fitch/i,
} as const;
export type RatingBasis = "composite" | keyof typeof AGENCY;

export const ratingOf = (data: Reply, issuer: string): IssuerRating | undefined =>
  data.market?.issuers[issuer];

/** The market file's `entered at run start` label for a rating the run's context supplied (R15-6). */
export const RUN_START = "entered at run start";

/** One agency's rating as written: the symbol, its watch mark (R15-27) kept apart, and its date as written. */
export type AgencyRating = {
  agency: string;
  symbol: string;
  watch: string | null;
  date: string | null;
};

/** The symbol of a rating as written: the watch mark, which `watch` records separately, removed. */
function agencyRating(item: IssuerRating["agencies"][number]): AgencyRating {
  const written = item.rating.trim();
  const watch = item.watch ?? null;
  const symbol =
    watch !== null && written.endsWith(watch) ? written.slice(0, -watch.length).trim() : written;
  return { agency: item.agency, symbol, watch, date: item.date };
}

/** Every agency rating the issuer holds, as written, in the reply's order. */
export const agenciesOf = (rating: IssuerRating | undefined): AgencyRating[] =>
  (rating?.agencies ?? []).map(agencyRating);

/** The rating one agency wrote, or null. */
export function agencyOf(
  rating: IssuerRating | undefined,
  basis: keyof typeof AGENCY,
): AgencyRating | null {
  return agenciesOf(rating).find((item) => AGENCY[basis].test(item.agency)) ?? null;
}

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

/** A date drawn as `30 Sep 2024` where it is written as `2024-09-30`; any other writing stays as written. */
export function dateText(written: string): string {
  const iso = /^(\d{4})-(\d{2})-(\d{2})$/.exec(written.trim());
  const month = iso ? Number(iso[2]) : 0;
  const day = iso ? Number(iso[3]) : 0;
  return iso && month >= 1 && month <= 12 && day >= 1 && day <= 31
    ? `${String(day)} ${MONTHS[month - 1] ?? ""} ${iso[1] ?? ""}`
    : written.trim();
}

/** The rating as one agency wrote it, or null; for `composite` the computed composite (`NR` if none). */
function ratingValue(rating: IssuerRating | undefined, basis: RatingBasis): string | null {
  if (basis === "composite") return rating?.composite ?? "NR";
  const found = agencyOf(rating, basis);
  if (!found) return null;
  return found.watch === null ? found.symbol : `${found.symbol} ${found.watch}`;
}

/** The S&P / Fitch scale, strongest first (the service's `COMBINED_SCALE`): a composite's place on it. */
const RATING_SCALE = [
  ...["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-"],
  ...["B+", "B", "B-", "CCC+", "CCC", "CCC-", "CC", "C", "SD", "D"],
] as const;

/** The five composite buckets (A-6), as the reply writes them. */
export const BUCKETS: readonly string[] = ["BBB and above", "BB", "B", "CCC and below", "NR"];

/** What a rating filter compares: the composite's bucket, or one agency's rating without its watch mark (`NR` if none). */
export function ratingFilterValue(rating: IssuerRating | undefined, basis: RatingBasis): string {
  return basis === "composite"
    ? (rating?.bucket ?? "NR")
    : (agencyOf(rating, basis)?.symbol ?? "NR");
}

export type Column = {
  id: string;
  label: string;
  numeric: boolean;
  /** The Coverage data field a column reads, if any. */
  field?: string;
  fieldLabel?: string;
  measure?: Measure;
  delta?: string;
  agency?: keyof typeof AGENCY;
  /** The RV book's canonical heading, for an `rv:` column that reads one cell of the 3Y instrument's row. */
  rv?: string;
};

/** The fifteen default columns (3.5); the catalogue in `columnChooser.ts` owns the list. */
export const DEFAULT_COLUMNS: readonly string[] = DEFAULT_COLUMN_KEYS;

/** A name compared for a clash: lower case, "Int" written out. */
const bareName = (text: string) => text.trim().toLowerCase().replace(/^int /, "interest ");

/**
 * What a reader is shown for each Coverage data field: its label, with the module's name added where
 * two fields share one label (L8), so a reported and a stressed figure are told apart, and where the
 * label is a fixed column's name (the computed Liquidity, CP-1's Int cover), so the chooser never lists
 * two columns by one name (E-CV-08). A field's own catalogue heading is not a clash.
 */
export function fieldNames(data: Coverage): ReadonlyMap<string, string> {
  const fields = dataFields(data);
  const headings = COVERAGE_COLUMNS.filter((item) => !item.key.startsWith("delta:")).map((item) =>
    bareName(item.header.replace(/\(.*\)/, "")),
  );
  const own = new Set(COVERAGE_COLUMNS.map((item) => item.key));
  const shared = new Set(
    fields.map((item) => item.label).filter((label, at, all) => all.indexOf(label) !== at),
  );
  const named = (item: Field) =>
    shared.has(item.label) ||
    (!own.has(`fact:${item.id}`) && headings.includes(bareName(item.label)));
  return new Map(
    fields.map((item) => [
      item.id,
      named(item) ? `${item.label} (${moduleName(item.module)})` : item.label,
    ]),
  );
}

/** The RV book's canonical heading each `rv:` column reads (3.5; the headings of fact 26). */
const RV_HEADING: Readonly<Record<string, string>> = {
  "rv:rating": "Rating",
  "rv:delta-1m": "Δ1M",
  "rv:margin": "Margin",
  "rv:maturity": "Maturity",
  "rv:bid": "Bid",
  "rv:ask": "Ask",
  "rv:delta-1d": "Δ1D",
  "rv:delta-1w": "Δ1W",
  "rv:delta-3m": "Δ3M",
  "rv:delta-6m": "Δ6M",
  "rv:delta-1yr": "Δ1YR",
  "rv:delta-ytd": "ΔYTD",
  "rv:loan-type": "Loan Type",
  "rv:ranking": "Ranking",
  "rv:public-private": "Public/Private",
};
/** The sector columns: one `sectorOf` fact each, not a cell of the instrument's row. */
const SECTOR_IDS: readonly string[] = ["rv:bics", "rv:l3", "rv:sub-group"];

const isDataColumn = (id: string) => id.startsWith("fact:") || id.startsWith("delta:");

const AGENCY_IDS: Readonly<Record<string, keyof typeof AGENCY>> = {
  "agency:moodys": "moodys",
  "agency:sp": "sp",
  "agency:fitch": "fitch",
};

/** A fixed column of the catalogue, with what `shownIn` reads for it. */
function fixedColumn(item: (typeof COVERAGE_COLUMNS)[number]): Column {
  const { key: id, header: label, numeric } = item;
  const measure = MEASURES.find((found) => `mkt:${found.id}` === id)?.id;
  const agency = id.startsWith("agency:") ? AGENCY_IDS[id] : undefined;
  return {
    id,
    label,
    numeric,
    ...(measure ? { measure } : {}),
    ...(agency ? { agency } : {}),
    ...(Object.hasOwn(RV_HEADING, id) ? { rv: RV_HEADING[id] } : {}),
  };
}
/** Every column the chooser offers: the fixed ones, then one fact and one change per Coverage data field, then News. */
export function allColumns(data: Coverage): Column[] {
  const fields = dataFields(data);
  const names = fieldNames(data);
  const nameOf = (id: string, fallback: string) => names.get(id) ?? fallback;
  const fixed = COVERAGE_COLUMNS.filter((item) => !isDataColumn(item.key) && item.key !== "news");
  const news = COVERAGE_COLUMNS.filter((item) => item.key === "news");
  return [
    ...fixed.map(fixedColumn),
    ...fields.map((item): Column => ({
      id: `fact:${item.id}`,
      label: nameOf(item.id, item.label),
      numeric: item.kind === "number",
      field: item.id,
      fieldLabel: item.label,
    })),
    ...fields
      .filter((item) => item.kind === "number")
      .map((item): Column => ({
        id: `delta:${item.id}`,
        label: `Δ ${nameOf(item.id, item.label)} YoY`,
        numeric: true,
        delta: item.id,
        fieldLabel: item.label,
      })),
    ...news.map(fixedColumn),
  ];
}

/** The heading a column is drawn under: the catalogue's where it lists the column, else the column's own. */
export const columnLabel = (column: Column) =>
  COVERAGE_COLUMNS.find((item) => item.key === column.id)?.header ?? column.label;

const METRIC = {
  "net leverage": "netLeverage",
  "gross leverage": "grossLeverage",
  "interest cover": "interestCover",
  "FCF / debt": "fcfDebt",
} as const;
type Metric = (typeof METRIC)[keyof typeof METRIC];

/**
 * Each band's reply key, direction, unit and default bounds (warm, hot), as G-3 and the kit's defaults
 * write them. The admin's pair replaces both bounds or neither (R16-45.3); this table is the one
 * source of the bounds the level is judged by and the band text drawn.
 */
const BAND: Readonly<
  Record<
    Metric,
    { key: string; risk: "higher" | "lower"; unit: "x" | "%"; warm: number; hot: number }
  >
> = {
  netLeverage: { key: "leverage", risk: "higher", unit: "x", warm: 5.5, hot: 7 },
  grossLeverage: { key: "leverage", risk: "higher", unit: "x", warm: 5.5, hot: 7 },
  interestCover: { key: "cover", risk: "lower", unit: "x", warm: 2.5, hot: 2 },
  fcfDebt: { key: "fcf_debt", risk: "lower", unit: "%", warm: 5, hot: 0 },
};

/** The bounds a metric is judged by: the admin's pair where the reply sends both values, else the defaults. */
function boundsOf(
  metric: Metric,
  market: Market | null | undefined,
): { warm: number; hot: number } {
  const { key, warm, hot } = BAND[metric];
  const bands = market?.bands;
  const [sentWarm, sentHot] = bands && Object.hasOwn(bands, key) ? (bands[key] ?? []) : [];
  return sentWarm === undefined || sentHot === undefined
    ? { warm, hot }
    : { warm: sentWarm, hot: sentHot };
}

/** The bands as `creditTemperature` reads them: every metric, from `boundsOf`. */
function creditBands(market: Market | null | undefined): CreditBands {
  const pair = (metric: Metric) => {
    const { warm, hot } = boundsOf(metric, market);
    return { risk: BAND[metric].risk, warm: String(warm), hot: String(hot) };
  };
  return {
    grossLeverage: pair("grossLeverage"),
    netLeverage: pair("netLeverage"),
    interestCover: pair("interestCover"),
    fcfDebt: pair("fcfDebt"),
  };
}

/** A bound as G-3 writes it: at least one decimal ("7.0", "5.5"), more where the bound has more. */
function bound(value: number, unit: "x" | "%"): string {
  const written = String(value);
  const read = readDecimal(written);
  return `${read && read.places === 0 ? `${written}.0` : written}${unit}`;
}

const isMetricLabel = (label: string): label is keyof typeof METRIC => Object.hasOwn(METRIC, label);

/**
 * G-3's two band phrases for a credit field, as they read for the market's bounds: `warm` "5.5x–7.0x",
 * `hot` "7.0x and above" (leverage) or "below 2.0x" (cover, FCF / debt). Null for any other field.
 */
export function bandPhrases(
  fieldLabel: string,
  market: Market | null | undefined,
): { warm: string; hot: string } | null {
  if (!isMetricLabel(fieldLabel)) return null;
  const metric = METRIC[fieldLabel];
  const { risk, unit } = BAND[metric];
  const { warm, hot } = boundsOf(metric, market);
  return risk === "higher"
    ? { warm: `${bound(warm, unit)}–${bound(hot, unit)}`, hot: `${bound(hot, unit)} and above` }
    : { warm: `${bound(hot, unit)}–${bound(warm, unit)}`, hot: `below ${bound(hot, unit)}` };
}

/**
 * The band a credit figure is in, as G-3 words it ("5.5x–7.0x warm band", "below 2.0x: hot band"), judged
 * by the unrounded written figure; null outside a band, in another unit than the band's, or with no figure.
 */
export function temperatureOf(
  cell: Figure | null,
  fieldLabel: string,
  market: Market | null | undefined,
): { level: "warm" | "hot"; band: string } | null {
  if (!cell || cell.value === null || !isMetricLabel(fieldLabel)) return null;
  const metric = METRIC[fieldLabel];
  const unit = cell.unit.trim().toLowerCase();
  let value: string = cell.value;
  if (metric === "fcfDebt") {
    const read = readDecimal(value);
    if (!read) return null;
    if (unit === "fraction") value = decimalText(read.n, read.places - 2);
    else if (unit !== "%") return null;
  } else if (unit !== "x") return null;
  const level = creditTemperature(metric, value, creditBands(market));
  const phrases = bandPhrases(fieldLabel, market);
  if (level === "none" || !phrases) return null;
  return level === "warm"
    ? { level, band: `${phrases.warm} warm band` }
    : { level, band: `${phrases.hot}: hot band` };
}

/** What a column draws for a row, and the value it sorts and takes statistics on. */
export type Shown = {
  text: string;
  value: Dec | null;
  cell?: Figure | null;
  unit?: string;
  computedFrom?: string;
  /** What a column sorts on where that is not `value` read as a decimal: a money Δ is its exact growth. */
  rank?: Rank;
  /** The change a Δ column draws, read once. */
  delta?: Delta;
  /** Why the cell is a dash, where it is one and a reason is owed; `trace` where the book's own gap has its source control. */
  why?: { text: string; trace: boolean };
  /** A grid row's stale mark: the row's sector is from a tab the desk kept (3.4, C3-Q6). Never set under a stale file. */
  stale?: boolean;
};

/** The reason a book cell the desk reads as missing carries (3.5, L3: proposed). */
export const NOT_SUPPLIED = "Not supplied in the RV book.";

/** An exact fraction `n / d` with `d` positive: a figure to order by. */
type Rank = { n: bigint; d: bigint };
const rankOf = (value: { n: bigint; places: number }): Rank => ({
  n: value.n,
  d: tenTo(value.places),
});
const compareRank = (a: Rank, b: Rank): number => {
  const [x, y] = [a.n * b.d, b.n * a.d];
  return x < y ? -1 : x > y ? 1 : 0;
};

/** A dash with its reason, for a sector part the desk does not give (3.5; C-D3-3: a gap states its reason). */
const noSector = (text: string): Shown => ({ text: "–", value: null, why: { text, trace: false } });

/** L1/L2, L3 and Sub-Group: each one fact of `sectorOf` (3.5, PC-Q17). */
function sectorShown(data: Reply, row: Row, id: string): Shown {
  const view = sectorOf(data, row.issuer);
  if (view.kind === "not known") {
    return id === "rv:bics"
      ? { text: "Sector not known", value: null }
      : noSector("Sector not known.");
  }
  const desk = deskState(data);
  // A stale file is marked on the strip, never beside a value; a kept tab is marked on its rows (C3-Q6).
  const stale = view.stale && !(desk.kind === "read" && desk.stale);
  if (id === "rv:bics") {
    const text =
      view.kind === "unclassified" ? "Unclassified" : view.l2 ? `${view.l1} · ${view.l2}` : view.l1;
    return { text, value: null, stale };
  }
  if (id === "rv:l3") {
    if (view.l3 === null)
      return noSector(
        view.kind === "unclassified" && !view.held
          ? "The run states no sector."
          : "The RV book gives no L3 for this issuer.",
      );
    return {
      text:
        view.kind === "unclassified" && view.l3From === "run" ? `Run sector: ${view.l3}` : view.l3,
      value: null,
    };
  }
  return view.kind === "known" && view.subGroup !== null
    ? { text: view.subGroup, value: null }
    : noSector("The RV book gives no Sub-Group for this issuer.");
}

/** One cell of the 3Y instrument's RV-book row, by the token rules of 3.5. */
function rvShown(data: Reply, instrument: MarketInstrument, heading: string): Shown {
  const found = rvCellOf(data, instrument, heading);
  if (!found || "missing" in found.value)
    return { text: "–", value: null, why: { text: NOT_SUPPLIED, trace: true } };
  const { text, kind } = found.value;
  if (kind === "number")
    return { text: displayNumber(text, RV_UNITS[heading] ?? null, "grid"), value: dec(text) };
  return { text: kind === "date" ? dateText(text) : text, value: null };
}

export function shownIn(data: Reply, row: Row, column: Column): Shown {
  const key = row.issuer.key;
  const rating = ratingOf(data, key);
  switch (column.id) {
    case "issuer":
      return { text: row.issuer.name, value: null };
    case "sector":
      return { text: row.issuer.sector ?? "–", value: null };
    case "rating":
      return { text: ratingValue(rating, "composite") ?? "NR", value: null };
    case LIQUIDITY: {
      const found = liquidityOf(row);
      if (!found) return { text: "–", value: null };
      const draw = (item: Figure) => displayNumber(item.value ?? "", item.unit, "grid");
      return {
        text: displayNumber(found.value, found.unit, "grid"),
        value: found.value,
        unit: found.unit,
        computedFrom: `cash ${draw(found.cash)} + undrawn committed facilities ${draw(found.undrawn)}, computed`,
      };
    }
    case "news": {
      const entry = data.news && Object.hasOwn(data.news, key) ? data.news[key] : undefined;
      return entry
        ? { text: String(entry.count7d), value: String(entry.count7d) }
        : { text: "–", value: null };
    }
    default:
  }
  if (column.agency) return { text: ratingValue(rating, column.agency) ?? "–", value: null };
  if (SECTOR_IDS.includes(column.id)) return sectorShown(data, row, column.id);
  if (column.id.startsWith("mkt:") || column.rv !== undefined) {
    const instrument = threeYear(instrumentsOf(data.market, key));
    if (!instrument) {
      const text = dmMark(data, key).why;
      return { text: "–", value: null, ...(text === null ? {} : { why: { text, trace: false } }) };
    }
    if (column.rv !== undefined) return rvShown(data, instrument, column.rv);
    const part = column.id.slice(4);
    if (column.measure) {
      return {
        text: marketDrawn(instrument[column.measure], column.measure),
        value: marketText(instrument[column.measure], column.measure),
      };
    }
    if (part === "price")
      return { text: marketDrawn(instrument.price), value: marketText(instrument.price) };
    // R16-10 / B4: a size is an amount in the instrument's currency; the cell names it, the sort keeps one currency together.
    const { size, currency } = instrument;
    const value = marketText(size);
    const drawn = marketDrawn(size);
    return {
      text:
        value !== null && !size.unit && statesCurrency(currency) ? `${drawn} ${currency}` : drawn,
      value,
      unit: statesCurrency(currency) ? currency : "",
    };
  }
  if (column.field) {
    const cell = cellOf(row, column.field, column.fieldLabel ?? "");
    if (!cell) return { text: "–", value: null, cell };
    if (column.numeric) {
      return {
        text: cell.value === null ? "–" : displayNumber(cell.value, cell.unit, "grid"),
        value: cell.value,
        cell,
      };
    }
    return { text: cell.fact.gap ? "–" : cell.fact.text, value: null, cell };
  }
  if (column.delta) {
    const found = deltaOf(row, data, column.delta, column.fieldLabel ?? "", "YoY");
    if (!found) return { text: "–", value: null };
    return {
      text: found.text,
      value: found.change,
      unit: found.unit,
      rank: found.rank,
      computedFrom: found.computedFrom,
      delta: found,
    };
  }
  return { text: "–", value: null };
}

type Liquidity = { value: Dec; unit: string; cash: Figure; undrawn: Figure };

/**
 * R16-4: liquidity is CP-1 cash plus undrawn committed facilities for the group's period, summed
 * exactly (coverage-analytics rule 4); null where either is missing or the two units differ.
 */
function liquidityOf(row: Row): Liquidity | null {
  const cash = cellOf(row, F_CASH, "cash");
  const undrawn = cellOf(row, F_UNDRAWN, "undrawn committed facilities");
  if (!cash || !undrawn || cash.value === null || undrawn.value === null) return null;
  if (cash.unit !== undrawn.unit) return null;
  const total = sum([cash.value, undrawn.value]);
  return total === null ? null : { value: total, unit: cash.unit, cash, undrawn };
}

export type Delta = {
  text: string;
  change: Dec;
  /** The sign of `change`, read once from the decimal the cell is drawn from. */
  sign: -1 | 0 | 1;
  trend: Trend;
  prior: Fact;
  /** The latest figure the change is from, as written. */
  current: Dec;
  /** The earlier figure the change is from, read (a written leading "+" dropped), as `tone()` reads endpoints. */
  before: Dec;
  unit: string;
  /** The figure the cell draws, exact: a money measure's growth, any other measure's change (R16-15). */
  rank: Rank;
  /** The two figures the change was computed from, drawn as the page draws figures (R16-16). */
  computedFrom: string;
};

type Earlier = { prior: Fact; period: string; before: Dec; found: Trend };

/**
 * The one earlier figure a field is changed from over a span, with its trend word, whether or not the
 * change can be worded (a money change over a non-positive base has no growth text). Null where there is
 * none, or the period is stated twice (rule 2).
 */
function onlyEarlier(
  row: Row,
  data: Coverage,
  field: string,
  fieldLabel: string,
  span: "YoY" | "QoQ",
): {
  now: NonNullable<ReturnType<typeof cellOf>>;
  value: Dec;
  period: string;
  only: Earlier;
} | null {
  const now = cellOf(row, field, fieldLabel);
  const run = latestRun(row.issuer);
  if (!now || now.value === null || !run || now.fact.period === null) return null;
  const earlier: Earlier[] = [];
  // Every figure the issuer holds for the field (the reply carries each issuer's newest run only), so
  // two for one period are seen as the duplicate they are (R17-28), as the service reads them.
  for (const prior of data.facts.filter(
    (item) => item.issuer === row.issuer.key && item.field === field,
  )) {
    if (prior.gap || prior.at === null || prior.period === null) continue;
    if ((prior.unit ?? "") !== now.unit) continue;
    const before = dec(prior.text);
    if (before === null) continue;
    const found = trendOf(
      field,
      { value: now.value, period: now.fact.period },
      { value: before, period: prior.period },
    );
    if (found?.apart === (span === "YoY" ? "year" : "quarter"))
      earlier.push({ prior, period: prior.period, before, found });
  }
  const [only] = earlier;
  return earlier.length === 1 && only
    ? { now, value: now.value, period: now.fact.period, only }
    : null;
}

/** Whether the field's one earlier figure over the span has this trend word, as the saved screen decides it. */
function hasTrendWord(
  row: Row,
  data: Coverage,
  field: string,
  fieldLabel: string,
  span: "YoY" | "QoQ",
  word: string,
): boolean {
  return onlyEarlier(row, data, field, fieldLabel, span)?.only.found.word === word;
}

/**
 * One field in the group against the same field a year (`YoY`) or a quarter (`QoQ`) earlier, decided
 * from the written period labels; the direction table words it. Null where no such earlier figure.
 */
export function deltaOf(
  row: Row,
  data: Coverage,
  field: string,
  fieldLabel: string,
  span: "YoY" | "QoQ",
): Delta | null {
  const held = onlyEarlier(row, data, field, fieldLabel, span);
  if (!held) return null;
  const { now, value, period, only } = held;
  const text = changeText(only.found.change, now.unit, {
    priorPeriod: only.period,
    currentPeriod: period,
    priorValue: only.before,
    context: "inline",
  });
  const change = readDecimal(only.found.change);
  const base = readDecimal(only.before);
  if (text === null || !change || !base) return null;
  // Growth is the change over the stated prior, as `changeText` draws it for money; its base is positive, as drawn.
  const rank: Rank = moneyCode(now.unit)
    ? { n: change.n * tenTo(base.places), d: base.n * tenTo(change.places) }
    : rankOf(change);
  const [shownNow, shownPrior] = [
    displayNumber(value, now.unit, "grid"),
    displayNumber(only.prior.text, now.unit, "grid"),
  ];
  return {
    text,
    change: only.found.change,
    sign: change.n > 0n ? 1 : change.n < 0n ? -1 : 0,
    trend: only.found,
    prior: only.prior,
    current: value,
    before: only.before,
    unit: now.unit,
    rank,
    computedFrom: `computed from ${periodLabel(period)} ${shownNow} and ${periodLabel(only.period)} ${shownPrior}`,
  };
}

/**
 * The `signal.ts` key of each Coverage field whose direction `tone()` knows (C-D5-1, C-D5-2), module and typed
 * ids alike, read from the one direction table (`directionRule.ts`); any other field has none and is grey.
 */
const TONE_KEY: Readonly<Record<string, string>> = Object.fromEntries(
  DIRECTION_RULES.flatMap((row) => row.fields.map((id) => [id, row.keys[0] ?? "none"])),
);

/** A Δ badge's tone for a field: `tone()` from `signal.ts` through the field's key, `none` (grey) where it has none. */
export function deltaTone(field: string, delta: Delta): ReturnType<typeof tone> {
  const key = Object.hasOwn(TONE_KEY, field) ? (TONE_KEY[field] ?? "none") : "none";
  return tone(key, delta.change, delta.current, delta.before);
}

type Range = { min: string; max: string; unit?: string };

export type Filters = {
  query: string;
  ratingBasis: RatingBasis;
  ratings: readonly string[];
  sectors: readonly string[];
  /** The RV book's L1 and L2 sector lists (3.7); a row is kept only when its `sectorOf` is in them. */
  sectorL1: readonly string[];
  sectorL2: readonly string[];
  tenors: readonly string[];
  /**
   * Keyed by `dm`, `spread`, `yield`, `liquidity` or a Coverage data field id; decimal text as typed.
   * `unit` is the unit the bounds are in (R16-10); without one, a figure in any unit (R17-27).
   */
  ranges: Readonly<Record<string, Range>>;
  trend: { field: string; span: "YoY" | "QoQ"; word: "better" | "worse" | "no change" } | null;
  pathways: readonly string[];
  states: readonly string[];
  news7d: boolean;
};

export const NO_FILTERS: Filters = {
  query: "",
  ratingBasis: "composite",
  ratings: [],
  sectors: [],
  sectorL1: [],
  sectorL2: [],
  tenors: [],
  ranges: {},
  trend: null,
  pathways: [],
  states: [],
  news7d: false,
};

/** The Library's report-state words a run carries (R17-18, D194), in the Library's `RUN_STATES` order. */
export const REPORT_STATES = ["Delivered", "Partial", "Unverified", "Test preview"] as const;

/** The pathways the rows' newest runs follow: the id a screen saves (R17-19) and the title drawn. */
export function pathwaysOf(rows: readonly Row[]): { id: string; title: string }[] {
  const found = new Map<string, string>();
  for (const { issuer } of rows) {
    const run = latestRun(issuer);
    if (run?.pathway) found.set(run.pathway, run.pathwayTitle ?? run.pathway);
  }
  return [...found]
    .map(([id, title]) => ({ id, title }))
    .sort((a, b) => a.title.localeCompare(b.title));
}

/** Why a typed bound cannot be applied, or null where it is empty or a plain number (L6). */
export const boundProblem = (text: string): "not a number" | null =>
  text.trim() === "" || dec(text.trim()) !== null ? null : "not a number";

const isMarketKey = (key: string): key is Measure =>
  key === "dm" || key === "spread" || key === "yield";

/**
 * Whether a figure is in a range. A bound the page cannot read admits nobody (it is said beside the
 * box, never dropped); no figure, or a figure in another unit than the range's own unit (when it has one, R17-27), is not in a range.
 */
function inRange(source: { value: Dec | null; unit: string }, range: Range | undefined): boolean {
  if (!range) return true;
  if (boundProblem(range.min) !== null || boundProblem(range.max) !== null) return false;
  const [min, max] = [dec(range.min.trim()), dec(range.max.trim())];
  if (min === null && max === null) return true;
  if (source.value === null || (range.unit !== undefined && source.unit !== range.unit))
    return false;
  const v = readDecimal(source.value);
  if (!v) return false;
  const [lo, hi] = [min === null ? null : readDecimal(min), max === null ? null : readDecimal(max)];
  return (!lo || compareDecimal(v, lo) >= 0) && (!hi || compareDecimal(v, hi) <= 0);
}

const rangeSource = (data: Reply, row: Row, key: string): { value: Dec | null; unit: string } => {
  if (isMarketKey(key)) {
    const held = threeYear(instrumentsOf(data.market, row.issuer.key));
    return { value: held ? marketText(held[key], key) : null, unit: marketUnit(key) };
  }
  if (key === LIQUIDITY) {
    const found = liquidityOf(row);
    return { value: found?.value ?? null, unit: found?.unit ?? "" };
  }
  const label = data.fields.find((item) => item.id === key)?.label ?? key;
  const cell = cellOf(row, key, label);
  return { value: cell?.value ?? null, unit: cell?.unit ?? "" };
};

/** The column a range key reads, for the group's statistics; null for a market measure. */
function rangeColumn(data: Coverage, key: string): Column | null {
  if (isMarketKey(key)) return null;
  return (
    allColumns(data).find((item) => item.id === (key === LIQUIDITY ? LIQUIDITY : `fact:${key}`)) ??
    null
  );
}

/** The unit a range key's figures are in across the group: the cohort's (rule 2); `bps` or `%` for a market measure. */
export function rangeUnit(data: Coverage, rows: readonly Row[], key: string): string {
  if (isMarketKey(key)) return marketUnit(key);
  const column = rangeColumn(data, key);
  return column ? (columnStats(rows, column)?.unit ?? "") : "";
}

/** A unit a saved range records: a money or percent unit, where mixing two would be a different scale. */
export const savedRangeUnit = (unit: string): string | undefined =>
  moneyCode(unit) !== undefined || fractionUnit(unit) || /^(?:%|percent|percentage)$/i.test(unit)
    ? unit
    : undefined;

/** An issuer's L1 and non-null L2 by `sectorOf`; "Sector not known" has neither, so no L1 or L2 list keeps it. */
export function sectorLevels(
  data: Reply,
  issuer: Issuer,
): { l1: string | null; l2: string | null } {
  const view = sectorOf(data, issuer);
  if (view.kind === "known") return { l1: view.l1, l2: view.l2 };
  return { l1: view.kind === "unclassified" ? "Unclassified" : null, l2: null };
}

const foldedHas = (list: readonly string[], value: string | null): boolean =>
  value !== null && list.some((item) => item.toLowerCase() === value.toLowerCase());

function inFilters(data: Reply, row: Row, filters: Filters): boolean {
  const { issuer } = row;
  const run = latestRun(issuer);
  const wanted = filters.query.trim().toLowerCase();
  if (wanted) {
    const texts = [issuer.name, issuer.sector ?? "", ...(issuer.aliases ?? [])];
    if (!texts.some((text) => text.toLowerCase().includes(wanted))) return false;
  }
  if (filters.ratings.length > 0) {
    const value = ratingFilterValue(ratingOf(data, issuer.key), filters.ratingBasis);
    if (!filters.ratings.includes(value)) return false;
  }
  if (filters.sectors.length > 0 && !foldedHas(filters.sectors, issuer.sector)) return false;
  if (filters.sectorL1.length > 0 || filters.sectorL2.length > 0) {
    const { l1, l2 } = sectorLevels(data, issuer);
    if (filters.sectorL1.length > 0 && !foldedHas(filters.sectorL1, l1)) return false;
    if (filters.sectorL2.length > 0 && !foldedHas(filters.sectorL2, l2)) return false;
  }
  if (filters.tenors.length > 0) {
    const held = instrumentsOf(data.market, issuer.key);
    if (!held.some((item) => item.tenor !== null && filters.tenors.includes(item.tenor)))
      return false;
  }
  for (const [key, range] of Object.entries(filters.ranges)) {
    if (!inRange(rangeSource(data, row, key), range)) return false;
  }
  if (filters.trend) {
    const { field, span, word } = filters.trend;
    const label = data.fields.find((item) => item.id === field)?.label ?? field;
    if (!hasTrendWord(row, data, field, label, span, word)) return false;
  }
  // R17-19: a pathway is its id; R17-18: a report state is the Library's word the server wrote on the run.
  if (filters.pathways.length > 0 && !filters.pathways.includes(run?.pathway ?? "")) return false;
  if (filters.states.length > 0 && !filters.states.includes(run?.state ?? "")) return false;
  // R16-29: with the news store unreadable the filter is not applied (the rail says so), not every issuer dropped.
  if (filters.news7d && !data.newsError) {
    const entry =
      data.news && Object.hasOwn(data.news, issuer.key) ? data.news[issuer.key] : undefined;
    if (!entry || entry.count7d < 1) return false;
  }
  return true;
}

/** The rows meeting every filter; a range with no unit reads a figure in any unit (R17-27). */
export function filterRows(data: Reply, rows: readonly Row[], filters: Filters): Row[] {
  return rows.filter((row) => inFilters(data, row, filters));
}

/** The group's statistics for a column, with the unit and heading its members share (rule 2). */
export type ColumnStats = GroupStats & { unit: string; heading: string };

/**
 * Statistics over one numeric column of the filtered group (rule 2): only the cohort's members count,
 * all in one unit and heading, which are named; fewer than three members give no `stats`.
 */
export function columnStats(rows: readonly Row[], column: Column): ColumnStats | null {
  let entries: GroupEntry[];
  if (column.id === LIQUIDITY) {
    entries = rows.map((row) => {
      const found = liquidityOf(row);
      return {
        issuer: row.issuer.key,
        value: found?.value ?? null,
        unit: found?.unit ?? "",
        heading: "liquidity",
      };
    });
  } else if (column.field && column.numeric) {
    entries = rows.map((row) => {
      const cell = cellOf(row, column.field ?? "", column.fieldLabel ?? "");
      return {
        issuer: row.issuer.key,
        value: cell?.value ?? null,
        unit: cell?.unit ?? "",
        heading: cell?.heading ?? "",
      };
    });
  } else return null;
  const found = groupStats(entries);
  const first = entries.find((entry) => entry.issuer === found.members[0]?.issuer);
  return { ...found, unit: first?.unit ?? "", heading: first?.heading ?? "" };
}

export type Peer = {
  computed: boolean;
  fewer: boolean;
  netLeverage: string | null;
  peers: readonly PeerEntry[];
};

export function peersOf(peers: Peers | undefined, group: string, issuer: string): Peer | null {
  const inGroup = peers && Object.hasOwn(peers, group) ? peers[group] : undefined;
  return inGroup && Object.hasOwn(inGroup, issuer) ? (inGroup[issuer] ?? null) : null;
}

/** Why a peer is listed (R16-5), judged from the reply's own sectors and A-6 rating buckets. */
export type PeerWhy =
  | "named peer"
  | "same sector and rating bucket"
  | "same sector"
  | "same rating bucket"
  | "closest net leverage"
  | "same period group";

/**
 * `statesNet`: the issuer states a net leverage in the group. The service orders by net leverage only then
 * (R16-28), so without one a peer sharing nothing else is listed for the group alone.
 */
export function peerWhy(
  data: Reply,
  issuer: Issuer,
  peer: Peer["peers"][number],
  statesNet: boolean,
): PeerWhy {
  if (peer.named) return "named peer";
  const other = data.issuers.find((item) => item.key === peer.issuer);
  const sector = sectorStated(issuer.sector) && issuer.sector === other?.sector;
  const bucket = ratingOf(data, issuer.key)?.bucket;
  const bucketed =
    bucket !== undefined && bucket !== "NR" && bucket === ratingOf(data, peer.issuer)?.bucket;
  if (sector && bucketed) return "same sector and rating bucket";
  if (sector) return "same sector";
  if (bucketed) return "same rating bucket";
  return statesNet ? "closest net leverage" : "same period group";
}

/**
 * The unit an issuer's net leverage is written in for the group. Only facts that state a figure (as
 * `cellOf` reads one) count, so words beside a figure do not hide its unit; "" where none states one,
 * or the figures differ in value or in unit.
 */
export const netLeverageUnit = (rows: readonly Row[], issuer: string): string => {
  const row = rows.find((item) => item.issuer.key === issuer);
  const stated = (row?.facts.get(F_NET) ?? []).flatMap((fact) => {
    const value = fact.gap || fact.at === null ? null : dec(fact.text);
    return value === null ? [] : [{ value, unit: fact.unit ?? "" }];
  });
  const [first] = stated;
  if (!first) return "";
  const one = stated.every(
    (item) => item.unit === first.unit && compare(item.value, first.value) === 0,
  );
  return one ? first.unit : "";
};

/** Why an issuer's module has no typed table, as the reply states it (`not in this run`, `not in pathway`). */
const typedState = (issuer: Issuer, module: string): TypedState | undefined =>
  issuer.typed && Object.hasOwn(issuer.typed, module) ? issuer.typed[module] : undefined;

const NO_FIGURE = "no figure in this period group";

/**
 * R16-19 / L-c: the one reason a figure is missing, on the grid and the panel. A gap the table wrote
 * gives its stated reason. Where the issuer states the field in any period group of its newest run, it is
 * only missing from this one; the typed-state words (`not in this run`, `not in pathway`, `unreadable`,
 * with the reason the reply gives) only where it states the field in none.
 */
export function missingWhy(data: Reply, row: Row, field: string): string {
  const cell = cellOf(row, field, "");
  if (cell?.fact.gap && cell.fact.reason) return cell.fact.reason;
  const run = latestRun(row.issuer);
  const stated = run
    ? factsOf(data, run.key, field).some((item) => !item.gap && item.at !== null)
    : false;
  if (stated) return NO_FIGURE;
  const module = data.fields.find((item) => item.id === field)?.module ?? "";
  const typed = typedState(row.issuer, module);
  if (!typed || typed.state === "typed") return NO_FIGURE;
  return typed.reason ? `${typed.state}: ${typed.reason}` : typed.state;
}

/** A composite's place on the rating scale, strongest first; -1 for `NR` or a symbol not on it. */
const ratingPlace = (composite: string) => RATING_SCALE.findIndex((item) => item === composite);

/** Moody's scale, strongest first; the other agencies write the S&P / Fitch scale. */
const MOODYS_SCALE = [
  ...["Aaa", "Aa1", "Aa2", "Aa3", "A1", "A2", "A3", "Baa1", "Baa2", "Baa3"],
  ...["Ba1", "Ba2", "Ba3", "B1", "B2", "B3", "Caa1", "Caa2", "Caa3", "Ca", "C"],
] as const;

/** An agency symbol's place on that agency's scale; -1 for `NR` or a symbol not on it. */
const agencyPlace = (basis: keyof typeof AGENCY, symbol: string) =>
  (basis === "moodys"
    ? (MOODYS_SCALE as readonly string[])
    : (RATING_SCALE as readonly string[])
  ).indexOf(symbol);

/** Orders one agency's symbols on its scale, strongest first; a symbol not on it after those that are, by text. */
export const agencyOrder = (basis: keyof typeof AGENCY) => (a: string, b: string) => {
  const [x, y] = [agencyPlace(basis, a), agencyPlace(basis, b)];
  return x < 0 || y < 0 ? Number(x < 0) - Number(y < 0) || a.localeCompare(b) : x - y;
};

/**
 * Sort rows by a column: figures in the group's unit by value, then each other unit grouped by unit;
 * ratings on the rating scale; words by text. A row with none is always last (R16-10, L5). A Δ column
 * orders on the figure it draws (R16-15), a size within its currency, an agency on its own scale.
 */
export function sortRows(
  data: Reply,
  rows: readonly Row[],
  column: Column,
  dir: "asc" | "desc",
): Row[] {
  const sign = dir === "asc" ? 1 : -1;
  // One key per row, read once: the sort compares keys, it does not redraw cells.
  const keyed = rows.map((row) => {
    const shown = shownIn(data, row, column);
    const unit = shown.unit ?? shown.cell?.unit ?? "";
    const symbol = column.agency
      ? (agencyOf(ratingOf(data, row.issuer.key), column.agency)?.symbol ?? null)
      : null;
    const place =
      column.agency && symbol !== null
        ? agencyPlace(column.agency, symbol)
        : column.id === "rating"
          ? ratingPlace(shown.text)
          : -1;
    const read = column.numeric && shown.value !== null ? readDecimal(shown.value) : null;
    const rank = shown.rank ?? (read ? rankOf(read) : null);
    const missing =
      column.id === "rating"
        ? place < 0
        : column.agency
          ? symbol === null
          : column.numeric
            ? rank === null
            : shown.text === "–";
    return { row, text: shown.text, unit, place, rank, missing };
  });
  type Key = (typeof keyed)[number];
  // The unit the group's figures are in (rule 2); a column with no statistics takes its commonest unit.
  const source: Column = column.delta
    ? {
        id: `fact:${column.delta}`,
        label: column.label,
        numeric: true,
        field: column.delta,
        fieldLabel: column.fieldLabel,
      }
    : column;
  const valued = keyed.filter((item) => item.rank !== null).map((item) => item.unit);
  const home = columnStats(rows, source)?.unit ?? commonest(valued) ?? "";
  const byUnit = (a: Key, b: Key) =>
    a.unit === b.unit
      ? 0
      : a.unit === home
        ? -1
        : b.unit === home
          ? 1
          : a.unit.localeCompare(b.unit);
  return keyed
    .sort((a, b) => {
      if (a.missing || b.missing) return Number(a.missing) - Number(b.missing);
      if (column.id === "rating") return sign * (a.place - b.place);
      if (column.agency) {
        if (a.place < 0 || b.place < 0)
          return Number(a.place < 0) - Number(b.place < 0) || a.text.localeCompare(b.text);
        return sign * (a.place - b.place);
      }
      if (!column.numeric) return sign * a.text.localeCompare(b.text);
      return byUnit(a, b) || (a.rank && b.rank ? sign * compareRank(a.rank, b.rank) : 0);
    })
    .map((item) => item.row);
}
