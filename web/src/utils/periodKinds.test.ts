// Answer key for `periodKinds` (S7-T0). Rule, encoded in tests/fixtures/period-kinds/cases.json:
// a written kind wins: `FY` gives FY, `LTM` gives LTM, `Q` gives Quarter, and any other written
// kind is left out (no fallback to the label). With no written kind (missing, null or empty) the
// label is read by `parsePeriod` (periodOrder.ts): class `ltm` gives LTM; class `actual` or
// `forecast` with span `year` gives FY, span `quarter` gives Quarter; anything else (half, month,
// date, ytd, pf, unparseable) is left out. The output order is FY, LTM, Quarter, each once.
import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { periodKinds } from "./periodKinds";

type Case = {
  periods: { label: string; kind?: string | null }[];
  kinds: ("FY" | "LTM" | "Quarter")[];
};

const ROOT = path.resolve(import.meta.dirname, "../../..");
const CASES = (
  JSON.parse(
    fs.readFileSync(path.join(ROOT, "tests/fixtures/period-kinds/cases.json"), "utf8"),
  ) as { cases: Case[] }
).cases;

/** The rows of a `### <heading>` table in a handoff, as arrays of trimmed cells (header and rule skipped). */
function tableRows(markdown: string, heading: string): string[][] {
  const lines = markdown.split("\n");
  const start = lines.findIndex((line) => line.trim() === `### ${heading}`);
  if (start < 0) throw new Error(`no table ${heading}`);
  const rows: string[][] = [];
  for (const line of lines.slice(start + 1)) {
    if (line.startsWith("#")) break;
    if (!line.startsWith("|")) continue;
    rows.push(
      line
        .trim()
        .replace(/^\||\|$/g, "")
        .split("|")
        .map((cell) => cell.trim()),
    );
  }
  return rows.slice(2);
}

/** One cell of a table row; a short row fails the test rather than reading as a blank. */
function cell(row: readonly string[], at: number): string {
  const value = row[at];
  if (value === undefined) throw new Error(`row has no cell ${String(at)}: ${row.join(" | ")}`);
  return value;
}

describe("periodKinds", () => {
  it.each(CASES.map((c, i) => [i, c] as const))("case %i", (_i, { periods, kinds }) => {
    expect(periodKinds(periods)).toEqual(kinds);
  });

  const handoff = fs.readFileSync(path.join(ROOT, "proof/handoffs/CP-1.md"), "utf8");

  it("reads the Northbridge proof's written period kinds", () => {
    const written = tableRows(handoff, "Coverage data")
      .filter((row) => row[0] === "period kind")
      .map((row) => ({ label: cell(row, 1), kind: cell(row, 2) }));
    expect(written.length).toBeGreaterThan(0);
    expect(periodKinds(written)).toEqual(["FY"]);
  });

  it("reads the Northbridge proof's labels alone", () => {
    const labels = tableRows(handoff, "Period table").map((row) => ({ label: cell(row, 0) }));
    expect(labels.length).toBeGreaterThan(0);
    expect(periodKinds(labels)).toEqual(["FY"]);
  });

  it("does not mutate its input and returns a fresh array", () => {
    const periods = [
      { label: "Q1 2025" },
      { label: "FY2024", kind: "FY" },
      { label: "LTM Q1 2025", kind: null },
    ];
    const before = JSON.stringify(periods);
    const first = periodKinds(periods);
    expect(JSON.stringify(periods)).toBe(before);
    const second = periodKinds(periods);
    expect(second).not.toBe(first);
    first.push("LTM");
    expect(periodKinds(periods)).toEqual(["FY", "LTM", "Quarter"]);
  });
});
