import type { Coverage } from "../coverageData";
import {
  canonicalObligorKey,
  findMatchingIssuer,
  joinHoldingsWithCoverage,
  normalizeCurrency,
  normalizeKey,
  safeWeight,
  type CoverageStatus,
  type HoldingInput,
  type JoinedHolding,
} from "./portfolioCsv";

export type MandateCaps = {
  singleObligorMaxPct: number;
  sectorMaxPct: number;
  cccMaxPct: number;
  unratedMaxPct: number;
  currencyMaxPct: number;
  seniorityMaxPct: number;
};

export const DEFAULT_MANDATE_CAPS: MandateCaps = {
  singleObligorMaxPct: 5,
  sectorMaxPct: 25,
  cccMaxPct: 10,
  unratedMaxPct: 10,
  currencyMaxPct: 100,
  seniorityMaxPct: 100,
};

export type ConcentrationDimension =
  "Single-Obligor" | "Sector" | "Rating Tier" | "Seniority" | "Currency";

export type HeadroomStatus = "ok" | "warning" | "breach";

export type ConcentrationEntry = {
  dimension: ConcentrationDimension;
  label: string;
  weightPct: number;
  capPct: number | null;
  headroomPct: number | null;
  status: HeadroomStatus;
};

export type PortfolioHealth = {
  totalWeightPct: number;
  coveredWeightPct: number;
  partialWeightPct: number;
  missingWeightPct: number;
  staleWeightPct: number;
  weightedNetLeverage: number | null;
  leverageCoveredWeightPct: number;
  weightedInterestCover: number | null;
  coverCoveredWeightPct: number;
  actionList: { issuer: string; status: Exclude<CoverageStatus, "covered">; detail: string }[];
};

export type CurrencyMaturityWall = {
  currency: string;
  totalWeightPct: number;
  totalWithMaturityPct: number;
  unscheduledWeightPct: number;
  buckets: { year: number; weightPct: number; issuers: string[] }[];
};

export type VulnerabilityRow = {
  issuer: string;
  weightPct: number;
  netLeverage: number | null;
  netLeveragePeriod: string | null;
  interestCover: number | null;
  interestCoverPeriod: string | null;
  maturityYear: number | null;
  currency: string;
  rating: string;
  coverageStatus: CoverageStatus;
  reportFolder: string | null;
};

export type WhatIfTrade = {
  sellIssuer: string;
  buyIssuer: string;
  amountPct: number;
  buyRating?: string;
  buySeniority?: string;
  buyCurrency?: string;
};

export type WhatIfResult = {
  appliedPct: number;
  sellBeforePct: number;
  sellAfterPct: number;
  buyBeforePct: number;
  buyAfterPct: number;
  buyRating: string;
  buySeniority: string;
  buyCurrency: string;
  beforeTotalWeightPct: number;
  afterTotalWeightPct: number;
  weightConserved: boolean;
  beforeNetLeverage: number | null;
  afterNetLeverage: number | null;
  beforeLeverageCoveredPct: number;
  afterLeverageCoveredPct: number;
  leverageDelta: number | null;
  beforeBreaches: number;
  afterBreaches: number;
  beforeWarnings: number;
  afterWarnings: number;
  sellObligorAfterStatus: HeadroomStatus;
  buyObligorAfterStatus: HeadroomStatus;
  sectorImpacts: {
    sector: string;
    beforePct: number;
    afterPct: number;
    statusAfter: HeadroomStatus;
  }[];
};

