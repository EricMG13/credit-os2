import fc from "fast-check";
import { describe, expect, it } from "vitest";
import cases from "./coverageMath.cases.json";
import {
  abs,
  band,
  compare,
  dec,
  difference,
  drawnCoefficient,
  fitLine,
  lineWords,
  marketGroup,
  marketTooltip,
  median,
  stats,
  sum,
  type Fit,
  type FitPoint,
  type MarketGroup,
  type MarketPoint,
  type Stats,
} from "./coverageMath";

type StatsCase = { name: string; values: string[]; expect: Stats | null };

const statsCases = cases.stats as StatsCase[];

type FitCase = { name: string; yUnit: "bps" | "percent"; points: FitPoint[]; expect: Fit | null };
type MarketCase = {
  name: string;
  points: MarketPoint[];
  target: Omit<MarketPoint, "key" | "value">;
  expect: MarketGroup | null;
};
type TooltipCase = {
  distance: string;
  count: number;
  seniority: string;
  seniorityGroup?: string;
  tenor: string;
  bucket: string;
  expect: string;
};

describe("answer key", () => {
  it.each(cases.dec)("dec $text", ({ text, expect: want }) => {
    expect(dec(text)).toBe(want);
  });
  it.each(statsCases)("stats $name", ({ values, expect: want }) => {
    expect(stats(values)).toEqual(want);
  });
  it.each(cases.difference)("difference $a - $b", ({ a, b, expect: want }) => {
    expect(difference(a, b)).toBe(want);
  });
  it.each(cases.sum)("sum $values", ({ values, expect: want }) => {
    expect(sum(values)).toBe(want);
  });
  it.each(cases.band)("band $value in $of", ({ value, of, expect: want }) => {
    const source = statsCases.find((c) => c.name === of);
    if (!source?.expect) throw new Error(`band case names no stats case: ${of}`);
    expect(band(value, source.expect)).toBe(want);
  });
  it.each(cases.fit as FitCase[])("fitLine $name", ({ points, yUnit, expect: want }) => {
    expect(fitLine(points, yUnit)).toEqual(want);
  });
  it.each(cases.marketGroup as MarketCase[])(
    "marketGroup $name",
    ({ points, target, expect: want }) => {
      expect(marketGroup(points, target)).toEqual(want);
    },
  );
  it.each(cases.tooltip as TooltipCase[])("marketTooltip $distance of $count", (c) => {
    expect(
      marketTooltip(c.distance, c.count, c.seniority, c.tenor, c.bucket, "bps", c.seniorityGroup),
    ).toBe(c.expect);
  });
});

describe("lineWords", () => {
  it("never uses a valuation word", () => {
    for (const d of ["-20", "90", "0"])
      expect(lineWords(d)).not.toMatch(/cheap|rich|attractive|score|weight/i);
  });
});

const decimal = fc
  .tuple(fc.bigInt({ min: -(10n ** 12n), max: 10n ** 12n }), fc.integer({ min: 0, max: 6 }))
  .map(([n, scale]) => {
    const negative = n < 0n;
    const digits = (negative ? -n : n).toString().padStart(scale + 1, "0");
    const whole = digits.slice(0, digits.length - scale);
    const fraction = digits.slice(digits.length - scale);
    return `${negative ? "-" : ""}${whole}${scale > 0 ? `.${fraction}` : ""}`;
  });

describe("properties", () => {
  it("sum is independent of order", () => {
    fc.assert(
      fc.property(
        fc
          .array(decimal, { minLength: 1, maxLength: 8 })
          .chain((xs) =>
            fc.tuple(
              fc.constant(xs),
              fc.shuffledSubarray(xs, { minLength: xs.length, maxLength: xs.length }),
            ),
          ),
        ([xs, shuffled]) => {
          expect(sum(shuffled)).toBe(sum(xs));
        },
      ),
    );
  });

  it("difference(a, b) is the negation of difference(b, a)", () => {
    fc.assert(
      fc.property(decimal, decimal, (a, b) => {
        const ab = difference(a, b);
        const ba = difference(b, a);
        expect(ab).not.toBeNull();
        expect(ba).not.toBeNull();
        expect(difference("0", ba as string)).toBe(ab);
      }),
    );
  });

  it("min <= q1 <= median <= q3 <= max", () => {
    fc.assert(
      fc.property(fc.array(decimal, { minLength: 3, maxLength: 12 }), (xs) => {
        const s = stats(xs);
        expect(s).not.toBeNull();
        const { min, q1, median, q3, max } = s as Stats;
        expect(compare(min, q1)).toBeLessThanOrEqual(0);
        expect(compare(q1, median)).toBeLessThanOrEqual(0);
        expect(compare(median, q3)).toBeLessThanOrEqual(0);
        expect(compare(q3, max)).toBeLessThanOrEqual(0);
      }),
    );
  });

  it("stats is unchanged by trailing zeros on every figure", () => {
    fc.assert(
      fc.property(
        fc.array(decimal, { minLength: 3, maxLength: 12 }),
        fc.integer({ min: 1, max: 4 }),
        (xs, zeros) => {
          const padded = xs.map((x) => (x.includes(".") ? x : `${x}.`) + "0".repeat(zeros));
          expect(stats(padded)).toEqual(stats(xs));
        },
      ),
    );
  });
});

