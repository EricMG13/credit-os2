import { describe, expect, it } from "vitest";
import { computeScreenerHeatmap, type HeatmapMode } from "./screenerHeatmap";
import { availableColumnsForMode, DESK_RV_IDS } from "./screenerPacks";
import type { QueryRow } from "./workbenchTypes";

const COLS = availableColumnsForMode("instruments");
const NO = new Set<string>();
const sp = (s: string) => s.split("|");
const LOW = sp("2.0|3.0|4.0|5.0|6.0");
const RT = sp("BB+|BB|B+|B|CCC");
const SC = [1, 2, 3, 4, 5];
const SEQ = [200, 300, 400, 500, 600];
const MIX = (p: number) => `color-mix(in srgb, var(--color-text-link) ${String(p)}%, transparent)`;
const NET = "cp1.ratio.net_lev";
const COV = "cp1.ratio.int_cov";
const DM = "rv.mid_3y_dm";
const SZ = "rv.Size";
const BASE_CELL = {
  metric: "m",
  unit: "x",
  origin: "stated" as const,
  period_label: "FY25",
  cohort_key: null,
  note: null,
  gap_reason: null,
};
const rows = (fn: (i: number) => Partial<QueryRow>, n = 5): QueryRow[] =>
  Array.from({ length: n }, (_, i) => ({
    key: `r${String(i)}`,
    name: `R${String(i)}`,
    ...fn(i),
  }));
const run = (
  viewRows: readonly QueryRow[],
  mode: HeatmapMode = "relative",
  selectedIds: ReadonlySet<string> = NO,
  collectiveRows: readonly QueryRow[] = viewRows,
  unavailableIds: ReadonlySet<string> = NO,
) =>
  computeScreenerHeatmap({
    mode,
    viewRows,
    selectedIds,
    collectiveRows,
    columns: COLS,
    periodKey: null,
    unavailableIds,
  });
const patch = (id: string, v: string | number): Partial<QueryRow> => {
  if (id.startsWith("cp1.ratio."))
    return { cp1: { ratio: { [id.slice(10)]: { ...BASE_CELL, value: String(v) } } } };
  if (id.startsWith("cp2.factor.")) return { factors: { [id.slice(11)]: Number(v) } };
  if (id.startsWith("covenant.headroom_")) {
    const unit = id.endsWith("_x") ? "×" : "pp";
    return { covenants: { tests: [{ applies: true, unit, headroom: String(v) }] } };
  }
  if (id.startsWith("rv."))
    return { rv: { [id.slice(3)]: v }, ...(id === SZ ? { sizeUnit: "USD millions" } : {}) };
  if (id === "rating.rank") return { composite: String(v), ratingRank: 23 };
  const map: Record<string, Partial<QueryRow>> = {
    "rec.credit_score": { creditScore: Number(v) },
    "rec.valuation_score": { valuationScore: Number(v) },
    "rec.final": { status: "proposed", finalRecommendation: String(v) },
    "clearance.status": { clearanceStatus: String(v) },
    "posture.status": { postureStatus: String(v) },
    "trend.direction": { trendDirection: String(v) },
    "run.sector": { runSector: String(v) },
    currency: { currency: String(v) },
    "issuer.name": { name: String(v) },
  };
  const hit = map[id];
  if (!hit) throw new Error(`Unhandled column: ${id}`);
  return hit;
};
const mIds = (ids: string, vs: readonly (string | number)[], a: string, b: string) =>
  sp(ids).map((id) => [id, vs, a, b] as const);
const CASES = [
  ...mIds(`${NET}|cp1.ratio.gross_lev|cp1.ratio.debt_to_cap`, LOW, "div-2", "div--2"),
  ["rating.rank", RT, "div-2", "div--2"] as const,
  ...mIds("rec.credit_score|rec.valuation_score|cp2.factor.Scale", SC, "div-2", "div--2"),
  ...mIds(
    `${COV}|cp1.ratio.gross_margin|cp1.ratio.ebitda_margin|cp1.ratio.fcf_conversion|` +
      "cp1.ratio.revenue_growth|covenant.headroom_x|covenant.headroom_pct",
    LOW,
    "div--2",
    "div-2",
  ),
  ...mIds(
    `${DM}|rv.mid_ytm|rv.ytw|rv.oas|rv.z_spread|rv.bid|rv.Δ1M|rv.ΔYTD|${SZ}`,
    SEQ,
    "seq-0",
    "seq-3",
  ),
  ["cp1.ratio.capex_pct", LOW, "seq-0", "seq-3"] as const,
];
const EXCL = [
  ...DESK_RV_IDS,
  ...sp("rec.final|clearance.status|posture.status|trend.direction"),
  ...sp("run.sector|currency|issuer.name"),
];
const steps = (hm: ReturnType<typeof run>, id: string, n: number) =>
  Array.from({ length: n }, (_, i) => hm?.cell(`r${String(i)}`, id)?.step);

