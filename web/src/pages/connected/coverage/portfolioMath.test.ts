import { describe, expect, it } from "vitest";
import type { Coverage, Fact, Issuer } from "../coverageData";
import {
  buildSyntheticExampleHoldings,
  joinHoldingsWithCoverage,
  parseHoldingsCsv,
  parseHoldingsJson,
} from "./portfolioCsv";
import {
  computeConcentration,
  computeMaturityWalls,
  computePortfolioHealth,
  DEFAULT_MANDATE_CAPS,
  rankVulnerableHoldings,
  simulateWhatIfTrade,
} from "./portfolioMath";

const LEV = "cp-1/leverage/net-debt-ebitda";
const COV = "cp-1/interest-cover/ebitda-cash-interest";
const mkIssuer = (key: string, name: string, sector: string, asOf = "2026-10-01"): Issuer => ({
  key,
  name,
  sector,
  runs: [
    {
      key: `${key}-r`,
      folder: `${key}-f`,
      asOf,
      pathway: "full",
      pathwayTitle: "Full",
      cells: {},
      other: [],
    },
  ],
});
const mkFact = (issuer: string, field: string, at: number | null, gap = false): Fact => ({
  field,
  issuer,
  run: `${issuer}-r`,
  period: "FY2025",
  row: null,
  text: at === null ? "Not supplied" : String(at),
  at,
  ...(gap ? { gap: true } : {}),
  unit: "x",
  line: 10,
  output: "CP-1.md",
  sha256: "a".repeat(64),
});

function sampleCoverage(): Coverage {
  const issuers = [
    mkIssuer("alpha", "Alpha Corp", "Energy"),
    mkIssuer("beta", "Beta Holdings", "Healthcare"),
    mkIssuer("gamma", "Gamma Telecom", "Telecoms", "2024-01-01"),
  ];
  return {
    columns: [{ code: "CP-1", title: "Financial foundation" }],
    issuers,
    fields: [
      {
        id: LEV,
        module: "CP-1",
        group: "Leverage",
        label: "Net debt / EBITDA",
        kind: "number",
        series: "period",
      },
      {
        id: COV,
        module: "CP-1",
        group: "Cover",
        label: "EBITDA / cash interest",
        kind: "number",
        series: "period",
      },
    ],
    facts: [
      mkFact("alpha", LEV, 4.0),
      mkFact("alpha", COV, 5.0),
      mkFact("beta", LEV, 6.0),
      mkFact("beta", COV, null, true),
      mkFact("gamma", LEV, 5.0),
      mkFact("gamma", COV, 2.0),
    ],
  };
}