describe("abs", () => {
  it("drops a leading minus and leaves other figures alone", () => {
    expect(abs("-1.5")).toBe("1.5");
    expect(abs("2")).toBe("2");
    expect(abs("0")).toBe("0");
  });
});

const integer = fc.integer({ min: -1000, max: 1000 });
const distinctXs = fc.uniqueArray(integer, { minLength: 5, maxLength: 12 });

function points(xs: readonly number[], y: (x: number) => number): FitPoint[] {
  return xs.map((x, i) => ({ key: `p${String(i)}`, x: String(x), y: String(y(x)) }));
}

describe("fitLine properties", () => {
  it("recovers an exact line and puts every point on it", () => {
    fc.assert(
      fc.property(
        distinctXs,
        integer.filter((m) => m !== 0),
        integer,
        (xs, m, c) => {
          const fit = fitLine(
            points(xs, (x) => m * x + c),
            "bps",
          ) as Fit;
          expect(fit.slope).toBe(String(m));
          expect(fit.intercept).toBe(String(c));
          expect(fit.r2).toBe("1");
          for (const d of fit.distances) expect(d.distance).toBe("0");
        },
      ),
    );
  });

  it("is independent of the order of the points", () => {
    fc.assert(
      fc.property(
        distinctXs.chain((xs) =>
          fc.tuple(
            fc.constant(xs),
            fc.array(integer, { minLength: xs.length, maxLength: xs.length }),
          ),
        ),
        fc.nat(),
        ([xs, ys], turn) => {
          const pts = xs.map((x, i) => ({ key: `k${String(x)}`, x: String(x), y: String(ys[i]) }));
          const k = turn % pts.length;
          const rotated = [...pts.slice(k), ...pts.slice(0, k)];
          const a = fitLine(pts, "bps") as Fit;
          const b = fitLine(rotated, "bps") as Fit;
          expect({ ...b, distances: [] }).toEqual({ ...a, distances: [] });
          const byKey = (f: Fit) => [...f.distances].sort((p, q) => p.key.localeCompare(q.key));
          expect(byKey(b)).toEqual(byKey(a));
        },
      ),
    );
  });

  it("keeps the slope and every distance when y is shifted by a constant", () => {
    fc.assert(
      fc.property(
        distinctXs.chain((xs) =>
          fc.tuple(
            fc.constant(xs),
            fc.array(integer, { minLength: xs.length, maxLength: xs.length }),
          ),
        ),
        integer,
        ([xs, ys], shift) => {
          const a = fitLine(
            xs.map((x, i) => ({ key: `k${String(i)}`, x: String(x), y: String(ys[i]) })),
            "bps",
          ) as Fit;
          const b = fitLine(
            xs.map((x, i) => ({
              key: `k${String(i)}`,
              x: String(x),
              y: String((ys[i] as number) + shift),
            })),
            "bps",
          ) as Fit;
          expect(b.slope).toBe(a.slope);
          expect(b.distances).toEqual(a.distances);
        },
      ),
    );
  });

  it("keeps R-squared within 0 to 1", () => {
    fc.assert(
      fc.property(
        distinctXs.chain((xs) =>
          fc.tuple(
            fc.constant(xs),
            fc.array(integer, { minLength: xs.length, maxLength: xs.length }),
          ),
        ),
        ([xs, ys]) => {
          const fit = fitLine(
            xs.map((x, i) => ({ key: `k${String(i)}`, x: String(x), y: String(ys[i]) })),
            "bps",
          ) as Fit;
          if (fit.r2 !== null) {
            expect(compare(fit.r2, "0")).toBeGreaterThanOrEqual(0);
            expect(compare(fit.r2, "1")).toBeLessThanOrEqual(0);
          }
        },
      ),
    );
  });
});

