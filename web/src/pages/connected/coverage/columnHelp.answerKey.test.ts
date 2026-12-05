// S6-B0 K1-H: the header help of the grid's columns (plan §3.6, §6 K1-H). Expected words are written by hand.
// Band bounds in G-3's form (M2, one decimal); no warm/hot: the key list draws these strings at rest until B1h (lead S6-Q11).
import { allColumns } from "./model";
import type { Column } from "./model";
import { columnHelp } from "./columnHelp";
import { build } from "./replyFixture";

const NET = "cp-1/coverage-data/net-leverage"; // replyFixture.ts:4
const COVER = "cp-1/coverage-data/interest-cover"; // replyFixture.ts:5 (not exported)
const FCF = "cp-2a/coverage-data/fcf-debt"; // replyFixture.ts:65

// spec §6.5 never-drawn words, plus warm and hot (G-3, G-24)
const NEVER_DRAWN =
  /\b(warm|hot|score|weight|cheap|rich|attractive|improving|deteriorating|recommendation)\b/iu;

const data = build(["a"], []);
const columns = allColumns(data);

function help(id: string, market = data.market): string | null {
  const column: Column | undefined = columns.find((item) => item.id === id);
  if (!column) throw new Error(`no column ${id}`);
  return columnHelp(column, market);
}

function text(id: string, market = data.market): string {
  const found = help(id, market);
  if (found === null) throw new Error(`column ${id} has no help`);
  return found;
}

describe("columnHelp answer key", () => {
  it("1. is null for issuer, sector, an agency column, news and a market price column", () => {
    for (const id of ["issuer", "sector", "agency:moodys", "news", "mkt:price"]) {
      expect(help(id)).toBeNull();
    }
  });

  it("2. net leverage names its amber and red bounds and the median marks", () => {
    const words = text(`fact:${NET}`);
    expect(words).toContain("5.5x–7.0x");
    expect(words).toContain("7.0x and above");
    for (const mark of ["△", "▽", "○"]) expect(words).toContain(mark);
  });

  it("3. interest cover names its bounds as 'under'", () => {
    const words = text(`fact:${COVER}`);
    expect(words).toContain("2.0x–2.5x");
    expect(words).toContain("below 2.0x");
    for (const mark of ["△", "▽", "○"]) expect(words).toContain(mark);
  });

  it("4. FCF / debt names its bounds in percent, as 'under'", () => {
    const words = text(`fact:${FCF}`);
    expect(words).toContain("0.0%–5.0%");
    expect(words).toContain("below 0.0%");
  });

  it("5. a net-leverage change says green better, red worse, and no orange", () => {
    const words = text(`delta:${NET}`);
    expect(words).toContain("Green better");
    expect(words).toContain("red worse");
    expect(words).not.toMatch(/orange/iu);
  });

  it("6. the rating says it is computed; liquidity says what it adds", () => {
    expect(text("rating")).toContain("computed");
    expect(text("liquidity")).toContain("cash + undrawn");
  });

  it("7. a band with one value missing still reads both defaults (R16-45.3, Coverage.critique.test.tsx:884-895)", () => {
    if (!data.market) throw new Error("fixture has no market");
    const market = { ...data.market, bands: { ...data.market.bands, leverage: [6] } };
    const words = text(`fact:${NET}`, market);
    expect(words).toContain("5.5x–7.0x");
    expect(words).toContain("7.0x and above");
  });

  it("8. no help string, over every column, holds warm, hot or a never-drawn word", () => {
    expect(columns.length).toBeGreaterThan(10);
    for (const column of columns) {
      const words = help(column.id);
      if (words !== null) expect(words, column.id).not.toMatch(NEVER_DRAWN);
    }
  });
});