/** Computes portfolio-weighted credit health strictly over covered weights with transparent gaps. */
export function computePortfolioHealth(joined: readonly JoinedHolding[]): PortfolioHealth {
  let totalWeightPct = 0;
  let coveredWeightPct = 0;
  let partialWeightPct = 0;
  let missingWeightPct = 0;
  let staleWeightPct = 0;
  let levNum = 0;
  let levDen = 0;
  let covNum = 0;
  let covDen = 0;
  const actionList: PortfolioHealth["actionList"] = [];

  for (const row of joined) {
    const w = safeWeight(row.input.weightPct);
    totalWeightPct += w;
    if (row.coverageStatus === "covered") coveredWeightPct += w;
    else if (row.coverageStatus === "partial") partialWeightPct += w;
    else if (row.coverageStatus === "stale") staleWeightPct += w;
    else missingWeightPct += w;

    if (row.netLeverage !== null) {
      levNum += w * row.netLeverage;
      levDen += w;
    }
    if (row.interestCover !== null) {
      covNum += w * row.interestCover;
      covDen += w;
    }
    if (row.coverageStatus !== "covered") {
      const reasons = [
        ...(row.coverageStatus === "stale" && row.asOf ? [`Stale run (${row.asOf})`] : []),
        ...(row.missingFields.length > 0 ? [`Missing: ${row.missingFields.join(", ")}`] : []),
      ];
      actionList.push({
        issuer: row.input.issuer,
        status: row.coverageStatus,
        detail: reasons.join(" · ") || "Incomplete Coverage record",
      });
    }
  }

  return {
    totalWeightPct,
    coveredWeightPct,
    partialWeightPct,
    missingWeightPct,
    staleWeightPct,
    weightedNetLeverage: levDen > 0 ? levNum / levDen : null,
    leverageCoveredWeightPct: levDen,
    weightedInterestCover: covDen > 0 ? covNum / covDen : null,
    coverCoveredWeightPct: covDen,
    actionList,
  };
}

function normalizeRatingTier(rating: string): string {
  const upper = rating.trim().toUpperCase();
  if (!upper || upper === "NR" || upper === "UNRATED" || upper === "N/A") return "Unrated";
  if (/^(?:D{1,3}|SD|RD|C|CC[+-]?|CCC[+-]?|CA|CAA[1-3]?)$/.test(upper)) return "CCC & Below";
  if (/^(?:AAA|AA[+-]?|A[+-]?|BBB[+-]?|AA[1-3]|A[1-3]|BAA[1-3])$/.test(upper)) return "IG / BBB+";
  if (/^(?:BB[+-]?|BA[1-3])$/.test(upper)) return "BB";
  if (/^(?:B[+-]?|B[1-3])$/.test(upper)) return "B";
  return "Unrated";
}

function headroomStatus(weightPct: number, capPct: number | null): HeadroomStatus {
  if (capPct === null) return "ok";
  if (!Number.isFinite(weightPct) || !Number.isFinite(capPct) || capPct < 0) return "breach";
  if (weightPct > capPct + 1e-9) return "breach";
  if (capPct > 0 && (capPct - weightPct) / capPct < 0.1) return "warning";
  return "ok";
}

function sumByGroup(
  joined: readonly JoinedHolding[],
  labelFn: (row: JoinedHolding) => string,
  keyFn?: (row: JoinedHolding, label: string) => string,
): Map<string, number> {
  const buckets = new Map<string, { label: string; weightPct: number }>();
  for (const row of joined) {
    const rawLabel = labelFn(row).trim() || labelFn(row);
    const key = keyFn ? keyFn(row, rawLabel) : rawLabel;
    const w = safeWeight(row.input.weightPct);
    const existing = buckets.get(key);
    if (existing) {
      existing.weightPct += w;
    } else {
      buckets.set(key, { label: rawLabel, weightPct: w });
    }
  }
  const totals = new Map<string, number>();
  for (const bucket of buckets.values()) {
    totals.set(bucket.label, bucket.weightPct);
  }
  return totals;
}