describe("median properties", () => {
  it("is independent of order and lies between min and max", () => {
    fc.assert(
      fc.property(fc.array(decimal, { minLength: 1, maxLength: 12 }), fc.nat(), (xs, turn) => {
        const k = turn % xs.length;
        const m = median(xs) as string;
        expect(median([...xs.slice(k), ...xs.slice(0, k)])).toBe(m);
        const sorted = [...xs].sort((a, b) => compare(dec(a) as string, dec(b) as string));
        expect(compare(dec(sorted[0] as string) as string, m)).toBeLessThanOrEqual(0);
        expect(compare(m, dec(sorted[sorted.length - 1] as string) as string)).toBeLessThanOrEqual(
          0,
        );
      }),
    );
  });

  it("agrees with the median of stats", () => {
    fc.assert(
      fc.property(fc.array(decimal, { minLength: 3, maxLength: 12 }), (xs) => {
        expect(median(xs)).toBe((stats(xs) as Stats).median);
      }),
    );
  });

  it("is null for none or a non-figure", () => {
    expect(median([])).toBeNull();
    expect(median(["1", "n.m."])).toBeNull();
  });
});

const T = {
  seniority: "1L",
  tenor: "3 to 5 years",
  bucket: "B",
  currency: "USD",
  measure: "yield",
};
const mk = (key: string, value: string): MarketPoint => ({ ...T, key, value });

describe("a yield is read as written (R15-17)", () => {
  it("5.40% / 6.02% / 6.64% give median 6.02 and a distance of +62bps", () => {
    const g = marketGroup(
      [mk("a", "5.40%"), mk("b", "6.02%"), mk("c", "6.64%")],
      T,
      "%",
    ) as MarketGroup;
    expect(g.median).toBe("6.02");
    expect(g.members.map((m) => m.distance)).toEqual(["-0.62", "0", "0.62"]);
    expect(marketTooltip("0.62", 3, "1L", "3 to 5 years", "B", "%")).toBe(
      "+62bps vs median of 3 (1L · 3–5y · B), computed",
    );
    expect(marketTooltip("-0.62", 3, "1L", "3 to 5 years", "B", "%")).toBe(
      "–62bps vs median of 3 (1L · 3–5y · B), computed",
    );
  });
  it("accepts one trailing percent sign and only for a percent measure", () => {
    expect(marketGroup([mk("a", "5.40%"), mk("b", "6.02%"), mk("c", "6.64%")], T)).toBeNull();
    expect(marketGroup([mk("a", "5.40%%"), mk("b", "6.02%"), mk("c", "6.64%")], T, "%")).toBeNull();
    expect(marketGroup([mk("a", "5.40 %"), mk("b", "6.02%"), mk("c", "6.64%")], T, "%")).toBeNull();
  });
  it("fits a line on yields as written, with distances times 100", () => {
    const pts = (ys: string[]) => ys.map((y, i) => ({ key: `k${String(i)}`, x: String(i + 1), y }));
    const yields = ["5.00%", "6.00%", "7.00%", "8.00%", "9.10%"];
    const fit = fitLine(pts(yields), "percent") as Fit;
    expect(fit.slope).toBe("1.02");
    expect(fit.intercept).toBe("3.96");
    expect(fit.distances.map((d) => d.distance)).toEqual(["2", "0", "-2", "-4", "4"]);
    expect(fitLine(pts(yields), "bps")).toBeNull();
  });
});

describe("a distance that rounds to nothing is not drawn as zero (R15-19)", () => {
  it("DM 140 / 140.25 / 180: 140 is below the median by less than 1bps", () => {
    const pts = [mk("a", "140"), mk("b", "140.25"), mk("c", "180")].map((p) => ({
      ...p,
      measure: "DM",
    }));
    const g = marketGroup(pts, { ...T, measure: "DM" }) as MarketGroup;
    expect(g.median).toBe("140.25");
    const a = g.members[0] as MarketGroup["members"][number];
    expect(a.distance).toBe("-0.25");
    expect(marketTooltip(a.distance, 3, "1L", "3 to 5 years", "B")).toBe(
      "–<1bps vs median of 3 (1L · 3–5y · B), computed",
    );
    expect(marketTooltip("0.25", 3, "1L", "3 to 5 years", "B")).toBe(
      "+<1bps vs median of 3 (1L · 3–5y · B), computed",
    );
    expect(marketTooltip("0", 3, "1L", "3 to 5 years", "B")).toBe(
      "0bps vs median of 3 (1L · 3–5y · B), computed",
    );
  });
  it("a fitted point 0.4bps off the line is worded as less than 1bps, a true zero stays on the line", () => {
    const ys = ["100", "200", "300", "400.4", "500", "600"];
    const fit = fitLine(
      ys.map((y, i) => ({ key: `k${String(i)}`, x: String(i + 1), y })),
      "bps",
    ) as Fit;
    const words = fit.distances.map((d) => d.words);
    expect(words.includes("on the line")).toBe(false);
    expect(words.every((w) => /^less than 1bps (above|below) line$/.test(w))).toBe(true);
    for (const d of fit.distances) {
      expect(d.distance).toBe("0");
      expect(d.exact).toMatch(/^-?\d+\/\d+$/);
    }
    expect(fit.distances[3]?.words).toBe("less than 1bps above line");
    const exact = fitLine(
      [1, 2, 3, 4, 5].map((x) => ({ key: `e${String(x)}`, x: String(x), y: String(x * 100) })),
      "bps",
    ) as Fit;
    expect(exact.distances.map((d) => d.words)).toEqual(Array<string>(5).fill("on the line"));
    expect(lineWords("0", "-1/4")).toBe("less than 1bps below line");
    expect(lineWords("0", "1/4")).toBe("less than 1bps above line");
    expect(lineWords("0")).toBe("on the line");
  });
});

