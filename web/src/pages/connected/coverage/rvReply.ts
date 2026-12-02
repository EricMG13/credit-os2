// The one reader of the RV book's reply (phase-c-plan.md 3.3). It is the only file that names the
// wire fields of `market`, apart from their types. Missing is never zero: a cell the book left out
// stays `{ missing: true }`, and a block or sector the reply does not send is `[]` or null only
// where the desk is not known.
import type { Issuer } from "../coverageData";
import type { Market, MarketInstrument, Reply } from "./model";

/** A cell as the RV book gave it. `missing` is the back end's rule; the page never re-derives it. */
export type RvValue = MarketInstrument["rv"][string];

export type DeskState =
  { kind: "read"; readAt: string; stale: boolean } | { kind: "not known"; why: string };

export type SectorView =
  | {
      kind: "known";
      l1: string;
      l2: string | null;
      l3: string | null;
      subGroup: string | null;
      stale: boolean;
    }
  | {
      kind: "unclassified";
      held: boolean;
      l3: string | null;
      l3From: "RV book" | "run" | null;
      stale: boolean;
    }
  | { kind: "not known" };

export type RvBlock = {
  /** `${tab}#${line}`: unique among blocks; never drawn. */
  id: string;
  title: string;
  columns: readonly string[];
  headers: Readonly<Record<string, string>>;
  rows: readonly Readonly<Record<string, RvValue>>[];
  /** Always the file's mark: a block has no stale of its own. */
  stale: boolean;
};

/** Units approved for block columns, whose headings name none. Any other column has no unit. */
export const RV_UNITS: Readonly<Record<string, "bps" | "%">> = {
  "Mid 3Y DM": "bps",
  "3Y DM": "bps",
  "Mid YTM": "%",
  YTM: "%",
};

const UNCLASSIFIED = "Unclassified";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The market block of a reply whose desk has been read, else null. */
function readMarket(data: Reply): Market | null {
  const market = data.market ?? null;
  if (data.marketError || !market || market.readAt === null) return null;
  return market;
}

export function deskState(data: Reply): DeskState {
  if (data.marketError) return { kind: "not known", why: data.marketError };
  const market = data.market ?? null;
  if (!market) return { kind: "not known", why: "the RV book is not set up" };
  if (market.readAt === null) return { kind: "not known", why: "the RV book has not been read" };
  return { kind: "read", readAt: market.readAt, stale: market.stale };
}

const tabStale = (market: Market, tab: string | null): boolean =>
  tab !== null && market.tabs.some((item) => item.tab === tab && item.stale);

export function sectorOf(data: Reply, issuer: Issuer): SectorView {
  const market = readMarket(data);
  const entry = market?.sectors[issuer.key];
  if (!market || !entry) return { kind: "not known" };
  const stale = market.stale || tabStale(market, entry.tab);
  if (entry.l1 !== UNCLASSIFIED) {
    return {
      kind: "known",
      l1: entry.l1,
      l2: entry.l2,
      l3: entry.l3,
      subGroup: entry.subGroup,
      stale,
    };
  }
  if (market.matched.includes(issuer.key)) {
    return {
      kind: "unclassified",
      held: true,
      l3: entry.l3,
      l3From: entry.l3 === null ? null : "RV book",
      stale,
    };
  }
  return {
    kind: "unclassified",
    held: false,
    l3: issuer.sector,
    l3From: issuer.sector === null ? null : "run",
    stale,
  };
}

export function instrumentStale(data: Reply, instrument: MarketInstrument): boolean {
  const market = readMarket(data);
  return market !== null && (market.stale || tabStale(market, instrument.tab));
}

export function rvCellOf(
  data: Reply,
  instrument: MarketInstrument,
  column: string,
): { value: RvValue; header: string; stale: boolean } | null {
  const market = readMarket(data);
  if (!market || !Object.hasOwn(instrument.rv, column)) return null;
  const value = instrument.rv[column];
  if (value === undefined) return null;
  const written = market.tabs.find((item) => item.tab === instrument.tab)?.headers[column];
  // A tab's headers hold every column of its rows; if one is absent the canonical name is the
  // only heading there is, and it is drawn as such.
  return { value, header: written ?? column, stale: instrumentStale(data, instrument) };
}

export function figiFlagsOf(
  instrument: MarketInstrument,
): { flags: readonly string[]; failure: string | null } | null {
  return instrument.figi;
}

type WireBlock = Market["indexStatistics"][number] & {
  sector?: { l1: string; l2: string } | null;
};

function blocksOf(market: Market, wire: readonly WireBlock[]): readonly RvBlock[] {
  return wire.map((block) => ({
    id: `${block.tab}#${String(block.line)}`,
    title: block.sector ? `${block.sector.l1} · ${block.sector.l2}` : block.tab,
    columns: block.columns,
    headers: block.headers,
    rows: block.rows,
    stale: market.stale,
  }));
}

export function indexStatisticsBlocks(data: Reply): readonly RvBlock[] {
  const market = readMarket(data);
  return market ? blocksOf(market, market.indexStatistics) : [];
}

export function sectorAverageBlocks(data: Reply): readonly RvBlock[] {
  const market = readMarket(data);
  return market ? blocksOf(market, market.sectorAverages) : [];
}

export function sectorAverageBlockOf(data: Reply, issuer: Issuer): string | null {
  const market = readMarket(data);
  const entry = market?.sectors[issuer.key];
  if (!market || !entry) return null;
  const idOf = (block: Market["sectorAverages"][number]) => `${block.tab}#${String(block.line)}`;
  if (entry.tab !== null) {
    const onTab = market.sectorAverages.filter((block) => block.tab === entry.tab);
    if (onTab.length > 0) return onTab.length === 1 && onTab[0] ? idOf(onTab[0]) : null;
  }
  if (entry.l1 === UNCLASSIFIED || entry.l2 === null) return null;
  const mapped = market.sectorAverages.filter(
    (block) => block.sector?.l1 === entry.l1 && block.sector.l2 === entry.l2,
  );
  return mapped.length === 1 && mapped[0] ? idOf(mapped[0]) : null;
}

/** "12:00 UTC" on `now`'s UTC day; "1 Dec, 12:00 UTC" on another day; the year when it differs. */
export function readTimeText(readAt: string, now: Date): string {
  const at = new Date(readAt);
  if (Number.isNaN(at.getTime())) return readAt;
  const pad = (value: number) => String(value).padStart(2, "0");
  const time = `${pad(at.getUTCHours())}:${pad(at.getUTCMinutes())} UTC`;
  const sameDay =
    at.getUTCFullYear() === now.getUTCFullYear() &&
    at.getUTCMonth() === now.getUTCMonth() &&
    at.getUTCDate() === now.getUTCDate();
  if (sameDay) return time;
  const day = `${String(at.getUTCDate())} ${MONTHS[at.getUTCMonth()] ?? ""}`;
  const year =
    at.getUTCFullYear() === now.getUTCFullYear() ? "" : ` ${String(at.getUTCFullYear())}`;
  return `${day}${year}, ${time}`;
}