/** Computes multi-dimensional concentration exposures and mandate headroom alerts (<10% warning, >cap breach). */
export function computeConcentration(
  joined: readonly JoinedHolding[],
  caps: MandateCaps,
): ConcentrationEntry[] {
  const pushEntries = (
    dimension: ConcentrationDimension,
    map: Map<string, number>,
    capFor: (label: string) => number | null,
  ): ConcentrationEntry[] =>
    [...map.entries()]
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .map(([label, weightPct]) => {
        const capPct = capFor(label);
        const validCap = capPct !== null && Number.isFinite(capPct) && capPct >= 0;
        return {
          dimension,
          label,
          weightPct,
          capPct,
          headroomPct: validCap ? capPct - weightPct : null,
          status: headroomStatus(weightPct, capPct),
        };
      });

  const byLabel = (_row: JoinedHolding, label: string) => normalizeKey(label);
  return [
    ...pushEntries(
      "Single-Obligor",
      sumByGroup(
        joined,
        (r) => r.matchedIssuer?.name ?? r.input.issuer,
        (r, label) => (r.matchedIssuer ? normalizeKey(r.matchedIssuer.key) : normalizeKey(label)),
      ),
      () => caps.singleObligorMaxPct,
    ),
    ...pushEntries(
      "Sector",
      sumByGroup(joined, (r) => r.sector, byLabel),
      () => caps.sectorMaxPct,
    ),
    ...pushEntries(
      "Rating Tier",
      sumByGroup(joined, (r) => normalizeRatingTier(r.input.rating)),
      (tier) =>
        tier === "CCC & Below" ? caps.cccMaxPct : tier === "Unrated" ? caps.unratedMaxPct : null,
    ),
    ...pushEntries(
      "Seniority",
      sumByGroup(joined, (r) => r.input.seniority, byLabel),
      () => caps.seniorityMaxPct,
    ),
    ...pushEntries(
      "Currency",
      sumByGroup(joined, (r) => normalizeCurrency(r.input.currency), byLabel),
      () => caps.currencyMaxPct,
    ),
  ];
}

/** Aggregates held exposure by maturity year per single currency (never mixing currencies). */
export function computeMaturityWalls(joined: readonly JoinedHolding[]): CurrencyMaturityWall[] {
  const byCurrency = new Map<string, JoinedHolding[]>();
  for (const row of joined) {
    const ccy = normalizeCurrency(row.input.currency);
    byCurrency.set(ccy, [...(byCurrency.get(ccy) ?? []), row]);
  }
  return [...byCurrency.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([currency, rows]) => {
      const years = new Map<number, { weightPct: number; issuers: Map<string, string> }>();
      let totalWeightPct = 0;
      let totalWithMaturityPct = 0;
      let unscheduledWeightPct = 0;
      for (const row of rows) {
        const w = safeWeight(row.input.weightPct);
        totalWeightPct += w;
        const yr = row.input.maturityYear;
        if (typeof yr === "number" && Number.isInteger(yr)) {
          totalWithMaturityPct += w;
          const bucket = years.get(yr) ?? { weightPct: 0, issuers: new Map<string, string>() };
          bucket.weightPct += w;
          const issuerKey = normalizeKey(row.input.issuer);
          if (issuerKey && !bucket.issuers.has(issuerKey)) {
            bucket.issuers.set(issuerKey, row.input.issuer.trim());
          }
          years.set(yr, bucket);
        } else {
          unscheduledWeightPct += w;
        }
      }
      return {
        currency,
        totalWeightPct,
        totalWithMaturityPct,
        unscheduledWeightPct,
        buckets: [...years.entries()]
          .sort(([a], [b]) => a - b)
          .map(([year, info]) => ({
            year,
            weightPct: info.weightPct,
            issuers: [...info.issuers.values()],
          })),
      };
    });
}