describe("plain-object lookups ignore Object.prototype (R15-19)", () => {
  it("a tenor named toString is printed as written", () => {
    expect(marketTooltip("5", 3, "1L", "toString", "B")).toBe(
      "+5bps vs median of 3 (1L · toString · B), computed",
    );
  });
});

describe("the line is drawn from its exact coefficients (R15-30)", () => {
  // Hand key: x 1000..5000, y 10,10,10,10,11 (bps): slope 2000/1e7 = 1/5000, intercept 10.2 - 3000/5000 = 48/5,
  // R2 = (2000^2/1e7)/0.8 = 0.5; distances 1/5, 0, -1/5, -2/5, 2/5 bps from y - (9.6 + x/5000).
  const pts = [10, 10, 10, 10, 11].map((y, i) => ({
    key: `k${String(i)}`,
    x: String((i + 1) * 1000),
    y: String(y),
  }));
  it("returns exact slope and intercept beside the two-place text", () => {
    const fit = fitLine(pts, "bps") as Fit;
    expect(fit.slope).toBe("0");
    expect(fit.slopeExact).toBe("1/5000");
    expect(fit.intercept).toBe("9.6");
    expect(fit.interceptExact).toBe("48/5");
    expect(fit.r2).toBe("0.5");
    expect(fit.distances.map((d) => d.exact)).toEqual(["1/5", undefined, "-1/5", "-2/5", "2/5"]);
  });
  it("draws a non-zero coefficient that rounds to zero as <0.01", () => {
    expect(drawnCoefficient("0", "1/5000")).toBe("<0.01");
    expect(drawnCoefficient("0", "-1/5000")).toBe("–<0.01");
    expect(drawnCoefficient("0", "0")).toBe("0");
    expect(drawnCoefficient("9.6", "48/5")).toBe("9.6");
  });
  it("drawn residuals from the exact coefficients equal the returned distances", () => {
    const wide = [1200, 2500, 4000, 8000, 15000].map((x, i) => ({
      key: `w${String(i)}`,
      x: String(x),
      y: ["450", "380", "300", "260", "180"][i] as string,
    }));
    const fit = fitLine(wide, "bps") as Fit;
    const value = (f: string) => {
      const [n, d] = f.split("/");
      return Number(n) / Number(d ?? "1");
    };
    wide.forEach((p, i) => {
      const drawn = Number(p.y) - (value(fit.interceptExact) + value(fit.slopeExact) * Number(p.x));
      expect(
        Math.abs(Math.round(drawn) - Number((fit.distances[i] as { distance: string }).distance)),
      ).toBeLessThanOrEqual(1);
    });
  });
});

describe("one leading + is the same positive number (R15-33, signed headroom)", () => {
  it.each([
    ["+1.70", "1.7"],
    ["+1,094", "1094"],
    ["+0", "0"],
    ["+007", "7"],
  ])("dec %s", (text, want) => {
    expect(dec(text)).toBe(want);
  });

  it.each(["+", "++1", "+-1", "-+1", "+ 1", "+1.", "+.5"])("dec %s is not a number", (text) => {
    expect(dec(text)).toBeNull();
  });

  it("a signed figure is counted in the cohort statistics", () => {
    const s = stats(["+1.70", "2.50", "-0.30"]) as Stats;
    expect([s.count, s.min, s.median, s.max]).toEqual([3, "-0.3", "1.7", "2.5"]);
    expect(difference("+1.70", "+0.20")).toBe("1.5");
    expect(sum(["+1.70", "+0.30"])).toBe("2");
  });
});
