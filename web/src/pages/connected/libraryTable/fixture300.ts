import type { FigureCell, LibraryTableRow } from "./model";

const pad = (n: number) => String(n).padStart(3, "0");

const sectorOf = (n: number) =>
  n <= 120 ? "Technology" : n <= 210 ? "Health Care" : n <= 270 ? "Industrials" : "Unclassified";

function netLeverage(n: number): FigureCell | null {
  if (n % 10 === 0) return null;
  const k = n % 50;
  return {
    key: "net_leverage",
    value: `${String(Math.floor(k / 10) + 1)}.${String(k % 10)}`,
    unit: "x",
    period: "FY24",
  };
}

/** 300 issuers built only from the hand-written rule in the S5 answer key. */
export function fixture300(): LibraryTableRow[] {
  const rows: LibraryTableRow[] = [];
  for (let n = 1; n <= 300; n += 1) {
    rows.push({
      id: `issuer-${pad(n)}`,
      issuer: `Issuer ${pad(n)}`,
      sectorL1: sectorOf(n),
      sectorL2: null,
      pathway: "Full credit assessment",
      period: "FY24",
      state: "Delivered",
      asOf: "2025-03-31",
      totalLev: null,
      securedLev: null, // O-18 revised 2026-12-02
      netLev: netLeverage(n),
      intCover: null,
      rating: null,
      nextEvent: null,
      runs: [
        {
          id: `run-${pad(n)}`,
          date: "2025-03-31",
          pathway: "Full credit assessment",
          period: "FY24",
        },
      ],
    });
  }
  return rows;
}
