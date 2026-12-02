// S7-T5a answer key for the capital-structure reader (O-9, C-R2/C-R10). Written before T5b: red
// until it lands.
//
// Specified API for T5b (`foundationData.ts`): a new export
//   capitalStructure(entry: OutputEntry): CapitalStructure | null
// returning null when CP-1 wrote none of the capital-structure rows in `### Coverage data` (a
// retained run before O-9: "not written"), else
//   { enterpriseValue, enterpriseValueBasis, enterpriseValueDate, equityValue, equityValueBasis, shares }
// where each of the first five is `{ period: string; cell: Reading; unit: string; basis: string; line: number } | null`
// (period, unit and basis are the row's own Period, Unit and Basis cells as written; line is the
// row's handoff line) and `shares` is `{ facility: string; cell: Reading; basis: string; line: number }[]`
// in the debt stack's Facility order. A `Not supplied: <reason>` value is a stated-gap Reading, the
// form `readCell` gives. Nothing is computed: no EV = equity + net debt, no share.
//
// Expected values are hand-worked from the synthetic proof handoff (proof/handoffs/CP-1.md,
// Northbridge) and a hand-built entry, never computed by the reader.
import { describe, expect, it } from "vitest";
import type { OutputEntry } from "../../../publishedReport";
import { cp1Entry } from "../fixtures/load";
import { sectionsOf } from "../markdown.fixture";
import { proofHandoff } from "../proof.fixture";
import { capitalStructure } from "./foundationData";

const REASON = "no enterprise value or equity value is stated in the synthetic sources";
const gap = { kind: "gap", text: `Not supplied: ${REASON}`, reason: REASON } as const;

describe("capitalStructure on the proof handoff: every field a stated gap", () => {
  const read = capitalStructure(proofHandoff("CP-1"));

  it("returns the five fields as stated gaps with the row's period, unit, basis and line", () => {
    expect(read).toMatchObject({
      enterpriseValue: {
        period: "FY2024",
        cell: gap,
        unit: "US$m",
        basis: "Not stated",
        line: 217,
      },
      enterpriseValueBasis: {
        period: "FY2024",
        cell: gap,
        unit: "text",
        basis: "Not stated",
        line: 218,
      },
      enterpriseValueDate: {
        period: "FY2024",
        cell: gap,
        unit: "date",
        basis: "Not stated",
        line: 219,
      },
      equityValue: { period: "FY2024", cell: gap, unit: "US$m", basis: "Not stated", line: 220 },
      equityValueBasis: {
        period: "FY2024",
        cell: gap,
        unit: "text",
        basis: "Not stated",
        line: 221,
      },
    });
  });
  it("returns a stated-gap share for each facility, in the debt stack's order", () => {
    expect(read?.shares).toEqual([
      { facility: "Senior secured term loan", cell: gap, basis: "Debt stack table", line: 222 },
      { facility: "Senior notes", cell: gap, basis: "Debt stack table", line: 223 },
      { facility: "Subordinated notes", cell: gap, basis: "Debt stack table", line: 224 },
    ]);
  });
});

describe("capitalStructure on a retained run before O-9", () => {
  it("is null (not written) for the TDG handoff, which has no capital-structure rows", () => {
    expect(capitalStructure(cp1Entry())).toBeNull();
  });
});

// A hand-built handoff: the debt stack, and Coverage data with stated values. The share rows are
// written in reverse of the stack's order to show the order comes from the debt stack.
const BUILT = [
  "### Chart data: debt stack", // 1
  "", // 2
  "| Facility | Ranking | Secured | Amount | Cumulative leverage | Reporting unit | Basis and limitation |", // 3
  "| --- | --- | --- | --- | --- | --- | --- |", // 4
  "| Senior secured term loan | 1 | Yes | 1,200 | 2.4 | US$m | Synthetic. |", // 5
  "| Senior notes | 2 | No | 800 | 4.0 | US$m | Synthetic. |", // 6
  "| Subordinated notes | 3 | No | Not supplied: balance not stated | Not supplied: no balance | US$m | Synthetic. |", // 7
  "", // 8
  "### Coverage data", // 9
  "", // 10
  "| Field | Period | Value | Unit | Basis |", // 11
  "| --- | --- | --- | --- | --- |", // 12
  "| enterprise value | FY2024 | 2750 | US$m | Market data table |", // 13
  "| enterprise value basis | FY2024 | market value | text | Market data table |", // 14
  "| enterprise value date | FY2024 | 2025-03-31 | date | Market data table |", // 15
  "| equity value | FY2024 | 1625 | US$m | Market data table |", // 16
  "| equity value basis | FY2024 | market value | text | Market data table |", // 17
  "| share of EV (Subordinated notes) | FY2024 | Not supplied: the balance is not stated | % | Debt stack table |", // 18
  "| share of EV (Senior notes) | FY2024 | Not supplied: no share is stated | % | Debt stack table |", // 19
  "| share of EV (Senior secured term loan) | FY2024 | 43.6 | % | Worked out from enterprise value 2750 and the facility amount 1,200 |", // 20
  "",
].join("\n");

const built = (): OutputEntry => ({
  output: {
    module: "CP-1",
    id: "fixture/CP-1",
    label: "CP-1",
    sha256: "hash-CP-1",
    href: "CP-1.md",
  },
  sections: sectionsOf(BUILT),
  selected: true,
});

describe("capitalStructure on a hand-built handoff with stated values", () => {
  const read = capitalStructure(built());

  it("returns enterprise value, its basis and date, and equity value as written", () => {
    expect(read?.enterpriseValue).toEqual({
      period: "FY2024",
      cell: { kind: "number", text: "2750", value: 2750 },
      unit: "US$m",
      basis: "Market data table",
      line: 13,
    });
    expect(read?.enterpriseValueBasis).toEqual({
      period: "FY2024",
      cell: { kind: "text", text: "market value" },
      unit: "text",
      basis: "Market data table",
      line: 14,
    });
    expect(read?.enterpriseValueDate).toEqual({
      period: "FY2024",
      cell: { kind: "text", text: "2025-03-31" },
      unit: "date",
      basis: "Market data table",
      line: 15,
    });
    expect(read?.equityValue).toEqual({
      period: "FY2024",
      cell: { kind: "number", text: "1625", value: 1625 },
      unit: "US$m",
      basis: "Market data table",
      line: 16,
    });
    expect(read?.equityValueBasis).toEqual({
      period: "FY2024",
      cell: { kind: "text", text: "market value" },
      unit: "text",
      basis: "Market data table",
      line: 17,
    });
  });
  it("returns the shares exactly as written, in the debt stack's order, gaps keeping their reasons", () => {
    expect(read?.shares).toEqual([
      {
        facility: "Senior secured term loan",
        cell: { kind: "number", text: "43.6", value: 43.6 },
        basis: "Worked out from enterprise value 2750 and the facility amount 1,200",
        line: 20,
      },
      {
        facility: "Senior notes",
        cell: {
          kind: "gap",
          text: "Not supplied: no share is stated",
          reason: "no share is stated",
        },
        basis: "Debt stack table",
        line: 19,
      },
      {
        facility: "Subordinated notes",
        cell: {
          kind: "gap",
          text: "Not supplied: the balance is not stated",
          reason: "the balance is not stated",
        },
        basis: "Debt stack table",
        line: 18,
      },
    ]);
  });
  it("computes nothing: no share for a facility the handoff gives none", () => {
    expect(read?.shares.map((s) => s.cell.kind)).toEqual(["number", "gap", "gap"]);
  });
});
