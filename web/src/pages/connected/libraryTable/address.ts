import { NO_LIBRARY_FILTERS, type LibraryFilters } from "./model";

/** The address query name of each filter; the sector query keeps its old name for Sector L1. */
const PARAMS = {
  query: "q",
  sectorL1: "sector",
  sectorL2: "sectorL2",
  pathway: "pathway",
  rating: "rating",
  period: "period",
  portfolio: "portfolio",
  watchlist: "watchlist",
  analystView: "analyst",
} as const satisfies Record<keyof LibraryFilters, string>;

/** A saved address from before G-19 writes "all" for no choice; it reads as none. */
const chosen = (value: string | null) =>
  value === null || value === "" || value === "all" ? null : value;

/** Only the two choices are read; any other value in the address reads as none. */
export const analystChoice = (value: string | null): LibraryFilters["analystView"] =>
  value === "has" || value === "needs" ? value : null;

export function filtersFromAddress(search: string = window.location.search): LibraryFilters {
  const query = new URLSearchParams(search);
  return {
    ...NO_LIBRARY_FILTERS,
    query: query.get(PARAMS.query) ?? "",
    sectorL1: chosen(query.get(PARAMS.sectorL1)),
    sectorL2: chosen(query.get(PARAMS.sectorL2)),
    pathway: chosen(query.get(PARAMS.pathway)),
    rating: chosen(query.get(PARAMS.rating)),
    period: chosen(query.get(PARAMS.period)),
    portfolio: chosen(query.get(PARAMS.portfolio)),
    watchlist: chosen(query.get(PARAMS.watchlist)),
    analystView: analystChoice(query.get(PARAMS.analystView)),
  };
}

/** Writes the filters into the address, leaving its other parameters alone; the history entry is replaced. */
export function writeFiltersToAddress(filters: LibraryFilters) {
  const address = new URL(window.location.href);
  address.searchParams.delete("layout");
  for (const [field, name] of Object.entries(PARAMS) as [keyof LibraryFilters, string][]) {
    const value = filters[field];
    if (value === null || value === "") address.searchParams.delete(name);
    else address.searchParams.set(name, value);
  }
  if (address.href !== window.location.href)
    window.history.replaceState(window.history.state, "", address);
}