/** Ranks held issuers by highest leverage, tightest interest cover, and nearest maturity. */
export function rankVulnerableHoldings(joined: readonly JoinedHolding[]): VulnerabilityRow[] {
  return [...joined]
    .sort((a, b) => {
      const levA = a.netLeverage ?? -Infinity;
      const levB = b.netLeverage ?? -Infinity;
      if (levA !== levB) return levB - levA;
      const covA = a.interestCover ?? Infinity;
      const covB = b.interestCover ?? Infinity;
      if (covA !== covB) return covA - covB;
      const matA = a.input.maturityYear ?? Infinity;
      const matB = b.input.maturityYear ?? Infinity;
      if (matA !== matB) return matA - matB;
      return b.input.weightPct - a.input.weightPct;
    })
    .map((row) => ({
      issuer: row.input.issuer,
      weightPct: row.input.weightPct,
      netLeverage: row.netLeverage,
      netLeveragePeriod: row.netLeveragePeriod,
      interestCover: row.interestCover,
      interestCoverPeriod: row.interestCoverPeriod,
      maturityYear: row.input.maturityYear ?? null,
      currency: row.input.currency,
      rating: row.input.rating,
      coverageStatus: row.coverageStatus,
      reportFolder: row.reportFolder,
    }));
}

/** Runs an interactive What-If weight-conserving trim/add trade simulation with before/after mandate checks. */
export function simulateWhatIfTrade(
  joined: readonly JoinedHolding[],
  data: Coverage,
  caps: MandateCaps,
  trade: WhatIfTrade,
): WhatIfResult | null {
  if (joined.some((row) => !Number.isFinite(row.input.weightPct) || row.input.weightPct < 0)) {
    return null;
  }
  const sellKey = canonicalObligorKey(trade.sellIssuer, data.issuers);
  const buyKey = canonicalObligorKey(trade.buyIssuer, data.issuers);
  if (!sellKey || !buyKey || sellKey === buyKey) return null;

  const sellIndices: number[] = [];
  let sellBeforePct = 0;
  joined.forEach((row, idx) => {
    if (canonicalObligorKey(row.input.issuer, data.issuers) === sellKey) {
      sellIndices.push(idx);
      sellBeforePct += row.input.weightPct;
    }
  });
  if (sellIndices.length === 0 || !Number.isFinite(sellBeforePct) || sellBeforePct <= 0) {
    return null;
  }
  const sellRow = joined[sellIndices[0] as number] as JoinedHolding;
  const requested = Number.isFinite(trade.amountPct) && trade.amountPct > 0 ? trade.amountPct : 0;
  const appliedPct = Math.min(sellBeforePct, requested);
  if (!Number.isFinite(appliedPct) || appliedPct <= 0) return null;

  const beforeHealth = computePortfolioHealth(joined);
  const beforeConc = computeConcentration(joined, caps);

  const afterHoldings: HoldingInput[] = joined.map((row) => ({ ...row.input }));
  let remainingTrim = appliedPct;
  sellIndices.forEach((idx, pos) => {
    const target = afterHoldings[idx] as HoldingInput;
    if (appliedPct >= sellBeforePct) {
      target.weightPct = 0;
      return;
    }
    const share =
      pos === sellIndices.length - 1
        ? remainingTrim
        : (target.weightPct / sellBeforePct) * appliedPct;
    const actualShare = Math.min(target.weightPct, share);
    target.weightPct = Math.max(0, target.weightPct - actualShare);
    remainingTrim -= actualShare;
  });

  const buyIndices: number[] = [];
  let buyBeforePct = 0;
  afterHoldings.forEach((row, idx) => {
    if (canonicalObligorKey(row.issuer, data.issuers) === buyKey) {
      buyIndices.push(idx);
      buyBeforePct += row.weightPct;
    }
  });

  const matchedBuy = findMatchingIssuer(trade.buyIssuer, data.issuers);
  let buyRating: string;
  let buySeniority: string;
  let buyCurrency: string;
  let buyDisplayName: string;
  if (buyIndices.length > 0) {
    const buyTarget = afterHoldings[buyIndices[0] as number] as HoldingInput;
    buyTarget.weightPct += appliedPct;
    buyRating = buyTarget.rating;
    buySeniority = buyTarget.seniority;
    buyCurrency = buyTarget.currency;
    buyDisplayName = matchedBuy?.name ?? buyTarget.issuer;
  } else {
    buyRating = trade.buyRating?.trim() || "Unrated";
    buySeniority = trade.buySeniority?.trim() || "Unspecified";
    buyCurrency = normalizeCurrency(trade.buyCurrency);
    buyDisplayName = matchedBuy?.name ?? trade.buyIssuer.trim();
    afterHoldings.push({
      issuer: buyDisplayName,
      weightPct: appliedPct,
      rating: buyRating,
      seniority: buySeniority,
      currency: buyCurrency,
      ...(matchedBuy?.sector ? { sector: matchedBuy.sector } : {}),
    });
  }

  const cleanAfter = afterHoldings.filter((row) => row.weightPct > 1e-9);
  const afterJoined = joinHoldingsWithCoverage(cleanAfter, data);
  const afterHealth = computePortfolioHealth(afterJoined);
  const afterConc = computeConcentration(afterJoined, caps);

  const obligorStatus = (
    entries: readonly ConcentrationEntry[],
    issuerName: string,
  ): HeadroomStatus => {
    const targetKey = canonicalObligorKey(issuerName, data.issuers);
    return (
      entries.find(
        (entry) =>
          entry.dimension === "Single-Obligor" &&
          canonicalObligorKey(entry.label, data.issuers) === targetKey,
      )?.status ?? "ok"
    );
  };

  const sectorMapBefore = new Map(
    beforeConc.filter((e) => e.dimension === "Sector").map((e) => [normalizeKey(e.label), e]),
  );
  const sectorMapAfter = new Map(
    afterConc.filter((e) => e.dimension === "Sector").map((e) => [normalizeKey(e.label), e]),
  );
  const sectors = new Set([...sectorMapBefore.keys(), ...sectorMapAfter.keys()]);
  const sectorImpacts = [...sectors]
    .map((sectorKey) => {
      const before = sectorMapBefore.get(sectorKey);
      const after = sectorMapAfter.get(sectorKey);
      return {
        sector: after?.label ?? before?.label ?? sectorKey,
        beforePct: before?.weightPct ?? 0,
        afterPct: after?.weightPct ?? 0,
        statusAfter: after?.status ?? "ok",
      };
    })
    .filter((item) => Math.abs(item.afterPct - item.beforePct) > 1e-6)
    .sort((a, b) => b.afterPct - a.afterPct);

  const countStatus = (entries: readonly ConcentrationEntry[], target: HeadroomStatus) =>
    entries.filter((e) => e.status === target).length;

  return {
    appliedPct,
    sellBeforePct,
    sellAfterPct: Math.max(0, sellBeforePct - appliedPct),
    buyBeforePct,
    buyAfterPct: buyBeforePct + appliedPct,
    buyRating,
    buySeniority,
    buyCurrency,
    beforeTotalWeightPct: beforeHealth.totalWeightPct,
    afterTotalWeightPct: afterHealth.totalWeightPct,
    weightConserved: Math.abs(afterHealth.totalWeightPct - beforeHealth.totalWeightPct) < 1e-6,
    beforeNetLeverage: beforeHealth.weightedNetLeverage,
    afterNetLeverage: afterHealth.weightedNetLeverage,
    beforeLeverageCoveredPct: beforeHealth.leverageCoveredWeightPct,
    afterLeverageCoveredPct: afterHealth.leverageCoveredWeightPct,
    leverageDelta:
      beforeHealth.weightedNetLeverage !== null && afterHealth.weightedNetLeverage !== null
        ? afterHealth.weightedNetLeverage - beforeHealth.weightedNetLeverage
        : null,
    beforeBreaches: countStatus(beforeConc, "breach"),
    afterBreaches: countStatus(afterConc, "breach"),
    beforeWarnings: countStatus(beforeConc, "warning"),
    afterWarnings: countStatus(afterConc, "warning"),
    sellObligorAfterStatus: obligorStatus(
      afterConc,
      sellRow.matchedIssuer?.name ?? sellRow.input.issuer,
    ),
    buyObligorAfterStatus: obligorStatus(afterConc, buyDisplayName),
    sectorImpacts,
  };
}