describe("portfolioMath", () => {
  it("keeps separate same-name obligors through concentration and a trim or add trade", () => {
    const data = sampleCoverage();
    data.issuers = data.issuers.map((issuer) => ({ ...issuer, name: "Same name" }));
    const held = parseHoldingsCsv("issuer,weightPct\nalpha,7.5\nbeta,2.5").holdings;
    const joined = joinHoldingsWithCoverage(held, data);
    const caps = { ...DEFAULT_MANDATE_CAPS, singleObligorMaxPct: 5 };
    expect(computeConcentration(joined, caps)
      .filter((entry) => entry.dimension === "Single-Obligor")
      .map((entry) => [entry.key, entry.weightPct, entry.status]))
      .toEqual([["alpha", 7.5, "breach"], ["beta", 2.5, "ok"]]);
    const trade = simulateWhatIfTrade(joined, data, caps, {
      sellIssuer: "alpha", buyIssuer: "gamma", amountPct: 1,
    });
    expect(trade).toMatchObject({ sellAfterPct: 6.5, sellObligorAfterStatus: "breach",
      buyAfterPct: 1, buyObligorAfterStatus: "ok", afterLeverageCoveredPct: 10 });
    const unkeyed = joinHoldingsWithCoverage([{ issuer: "Same name", weightPct: 5, currency: "USD", rating: "BB", seniority: "Senior" }], data);
    expect(unkeyed[0]?.matchedIssuer).toBeNull();
  });

  it("preserves small positive holdings and breaches that exceed floating-point rounding", () => {
    const data = sampleCoverage();
    const joined = joinHoldingsWithCoverage(parseHoldingsCsv("issuer,weightPct\nalpha,5.0000000005\nbeta,2").holdings, data);
    const caps = { ...DEFAULT_MANDATE_CAPS, singleObligorMaxPct: 5 };
    const alpha = computeConcentration(joined, caps).find((entry) => entry.dimension === "Single-Obligor" && entry.key === "alpha");
    expect(alpha?.status).toBe("breach");
    const swap = simulateWhatIfTrade(joined, data, { ...caps, singleObligorMaxPct: 0 }, {
      sellIssuer: "alpha", buyIssuer: "beta", amountPct: 5,
    });
    expect(swap?.sellAfterPct).toBeGreaterThan(0);
    expect(swap?.sellObligorAfterStatus).toBe("breach");
    expect(swap?.afterTotalWeightPct).toBeCloseTo(7.0000000005, 12);
  });

  it("excludes a percentage from both the leverage ratio and its covered-weight denominator", () => {
    const data = sampleCoverage();
    data.facts = data.facts.map((fact) => fact.issuer === "alpha" && fact.field === LEV
      ? { ...fact, text: "60", at: 60, unit: "%" } : fact);
    const joined = joinHoldingsWithCoverage(parseHoldingsCsv("issuer,weightPct\nalpha,3\nbeta,2").holdings, data, "2026-10-01");
    expect(joined[0]).toMatchObject({ netLeverage: null, interestCover: 5, coverageStatus: "partial" });
    expect(computePortfolioHealth(joined)).toMatchObject({ weightedNetLeverage: 6, leverageCoveredWeightPct: 2 });
  });

  it("parses CSV and JSON holdings while rejecting non-finite numbers and preserving explicit 0", () => {
    const csv = parseHoldingsCsv(
      "issuer,weightPct,rating,seniority,currency,maturityYear\nAlpha Corp,4.6,B+,1L,usd,2028\nBeta Holdings,0,CCC,Unsecured,eur,\nBad Row,NaN,B,1L,USD,2027",
    );
    expect(csv.holdings).toHaveLength(2);
    expect(csv.holdings[1]?.weightPct).toBe(0);
    expect(csv.holdings[0]?.currency).toBe("USD");
    expect(csv.errors).toEqual([
      "Row 4 (Bad Row): weightPct must be a finite non-negative number.",
    ]);

    const json = parseHoldingsJson(
      JSON.stringify([{ issuer: "Alpha Corp", weight: 3.5, maturityYear: "bad" }]),
    );
    expect(json.holdings).toHaveLength(0);
    expect(json.errors[0]).toContain("invalid maturityYear");
  });

  it("computes look-through health strictly over covered weights and detects stale/partial/missing runs", () => {
    const data = sampleCoverage();
    const holdings = [
      {
        issuer: "Alpha Corp",
        weightPct: 40,
        rating: "BB-",
        seniority: "1L",
        currency: "USD",
        maturityYear: 2028,
      },
      {
        issuer: "Beta Holdings",
        weightPct: 20,
        rating: "B",
        seniority: "1L",
        currency: "EUR",
        maturityYear: 2027,
      },
      {
        issuer: "Gamma Telecom",
        weightPct: 20,
        rating: "CCC+",
        seniority: "Unsecured",
        currency: "USD",
      },
      {
        issuer: "Delta Missing",
        weightPct: 20,
        rating: "NR",
        seniority: "1L",
        currency: "EUR",
        maturityYear: 2029,
      },
    ];
    const joined = joinHoldingsWithCoverage(holdings, data, "2026-11-29");
    expect(joined.map((j) => j.coverageStatus)).toEqual(["covered", "partial", "stale", "missing"]);
    const health = computePortfolioHealth(joined);
    expect(health.totalWeightPct).toBe(100);
    expect(health.coveredWeightPct).toBe(40);
    expect(health.leverageCoveredWeightPct).toBe(80);
    expect(health.weightedNetLeverage).toBeCloseTo((40 * 4 + 20 * 6 + 20 * 5) / 80, 6);
    expect(health.coverCoveredWeightPct).toBe(60);
    expect(health.weightedInterestCover).toBeCloseTo((40 * 5 + 20 * 2) / 60, 6);
    expect(health.actionList.map((a) => a.issuer)).toEqual([
      "Beta Holdings",
      "Gamma Telecom",
      "Delta Missing",
    ]);
  });

  it("flags <10% headroom warnings, mandate breaches, single-currency walls, and vulnerability order", () => {
    const data = sampleCoverage();
    const joined = joinHoldingsWithCoverage(
      [
        {
          issuer: "Alpha Corp",
          weightPct: 4.6,
          rating: "BB-",
          seniority: "1L",
          currency: "USD",
          maturityYear: 2028,
        },
        {
          issuer: "Beta Holdings",
          weightPct: 5.5,
          rating: "CCC+",
          seniority: "Unsecured",
          currency: "EUR",
          maturityYear: 2027,
        },
        {
          issuer: "Gamma Telecom",
          weightPct: 5.5,
          rating: "CCC",
          seniority: "Unsecured",
          currency: "USD",
        },
      ],
      data,
      "2026-11-29",
    );
    const conc = computeConcentration(joined, DEFAULT_MANDATE_CAPS);
    expect(conc.find((c) => c.label === "Alpha Corp")?.status).toBe("warning");
    expect(conc.find((c) => c.label === "Beta Holdings")?.status).toBe("breach");
    expect(
      conc.find((c) => c.dimension === "Rating Tier" && c.label === "CCC & Below")?.status,
    ).toBe("breach");

    const walls = computeMaturityWalls(joined);
    expect(walls.map((w) => w.currency)).toEqual(["EUR", "USD"]);
    expect(walls[1]?.buckets).toEqual([{ year: 2028, weightPct: 4.6, issuers: ["Alpha Corp"] }]);
    expect(walls[1]?.unscheduledWeightPct).toBeCloseTo(5.5, 6);

    const ranked = rankVulnerableHoldings(joined);
    expect(ranked.map((r) => r.issuer)).toEqual(["Beta Holdings", "Gamma Telecom", "Alpha Corp"]);
  });

  it("simulates weight-conserving What-If trades across held and watchlist Coverage issuers", () => {
    const data = sampleCoverage();
    const joined = joinHoldingsWithCoverage(
      buildSyntheticExampleHoldings(data.issuers),
      data,
      "2026-11-29",
    );
    const sim = simulateWhatIfTrade(
      joined,
      data,
      { ...DEFAULT_MANDATE_CAPS, singleObligorMaxPct: 40 },
      {
        sellIssuer: "Beta Holdings",
        buyIssuer: "Alpha Corp",
        amountPct: 10,
      },
    );
    expect(sim).not.toBeNull();
    expect(sim?.weightConserved).toBe(true);
    expect(sim?.sellAfterPct).toBeCloseTo((sim?.sellBeforePct ?? 0) - 10, 6);
    expect(sim?.buyAfterPct).toBeCloseTo((sim?.buyBeforePct ?? 0) + 10, 6);
    expect((sim?.leverageDelta ?? 0) < 0).toBe(true);
  });

  it("classifies IG, Moody's, distressed/default, and unknown ratings in strict tier order", () => {
    const data = sampleCoverage();
    const cases: readonly [string, string][] = [
      ["BBB+", "IG / BBB+"],
      ["BBB-", "IG / BBB+"],
      ["Baa2", "IG / BBB+"],
      ["Ba1", "BB"],
      ["BB-", "BB"],
      ["B2", "B"],
      ["B+", "B"],
      ["Caa1", "CCC & Below"],
      ["CCC-", "CCC & Below"],
      ["SD", "CCC & Below"],
      ["RD", "CCC & Below"],
      ["D", "CCC & Below"],
      ["", "Unrated"],
      ["NR", "Unrated"],
      ["Unknown", "Unrated"],
    ];
    for (const [rating, expectedTier] of cases) {
      const joined = joinHoldingsWithCoverage(
        [{ issuer: "Alpha Corp", weightPct: 2, rating, seniority: "1L", currency: "USD" }],
        data,
        "2026-11-29",
      );
      const tier = computeConcentration(joined, DEFAULT_MANDATE_CAPS).find(
        (c) => c.dimension === "Rating Tier",
      );
      expect(tier?.label, rating).toBe(expectedTier);
    }
  });

  it("defaults unheld watchlist What-If buys to Unrated / Unspecified rather than fabricating B / 1L / sell currency", () => {
    const data = sampleCoverage();
    const joined = joinHoldingsWithCoverage(
      [
        { issuer: "Alpha Corp", weightPct: 50, rating: "BB-", seniority: "1L", currency: "USD" },
        { issuer: "Beta Holdings", weightPct: 50, rating: "BB", seniority: "1L", currency: "USD" },
      ],
      data,
      "2026-11-29",
    );
    const sim = simulateWhatIfTrade(
      joined,
      data,
      {
        ...DEFAULT_MANDATE_CAPS,
        singleObligorMaxPct: 60,
        sectorMaxPct: 60,
        unratedMaxPct: 3,
        seniorityMaxPct: 100,
        currencyMaxPct: 100,
      },
      { sellIssuer: "Alpha Corp", buyIssuer: "Gamma Telecom", amountPct: 5 },
    );
    expect(sim).not.toBeNull();
    expect(sim?.buyRating).toBe("Unrated");
    expect(sim?.buySeniority).toBe("Unspecified");
    expect(sim?.buyCurrency).toBe("Unspecified");
    expect(sim?.afterBreaches).toBe((sim?.beforeBreaches ?? 0) + 1);
  });

  it("aggregates case-variant multi-row holdings by normalized issuer key and trims across tranches", () => {
    const data = sampleCoverage();
    const joined = joinHoldingsWithCoverage(
      [
        { issuer: "Alpha Corp", weightPct: 3, rating: "BB-", seniority: "1L", currency: "USD" },
        { issuer: "alpha corp", weightPct: 3, rating: "BB-", seniority: "2L", currency: "USD" },
        { issuer: "Beta Holdings", weightPct: 4, rating: "B+", seniority: "1L", currency: "EUR" },
      ],
      data,
      "2026-11-29",
    );
    const obligors = computeConcentration(joined, DEFAULT_MANDATE_CAPS).filter(
      (c) => c.dimension === "Single-Obligor",
    );
    expect(obligors).toHaveLength(2);
    expect(obligors[0]).toMatchObject({ label: "Alpha Corp", weightPct: 6, status: "breach" });

    const sim = simulateWhatIfTrade(
      joined,
      data,
      { ...DEFAULT_MANDATE_CAPS, singleObligorMaxPct: 10, sectorMaxPct: 10 },
      { sellIssuer: "Alpha Corp", buyIssuer: "Beta Holdings", amountPct: 4 },
    );
    expect(sim?.appliedPct).toBe(4);
    expect(sim?.sellBeforePct).toBe(6);
    expect(sim?.sellAfterPct).toBe(2);
    expect(sim?.weightConserved).toBe(true);
  });

  it("enforces strict comma grouping, ambiguous duplicate metric rejection, and finite/negative guards", () => {
    const badComma = parseHoldingsCsv('issuer,weightPct\nAlpha Corp,"1,5"');
    expect(badComma.holdings).toHaveLength(0);
    expect(badComma.errors[0]).toContain("weightPct must be a finite non-negative number");

    const goodComma = parseHoldingsCsv('issuer,weightPct\nAlpha Corp,"1,000"');
    expect(goodComma.holdings[0]?.weightPct).toBe(1000);

    const data = sampleCoverage();
    const dupData: Coverage = {
      ...data,
      facts: [
        ...data.facts,
        mkFact("alpha", LEV, 9.9),
        { ...mkFact("alpha", LEV, 3.2), period: "FY2024" },
      ],
    };
    const joinedDup = joinHoldingsWithCoverage(
      [{ issuer: "Alpha Corp", weightPct: 10, rating: "BB", seniority: "1L", currency: "USD" }],
      dupData,
      "2026-11-29",
    );
    expect(joinedDup[0]?.netLeverage).toBeNull();

    const nanCap = computeConcentration(joinedDup, {
      ...DEFAULT_MANDATE_CAPS,
      singleObligorMaxPct: Number.NaN,
    });
    expect(nanCap.find((c) => c.dimension === "Single-Obligor")?.status).toBe("breach");

    expect(
      simulateWhatIfTrade(joinedDup, dupData, DEFAULT_MANDATE_CAPS, {
        sellIssuer: "Alpha Corp",
        buyIssuer: "Beta Holdings",
        amountPct: Number.NaN,
      }),
    ).toBeNull();
    const nanJoined = joinHoldingsWithCoverage(
      [
        {
          issuer: "Alpha Corp",
          weightPct: Number.NaN,
          rating: "BB",
          seniority: "1L",
          currency: "USD",
        },
      ],
      data,
      "2026-11-29",
    );
    expect(
      simulateWhatIfTrade(nanJoined, data, DEFAULT_MANDATE_CAPS, {
        sellIssuer: "Alpha Corp",
        buyIssuer: "Beta Holdings",
        amountPct: 1,
      }),
    ).toBeNull();
  });

  it("preserves embedded newlines in RFC-4180 quoted CSV fields and rejects unclosed quotes", () => {
    const multiline = parseHoldingsCsv(
      'issuer,weightPct,currency\n"Alpha\nHoldings",5,USD',
    );
    expect(multiline.errors).toEqual([]);
    expect(multiline.holdings).toHaveLength(1);
    expect(multiline.holdings[0]).toMatchObject({
      issuer: "Alpha\nHoldings",
      weightPct: 5,
      currency: "USD",
    });

    const unclosed = parseHoldingsCsv('issuer,weightPct\nAlpha,"5');
    expect(unclosed.holdings).toEqual([]);
    expect(unclosed.errors).toHaveLength(1);
    expect(unclosed.errors[0]).toMatch(/unclosed quote/i);
  });

  it("canonicalizes key-vs-name obligor identity in What-If status lookup and self-trade guard", () => {
    const data = sampleCoverage();
    const joined = joinHoldingsWithCoverage(
      [
        { issuer: "Beta Holdings", weightPct: 10, rating: "B+", seniority: "1L", currency: "EUR" },
      ],
      data,
      "2026-11-29",
    );
    const breachByKey = simulateWhatIfTrade(
      joined,
      data,
      { ...DEFAULT_MANDATE_CAPS, singleObligorMaxPct: 5, sectorMaxPct: 50 },
      { sellIssuer: "Beta Holdings", buyIssuer: "alpha", amountPct: 6 },
    );
    expect(breachByKey).not.toBeNull();
    expect(breachByKey?.buyObligorAfterStatus).toBe("breach");

    const holdingByKey = joinHoldingsWithCoverage(
      [
        { issuer: "alpha", weightPct: 6, rating: "BB-", seniority: "1L", currency: "USD" },
        { issuer: "Beta Holdings", weightPct: 4, rating: "B+", seniority: "1L", currency: "EUR" },
      ],
      data,
      "2026-11-29",
    );
    expect(
      simulateWhatIfTrade(holdingByKey, data, DEFAULT_MANDATE_CAPS, {
        sellIssuer: "alpha",
        buyIssuer: "Alpha Corp",
        amountPct: 2,
      }),
    ).toBeNull();
  });

  it("normalizes Unspecified currency, deduplicates maturity bucket issuers case-insensitively, and guards non-finite weights", () => {
    const data = sampleCoverage();
    const joined = joinHoldingsWithCoverage(
      [
        {
          issuer: "Alpha Corp",
          weightPct: 3,
          rating: "BB",
          seniority: "1L",
          currency: "unspecified",
          maturityYear: 2028,
        },
        {
          issuer: "alpha corp",
          weightPct: 2,
          rating: "BB",
          seniority: "2L",
          currency: "Unspecified",
          maturityYear: 2028,
        },
        {
          issuer: "Beta Holdings",
          weightPct: Number.NaN,
          rating: "B",
          seniority: "1L",
          currency: "USD",
          maturityYear: 2028,
        },
        {
          issuer: "Gamma Telecom",
          weightPct: -4,
          rating: "B",
          seniority: "1L",
          currency: "USD",
          maturityYear: 2028,
        },
      ],
      data,
      "2026-11-29",
    );

    const walls = computeMaturityWalls(joined);
    expect(walls.map((w) => w.currency)).toEqual(["Unspecified", "USD"]);
    expect(walls[0]?.totalWeightPct).toBe(5);
    expect(walls[0]?.buckets).toEqual([{ year: 2028, weightPct: 5, issuers: ["Alpha Corp"] }]);
    expect(walls[1]?.totalWeightPct).toBe(0);

    const health = computePortfolioHealth(joined);
    expect(health.totalWeightPct).toBe(5);
    expect(Number.isFinite(health.weightedNetLeverage ?? 0)).toBe(true);

    const conc = computeConcentration(joined, DEFAULT_MANDATE_CAPS);
    expect(conc.filter((c) => c.dimension === "Currency").map((c) => c.label)).toEqual([
      "Unspecified",
      "USD",
    ]);
  });
});