describe("computeScreenerHeatmap (AK-CS4 & AK-CS6)", () => {
  it("computes 5-step diverging math, higher reversal, 3-row cohort, and ties", () => {
    const hm = run(rows((i) => patch(NET, LOW[i] ?? "0")));
    expect([hm?.basis, hm?.cohortRowCount, hm?.hasDirectional, hm?.hasSequential]).toEqual([
      "view",
      5,
      true,
      false,
    ]);
    const exp = [
      ["div-2", "bg-pastel-green-fill text-pastel-green-ink", 1],
      ["div-1", "bg-pastel-green-soft-fill text-pastel-green-soft-ink", 2],
      ["div-0", undefined, 3],
      ["div--1", "bg-pastel-red-soft-fill text-pastel-red-soft-ink", 4],
      ["div--2", "bg-pastel-red-fill text-pastel-red-ink", 5],
    ] as const;
    for (const [i, [step, cls, rank]] of exp.entries()) {
      const c = hm?.cell(`r${String(i)}`, NET);
      const tip = `Rank ${String(rank)} of 5 (1 = best) · Relative · current view`;
      expect([c?.step, c?.className, c?.rank, c?.count, c?.tooltip]).toEqual([
        step,
        cls,
        rank,
        5,
        tip,
      ]);
    }
    const three = run(rows((i) => patch(NET, sp("3.0|4.0|5.0")[i] ?? "0"), 3));
    expect(steps(three, NET, 3)).toEqual(["div-2", "div-0", "div--2"]);
    const hi = run(rows((i) => patch(COV, LOW[i] ?? "0")));
    expect([hi?.cell("r4", COV)?.step, hi?.cell("r4", COV)?.rank]).toEqual(["div-2", 1]);
    expect([hi?.cell("r0", COV)?.step, hi?.cell("r0", COV)?.rank]).toEqual(["div--2", 5]);
    const tie = run(rows((i) => patch(NET, sp("2.0|4.0|4.0|6.0")[i] ?? "0"), 4));
    expect([tie?.cell("r1", NET), tie?.cell("r2", NET)]).toMatchObject([
      { step: "div-0", rank: 2, count: 4 },
      { step: "div-0", rank: 2, count: 4 },
    ]);
  });

  it("computes 4-step sequential-blue quartiles on rv.mid_3y_dm", () => {
    const hm = run(rows((i) => patch(DM, SEQ[i] ?? 0)));
    expect([hm?.hasDirectional, hm?.hasSequential]).toEqual([false, true]);
    const exp = [
      ["seq-0", undefined, 1],
      ["seq-1", MIX(8), 2],
      ["seq-2", MIX(16), 3],
      ["seq-3", MIX(24), 4],
      ["seq-3", MIX(24), 5],
    ] as const;
    for (const [i, [step, bg, rank]] of exp.entries()) {
      const c = hm?.cell(`r${String(i)}`, DM);
      const tip = `Rank ${String(rank)} of 5 (1 = lowest) · Relative · current view`;
      expect([c?.step, c?.backgroundColor, c?.rank, c?.count, c?.tooltip]).toEqual([
        step,
        bg,
        rank,
        5,
        tip,
      ]);
    }
  });

  it.each(CASES)("classifies %s via computeScreenerHeatmap", (id, vs, first, last) => {
    const hm = run(rows((i) => patch(id, vs[i] ?? 0)));
    expect([hm?.cell("r0", id)?.step, hm?.cell("r4", id)?.step]).toEqual([first, last]);
    expect(hm?.cell("r0", id)?.tooltip ?? "").not.toMatch(/computed/i);
  });

  it.each(EXCL)("strictly excludes %s from shading", (id) => {
    const num = id === "rv.DM vs Peer" || id === "rv.Peer 3Y DM";
    const vs = num ? SEQ : ["CHEAP", "RICH", "CHEAP", "RICH", "CHEAP"];
    expect(run(rows((i) => patch(id, vs[i] ?? 0)))?.cell("r0", id)).toBeNull();
  });

  it("enforces floor, constants, unavailable, NR fallback, negatives, and rv.Size units", () => {
    const lev = (n: number) => rows((i) => patch(NET, LOW[i] ?? "0"), n);
    expect(run(lev(5), "off")).toBeNull();
    expect(run(lev(2))?.cell("r0", NET)).toBeNull();
    expect(run(rows(() => patch(NET, "4.0"), 3))?.cell("r0", NET)).toBeNull();
    expect(run(lev(5), "relative", NO, lev(5), new Set([NET]))?.cell("r0", NET)).toBeNull();
    const nr = run(
      rows((i) => ({ composite: i < 2 ? (i ? null : "NR") : (RT[i] ?? "B"), ratingRank: 23 })),
    );
    expect([nr?.cell("r0", "rating.rank"), nr?.cell("r1", "rating.rank")]).toEqual([null, null]);
    expect(nr?.cell("r2", "rating.rank")?.count).toBe(3);
    for (const id of [NET, "cp1.ratio.gross_lev", "cp1.ratio.debt_to_cap", COV]) {
      const vs = [id === COV ? "-1.5" : "-2.5", "0", "2.0", "4.0"];
      const hm = run(rows((i) => patch(id, vs[i] ?? "0"), 4));
      expect([hm?.cell("r0", id), hm?.cell("r1", id)?.count]).toEqual([null, 3]);
    }
    const sz = (us: readonly (string | null)[]) =>
      run(rows((i) => ({ rv: { Size: SEQ[i] ?? 0 }, sizeUnit: us[i] ?? null }), 3));
    expect(sz(["EUR millions", "USD millions", "USD millions"])?.cell("r0", SZ)).toBeNull();
    expect(sz([null, "USD millions", "USD millions"])?.cell("r0", SZ)).toBeNull();
    expect(steps(sz(["USD  millions", "usd millions", "USD millions"]), SZ, 3)).toEqual([
      "seq-0",
      "seq-2",
      "seq-3",
    ]);
  });

  it("handles eligibility, selection fallback, Collective coverage, and virtualization", () => {
    const five = rows((i) => patch(NET, LOW[i] ?? "0"));
    const fb = run(five, "relative", new Set(["r1", "r2"]));
    expect([fb?.basis, fb?.cohortRowCount]).toEqual(["view", 5]);
    const sel = run(five, "relative", new Set(["r1", "r2", "r3"]));
    expect([sel?.basis, sel?.cohortRowCount, sel?.cell("r0", NET)]).toEqual(["selected", 3, null]);
    expect(sel?.cell("r1", NET)).toMatchObject({
      step: "div-2",
      rank: 1,
      count: 3,
      tooltip: "Rank 1 of 3 (1 = best) · Relative · selected",
    });
    const st = rows((i) => ({
      ...patch(NET, LOW[i] ?? "0"),
      runState: i === 0 ? "Unverified" : i === 1 ? "Test preview" : "Delivered",
    }));
    const vSt = run(st);
    expect([vSt?.basis, vSt?.cohortRowCount]).toEqual(["view", 3]);
    const kept = run(st, "relative", new Set(["r0", "r2", "r3"]));
    expect([kept?.basis, kept?.cohortRowCount, kept?.cell("r0", NET)]).toEqual([
      "selected",
      2,
      null,
    ]);
    const cov = run(five.slice(0, 2), "collective", NO, five);
    expect([cov?.basis, cov?.cohortRowCount]).toEqual(["coverage", 5]);
    expect(cov?.cell("r0", NET)).toMatchObject({
      step: "div-2",
      rank: 1,
      count: 5,
      tooltip: "Rank 1 of 5 (1 = best) · Collective · coverage",
    });
    const miss = run([{ key: "x", name: "X", ...patch(NET, "1.0") }], "collective", NO, five);
    expect(miss?.cell("x", NET)).toBeNull();
    const big = rows((i) => patch(NET, String(i + 1)), 30);
    expect(run(big, "relative", new Set(["r23"]))?.cell("r23", NET)?.count).toBe(30);
  });
});
