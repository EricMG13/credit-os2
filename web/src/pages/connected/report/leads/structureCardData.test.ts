import path from "node:path";
import { expect, it } from "vitest";
import type { OutputEntry, Table } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { fixtureEntry } from "./markdown.fixture";
import { capitalLadder, entityChain } from "./structureCardData";

const handoff = (module: string, file: string, extra: Partial<OutputEntry["output"]> = {}) =>
  fixtureEntry(
    module,
    path.resolve(import.meta.dirname, "../../../../../../proof/handoffs", file),
    extra,
  );

const tableUnder = (entry: OutputEntry, heading: string): Table => {
  const found = entry.sections
    .filter((section) => section.heading === heading)
    .flatMap((section) => section.blocks)
    .find((block): block is Table => block.type === "table");
  if (!found) throw new Error(`no table under ${heading}`);
  return found;
};

// The descriptor the Overview reads for "Debt stack" (same shape as fixtures/cp1_tdg_fy2024.json).
const northbridgeFoundation = () => {
  const stack = tableUnder(handoff("CP-1", "CP-1.md"), "Chart data: debt stack");
  return handoff("CP-1", "CP-1.md", {
    charts: [
      {
        title: "Debt stack",
        table: stack.line,
        kind: "stack",
        label: 0,
        rank: 1,
        secured: 2,
        amount: 3,
        leverage: 4,
        unit: "US$m",
      },
    ] as OutputEntry["output"]["charts"],
  });
};
const viewOf = (...entries: OutputEntry[]) => ({ entries, models: [] }) as unknown as ReportView;

it("reads the entity chain from the two maps as written", () => {
  const chain = entityChain(handoff("CP-4", "CP-4.md"));
  expect(chain?.entities).toEqual(["Synthetic A", "Synthetic B"]);
  expect(chain?.links.map(({ from, to, word }) => ({ from, to, word }))).toEqual([
    { from: "Synthetic A", to: "Synthetic B", word: "Ownership" },
    { from: "Synthetic A", to: "Synthetic B", word: "Payment rank" },
  ]);
  expect(chain?.links.every(({ line }) => line > 0)).toBe(true);
  expect(chain?.links.some(({ word }) => /guarantee/i.test(word))).toBe(false);
});

it("has no chain when neither map is written", () => {
  expect(entityChain(handoff("CP-1", "CP-1.md"))).toBeNull();
});

it("groups the ladder by the written Secured column with cash and net debt", () => {
  const ladder = capitalLadder(viewOf(northbridgeFoundation()));
  expect(ladder?.groups.map((group) => group.name)).toEqual(["Secured", "Unsecured"]);
  const [secured, unsecured] = ladder?.groups ?? [];
  expect(secured?.rows.map((row) => [row.label, row.amount.text, row.cumulative?.text])).toEqual([
    ["Senior secured term loan", "1,200", "2.4"],
  ]);
  expect(unsecured?.rows.map((row) => [row.label, row.amount.text, row.cumulative?.text])).toEqual([
    ["Senior notes", "800", "4.0"],
    ["Subordinated notes", "Not supplied: balance not stated", "Not supplied: no balance"],
  ]);
  const gap = unsecured?.rows[1];
  expect(gap?.amount).toMatchObject({ value: null, reason: "balance not stated" });
  expect(gap?.cumulative).toMatchObject({ value: null, reason: "no balance" });
  expect(ladder?.cash).toMatchObject({ label: "Cash", amount: "275", sign: "negative" });
  expect(ladder?.netDebt).toMatchObject({ label: "Net debt", amount: "1125" });
  expect(ladder?.period).toBe("FY2024");
  expect(JSON.stringify(ladder)).not.toMatch(/equity|enterprise|% EV/i);
});

it("has no ladder when the foundation has no debt stack", () => {
  expect(capitalLadder(viewOf(handoff("CP-1", "CP-1.md")))).toBeNull();
  expect(capitalLadder(viewOf())).toBeNull();
});

it("returns a stated cash gap with its reason, never zero", () => {
  const entry = northbridgeFoundation();
  const last = tableUnder(entry, "Net debt data").rows.at(-1);
  if (!last) throw new Error("no row");
  last.cells[2] = "Not supplied: cash not retained";
  const ladder = capitalLadder(viewOf(entry));
  expect(ladder?.cash).toMatchObject({ amount: null, gap: "cash not retained" });
});

it("skips a map row whose end or edge type is a stated gap", () => {
  const entry = handoff("CP-4", "CP-4.md");
  const rows = tableUnder(entry, "Map: legal entities").rows;
  rows.push({
    line: 900,
    cells: ["Synthetic A", "x", "Not supplied: no edge", "Synthetic C", "p"],
  });
  rows.push({
    line: 901,
    cells: ["Synthetic A", "x", "Ownership", "Not supplied: no entity", "p"],
  });
  const chain = entityChain(entry);
  expect(chain?.entities).toEqual(["Synthetic A", "Synthetic B"]);
  expect(chain?.links).toHaveLength(2);
});

it("returns each skipped map row with its reason, never dropping it silently (M2)", () => {
  const entry = handoff("CP-4", "CP-4.md");
  tableUnder(entry, "Map: legal entities").rows.push({
    line: 900,
    cells: ["Synthetic A", "link", "Payment rank", "Not supplied: x", "p"],
  });
  const chain = entityChain(entry);
  expect(chain?.skipped).toEqual([
    {
      from: "Synthetic A",
      to: null,
      word: "Payment rank",
      reason: "x",
      line: 900,
      relationship: { kind: "text", text: "link" }, // G-13 round 3
    },
  ]);
});

it("has no skipped rows when every map row is stated", () => {
  expect(entityChain(handoff("CP-4", "CP-4.md"))?.skipped).toEqual([]);
});

// G-13 round 3: the Relationship column is read with each link, as written.
it("reads each link's Relationship as written", () => {
  const chain = entityChain(handoff("CP-4", "CP-4.md"));
  expect(chain?.links.map(({ relationship }) => relationship)).toEqual([
    { kind: "text", text: "Synthetic link" },
    { kind: "text", text: "Synthetic link" },
  ]);
});

it("keeps a link whose Relationship is a stated gap, and reads the gap", () => {
  const entry = handoff("CP-4", "CP-4.md");
  const [row] = tableUnder(entry, "Map: legal entities").rows;
  if (!row) throw new Error("no row");
  row.cells[1] = "Not supplied: terms not read";
  const chain = entityChain(entry);
  expect(chain?.links).toHaveLength(2);
  expect(chain?.skipped).toEqual([]);
  expect(chain?.links[0]?.relationship).toEqual({ kind: "gap", reason: "terms not read" });
});
