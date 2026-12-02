// S7-T5a answer key for the cash ladder's working-capital and other-operating steps and the
// first level's basis (G-29). Written before T5b: red until it lands.
//
// Specified API for T5b (`foundationData.ts`):
//  - `LadderKey` gains "wc" and "other"; `cashLadder(entry)` steps run ebitda, interest, taxes,
//    wc ("Change in working capital"), other ("Other operating items"), cfo, capex, fcf, then the
//    existing tail (dividends, repurchases, afterDistributions, acquisitions). `wc` and `other` are
//    `kind: "deduction"`, `sign: "signed"`.
//  - The `ebitda` level step gains `bases: ("Adjusted" | "Reported" | null)[]`, aligned with
//    `values`: per period T4.4 `EBITDA (Adjusted)`, else Coverage data `EBITDA adjusted`, else T4.4
//    `EBITDA (Reported)` (basis "Reported"), else today's gap with basis null. Nothing computed.
//
// Expected values are hand-worked from the synthetic proof handoff (proof/handoffs/CP-1.md, Northbridge)
// and from the retained TransDigm FY2024 CP-1 (outdated evidence: shape and scope only), never computed by the
// reader. The TDG values below were "pinned before T5b" from the then-current reader. Mutated entries
// are test inputs, not real handoffs.
import { describe, expect, it } from "vitest";
import type { Reading } from "../kit/numbers";
import { cp1Entry } from "../fixtures/load";
import { edited, setLabelled } from "../fixtures/mutations"; // G-29, C-S7-9
import { proofHandoff } from "../proof.fixture";
import { cashLadder, type PeriodCell } from "./foundationData";

const shown = (cell: Reading | null | undefined) => {
  if (!cell) return null;
  if (cell.kind === "gap") return `gap: ${cell.reason}`;
  return cell.text;
};
const cells = (values: readonly PeriodCell[] | undefined) => values?.map((v) => shown(v.cell));

const PRE_T5B_KEYS = [
  // G-29, C-S7-9
  "ebitda",
  "interest",
  "taxes",
  "cfo",
  "capex",
  "fcf",
  "dividends",
  "repurchases",
  "afterDistributions",
  "acquisitions",
];

const KEYS = [
  "ebitda",
  "interest",
  "taxes",
  "wc",
  "other",
  "cfo",
  "capex",
  "fcf",
  "dividends",
  "repurchases",
  "afterDistributions",
  "acquisitions",
];

describe("cashLadder on the proof handoff: the written steps, FY2023 then FY2024", () => {
  const ladder = cashLadder(proofHandoff("CP-1"));
  const step = (key: string) => ladder?.steps.find((s) => s.key === key);

  it("orders the steps with working capital and other operating items between taxes and cfo", () => {
    expect(ladder?.periods.map((p) => p.label)).toEqual(["FY2023", "FY2024"]);
    expect(ladder?.steps.map((s) => s.key)).toEqual(KEYS);
  });
  it("reads each written cell as written, an accounting negative as a negative", () => {
    expect(cells(step("interest")?.values)).toEqual(["125", "125"]);
    expect(cells(step("taxes")?.values)).toEqual(["45", "60"]);
    expect(cells(step("wc")?.values)).toEqual(["20", "-40"]);
    expect(cells(step("other")?.values)).toEqual(["-10", "-20"]);
    expect(cells(step("cfo")?.values)).toEqual(["250", "275"]);
    expect(cells(step("capex")?.values)).toEqual(["-80", "-90"]);
    expect(cells(step("fcf")?.values)).toEqual(["170", "185"]);
  });
  it("names the two new steps and draws them as signed deductions", () => {
    expect(step("wc")).toMatchObject({
      kind: "deduction",
      sign: "signed",
      stated: true,
      absent: null,
      label: "Change in Working Capital",
      line: 68,
    });
    expect(step("other")).toMatchObject({
      kind: "deduction",
      sign: "signed",
      stated: true,
      absent: null,
      label: "Other Operating Items",
      line: 69,
    });
  });
  it("keeps a written parenthesised cell's own text", () => {
    const wc = step("wc")?.values[1]?.cell;
    expect(wc).toMatchObject({ kind: "number", value: -40, written: "(40)" });
    const other = step("other")?.values[0]?.cell;
    expect(other).toMatchObject({ kind: "number", value: -10, written: "(10)" });
  });
  it("reads the first level per period: FY2023 Adjusted 410, FY2024 Reported 500, never both", () => {
    const first = step("ebitda");
    expect(first?.kind).toBe("level");
    expect(cells(first?.values)).toEqual(["410", "500"]);
    expect(first && "bases" in first ? first.bases : undefined).toEqual(["Adjusted", "Reported"]);
  });
  it("adds nothing the handoff does not write: no residual, no blend, the tail not stated", () => {
    for (const key of ["dividends", "repurchases", "afterDistributions", "acquisitions"]) {
      expect(step(key)?.stated).toBe(false);
      expect(step(key)?.values.every((v) => v.cell === null)).toBe(true);
    }
    // Every figure drawn is one of the written ones; 500 - 125 - 60 - 40 - 20 = 255 is not 275 and no step says so.
    const drawn = ladder?.steps.flatMap((s) => cells(s.values) ?? []);
    expect(drawn?.sort()).toEqual(
      [
        ...["410", "500"],
        ...["125", "125"],
        ...["45", "60"],
        ...["20", "-40"],
        ...["-10", "-20"],
        ...["250", "275"],
        ...["-80", "-90"],
        ...["170", "185"],
        ...[null, null, null, null, null, null, null, null],
      ].sort(),
    );
  });
});

