import path from "node:path";
import { expect, it } from "vitest";
import type { OutputEntry, Table } from "../../publishedReport";
import { fixtureEntry } from "./markdown.fixture";
import { instrumentRows, pricesAsOf, rankShort } from "./instrumentRows";

const proof = () =>
  fixtureEntry(
    "CP-3",
    path.resolve(import.meta.dirname, "../../../../../../proof/handoffs/CP-3.md"),
  );

const instrumentTable = (entry: OutputEntry): Table => {
  const found = entry.sections
    .filter((section) => section.heading === "Instrument data")
    .flatMap((section) => section.blocks)
    .find((block): block is Table => block.type === "table");
  if (!found) throw new Error("no Instrument data");
  return found;
};

it("reads the instruments in written order with price, yield, RV and recommendation", () => {
  const rows = instrumentRows(proof());
  expect(
    rows?.map((row) => [
      row.instrument,
      row.rank,
      row.rankShort,
      row.price,
      row.yield,
      row.yieldUnit,
      row.rv,
      row.recommendation,
    ]),
  ).toEqual([
    ["Synthetic secured notes", "First lien", "1L", "93.80", "7.0100", "%", "Fair", "Neutral"],
    [
      "Synthetic unsecured notes",
      "Senior unsecured",
      "SU",
      "88.12",
      "8.9000",
      "%",
      "Unclear",
      "Requires More Work",
    ],
    [
      "Synthetic term loan",
      "First lien",
      "1L",
      "99.25",
      "6.08",
      "%",
      "Unclear",
      "Requires More Work",
    ],
  ]);
  expect(rows?.every((row) => row.line > 0)).toBe(true);
});

it("shortens ranks and leaves any other as written", () => {
  expect(rankShort("First lien")).toBe("1L");
  expect(rankShort("Senior unsecured")).toBe("SU");
  expect(rankShort("Second lien")).toBe("2L");
  expect(rankShort("Subordinated")).toBe("Sub");
  expect(rankShort("Senior secured")).toBe("Senior secured");
});

it("never reads the market-level security decision text", () => {
  expect(JSON.stringify(instrumentRows(proof()))).not.toMatch(/rounded|points bid/);
});

it("states the one quote date", () => {
  expect(pricesAsOf(proof())).toEqual({ date: "2025-03-31" });
});

it("returns no date and the dates when rows disagree", () => {
  const entry = proof();
  const table = instrumentTable(entry);
  const at = table.headers.indexOf("Quote date");
  const row = table.rows[1];
  if (!row) throw new Error("no row");
  row.cells[at] = "2025-04-02";
  expect(pricesAsOf(entry)).toEqual({ date: null, dates: ["2025-03-31", "2025-04-02"] });
});

it("keeps a stated price gap as the gap with its reason", () => {
  const entry = proof();
  const table = instrumentTable(entry);
  const row = table.rows[0];
  if (!row) throw new Error("no row");
  row.cells[table.headers.indexOf("Price")] = "Not supplied: no quote";
  expect(instrumentRows(entry)?.[0]?.price).toBeNull();
  expect(instrumentRows(entry)?.[0]?.priceGap).toBe("no quote");
});

it("has no rows or date without the instrument table", () => {
  const entry = proof();
  entry.sections = [];
  expect(instrumentRows(entry)).toBeNull();
  expect(pricesAsOf(entry)).toBeNull();
});
