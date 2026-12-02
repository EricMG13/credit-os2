import path from "node:path";
import { expect, it } from "vitest";
import type { OutputEntry, Table } from "../../publishedReport";
import { fixtureEntry } from "./markdown.fixture";
import { allInCover, currencyShare, hedgeSplit, hedgeTerms, rateShockPairs } from "./rateShockData";

const proof = () =>
  fixtureEntry(
    "CP-2E",
    path.resolve(import.meta.dirname, "../../../../../../proof/handoffs/CP-2E.md"),
  );

const tableUnder = (entry: OutputEntry, heading: string): Table => {
  const found = entry.sections
    .filter((section) => section.heading === heading)
    .flatMap((section) => section.blocks)
    .find((block): block is Table => block.type === "table");
  if (!found) throw new Error(`no table under ${heading}`);
  return found;
};

it("pairs each shock's written before and after amounts", () => {
  const pairs = rateShockPairs(proof());
  expect(pairs?.map((pair) => pair.shock)).toEqual(["100 bp", "200 bp"]);
  expect(pairs?.[0]?.before.text).toBe("USD 8.00m");
  expect(pairs?.[0]?.after.text).toBe("USD 5.00m");
  expect(pairs?.[0]?.after.reason).toBeNull();
  expect(pairs?.[1]?.before.text).toBe("USD 16.00m");
  expect(pairs?.[1]?.after).toMatchObject({
    value: null,
    reason: "no hedge sensitivity retained",
  });
  expect(pairs?.every((pair) => pair.line > 0)).toBe(true);
});

it("returns a stated gap as the gap, whatever the column", () => {
  const entry = proof();
  const first = tableUnder(entry, "Interest rate shock").rows[0];
  if (!first) throw new Error("no row");
  first.cells[2] = "Not supplied: x";
  expect(rateShockPairs(entry)?.[0]?.before).toMatchObject({ value: null, reason: "x" });
});

it("has no pairs without the shock table", () => {
  const entry = proof();
  entry.sections = entry.sections.filter((section) => section.heading !== "Interest rate shock");
  expect(rateShockPairs(entry)).toBeNull();
});

it("reads the hedge terms with the written notional", () => {
  const terms = hedgeTerms(proof());
  expect(terms).toHaveLength(1);
  expect(terms?.[0]).toMatchObject({
    instrument: "Rate swap",
    notional: { text: "USD 300m", reason: null },
    covered: "Illustrative USD floating debt",
    rateStrike: "4.00%",
    maturity: "2026",
  });
  expect(terms?.[0]?.line).toBeGreaterThan(0);
});

it("returns a stated gap in the notional as the gap, never zero", () => {
  const entry = proof();
  const first = tableUnder(entry, "T2F.3 - Hedge schedule").rows[0];
  if (!first) throw new Error("no row");
  first.cells[1] = "Not supplied: swap size not stated";
  expect(hedgeTerms(entry)?.[0]?.notional).toMatchObject({
    value: null,
    reason: "swap size not stated",
  });
});

it("reads the hedge split as written and never computes the hedged share", () => {
  const split = hedgeSplit(proof());
  expect(split).toMatchObject({
    hedged: { text: "USD 300m" },
    unhedged: { text: "USD 500m" },
    unhedgedShare: { text: "62.50%" },
    total: { text: "USD 800m" },
    hedgedShare: null,
  });
});

it("has no split or terms when the tables are absent", () => {
  const entry = proof();
  entry.sections = [];
  expect(hedgeTerms(entry)).toBeNull();
  expect(hedgeSplit(entry)).toBeNull();
});

it("reports a gap in the hedge split with its reason", () => {
  const entry = proof();
  const row = tableUnder(entry, "T2F.4 - Floating-rate exposure").rows.find(
    (candidate) => candidate.cells[0] === "Hedged floating-rate debt",
  );
  if (!row) throw new Error("no row");
  row.cells[1] = "Not supplied: no swap retained";
  expect(hedgeSplit(entry)?.hedged).toMatchObject({ value: null, reason: "no swap retained" });
});

it("finds no all-in cover or currency share the handoff does not label", () => {
  expect(allInCover(proof())).toBeNull();
  expect(currencyShare(proof())).toBeNull();
});

it("returns an all-in cover only under that explicit label", () => {
  const entry = proof();
  const calc = tableUnder(entry, "Calculations");
  calc.rows.push({ line: 999, cells: ["All-in cover", "x", "3.20x"] });
  expect(allInCover(entry)).toMatchObject({ text: "3.20x", line: 999 });
});

it("reads an all-in cover from the Amount column, not the Source Trace", () => {
  const entry = proof();
  tableUnder(entry, "T2F.4 - Floating-rate exposure").rows.push({
    line: 998,
    cells: ["All-in cover", "2.50x", "x", "Calculated", "x", "northbridge-filing.txt, line 9"],
  });
  expect(allInCover(entry)).toEqual({ text: "2.50x", line: 998 });
});

it("gives no figure when the labelled row's table has no value column", () => {
  const entry = proof();
  tableUnder(entry, "Gaps").rows.push({ line: 997, cells: ["All-in cover", "see note"] });
  expect(allInCover(entry)).toBeNull();
});