describe("cashLadder: a step the handoff does not supply or write", () => {
  it("keeps a stated gap's own reason for a step written as Not supplied", () => {
    const entry = setLabelled(
      proofHandoff("CP-1"),
      "T4.5 Cash flow statement",
      "Change in Working Capital",
      "FY2024",
      "Not supplied: the working capital movement is not stated",
    );
    const wc = cashLadder(entry)?.steps.find((s) => s.key === "wc");
    expect(cells(wc?.values)).toEqual(["20", "gap: the working capital movement is not stated"]);
    expect(wc?.stated).toBe(true);
  });
  it("keeps today's could-not-read gap for a step with no row at all", () => {
    const ladder = cashLadder(cp1Entry());
    for (const [key, words] of [
      ["wc", "change in working capital"],
      ["other", "other operating items"],
    ] as const) {
      const step = ladder?.steps.find((s) => s.key === key);
      expect(step).toMatchObject({
        kind: "deduction",
        sign: "signed",
        stated: false,
        absent: `This page could not read ${words}.`,
      });
      expect(step?.values.every((v) => v.cell === null)).toBe(true);
    }
  });
});

describe("cashLadder: a step needs a written row (C-S7-9)", () => {
  // G-29, C-S7-9
  const withoutOther = edited(proofHandoff("CP-1"), (table, heading) =>
    heading === "T4.5 Cash flow statement"
      ? { ...table, rows: table.rows.filter((r) => r.cells[0] !== "Other Operating Items") }
      : table,
  );
  it("gives no step for an absent row", () => {
    const keys = cashLadder(withoutOther)?.steps.map((s) => s.key);
    expect(keys).toContain("wc");
    expect(keys).not.toContain("other");
  });
  it("gives a gap step with its reason for a row written as Not supplied", () => {
    const entry = setLabelled(
      proofHandoff("CP-1"),
      "T4.5 Cash flow statement",
      "Other Operating Items",
      "FY2024",
      "Not supplied: not stated",
    );
    const other = cashLadder(entry)?.steps.find((s) => s.key === "other");
    expect(other).toBeDefined();
    expect(cells(other?.values)?.[1]).toBe("gap: not stated");
  });
});

describe("cashLadder: a period with neither Adjusted nor Reported EBITDA", () => {
  it("keeps today's gap in the level's cell and a null basis", () => {
    // Mutation of the retained TDG handoff: FY2024 stated as a gap in both T4.4 EBITDA rows.
    let entry = setLabelled(
      cp1Entry(),
      "T4.4 Income statement",
      "EBITDA (Adjusted)",
      "FY2024",
      "Not supplied: adjusted EBITDA is not stated",
    );
    entry = setLabelled(
      entry,
      "T4.4 Income statement",
      "EBITDA (Reported)",
      "FY2024",
      "Not supplied: reported EBITDA is not stated",
    );
    const first = cashLadder(entry)?.steps[0];
    expect(first?.key).toBe("ebitda");
    expect(cells(first?.values)).toEqual(["3395", "gap: adjusted EBITDA is not stated"]);
    expect(first && "bases" in first ? first.bases : undefined).toEqual(["Adjusted", null]);
  });
});

describe("cashLadder on the retained TDG handoff: every existing step unchanged", () => {
  // Pinned before T5b from the then-current reader (FY2023, FY2024; unit $m; line = the handoff's row).
  const PINNED: [string, string, string, string, number][] = [
    ["ebitda", "EBITDA (Adjusted)", "3395", "4173", 90],
    ["interest", "Cash Interest Paid", "1160", "1158", 168],
    ["taxes", "Cash taxes paid", "260", "539", 169],
    ["cfo", "Net Cash from Operating Activities", "1375", "2045", 143],
    ["capex", "Capital expenditures", "-139", "-165", 146],
    ["fcf", "Levered free cash flow", "1236", "1880", 170],
    ["dividends", "Dividends and dividend equivalent payments", "-38", "-2038", 153],
    ["repurchases", "Repurchases of common stock", "gap: source dash", "gap: source dash", 154],
    ["afterDistributions", "Discretionary cash flow after distributions", "1198", "-158", 171],
    ["acquisitions", "Acquisition of businesses, net of cash acquired", "-762", "-2347", 149],
  ];
  const ladder = cashLadder(cp1Entry());

  it("keeps each pinned step's label, cells and line", () => {
    expect(ladder?.unit).toBe("$m");
    expect(ladder?.periods.map((p) => p.label)).toEqual(["FY2023", "FY2024"]);
    for (const [key, label, from, to, line] of PINNED) {
      const step = ladder?.steps.find((s) => s.key === key);
      expect([step?.label, ...(cells(step?.values) ?? []), step?.line]).toEqual([
        label,
        from,
        to,
        line,
      ]);
    }
  });
  it("adds no new step when the statement writes no such row, and the first level's bases", () => {
    // G-29, C-S7-9
    expect(ladder?.steps.map((s) => s.key)).toEqual(PRE_T5B_KEYS); // G-29, C-S7-9
    const first = ladder?.steps[0];
    expect(first && "bases" in first ? first.bases : undefined).toEqual(["Adjusted", "Adjusted"]);
  });
});
