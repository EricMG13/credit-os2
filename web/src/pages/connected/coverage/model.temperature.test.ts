import { describe, expect, it } from "vitest";
import { temperatureMark } from "@/utils/creditColour";
import { allColumns, bandPhrases, deltaOf, deltaTone, groupOf, rowsOf, temperature, temperatureOf, type Figure } from "./model";
import { build, fact, NET, REVENUE } from "./replyFixture";

const COVER = "cp-1/coverage-data/interest-cover";
const GROSS = "cp-1/coverage-data/gross-leverage";
const FCF = "cp-2a/coverage-data/fcf-debt";

function must<T>(value: T | null | undefined): T {
  if (value === null || value === undefined) throw new Error("the fixture lacks this");
  return value;
}
const figure = (value: string | null, unit: string): Figure => ({
  fact: fact("a", NET, value ?? "0", unit),
  value,
  unit,
  heading: "h",
});
const market = (bands: Record<string, number[]>) => ({ ...must(build(["a"], []).market), bands });
const defaults = market({});

describe("temperatureOf: G-3's bands, one decimal", () => {
  it.each([
    ["net leverage", "6.53", "x", { level: "warm", band: "5.5x–7.0x warm band" }],
    ["net leverage", "7.00", "x", { level: "hot", band: "7.0x and above: hot band" }],
    ["net leverage", "5.49", "x", null],
    ["interest cover", "2.00", "x", { level: "warm", band: "2.0x–2.5x warm band" }],
    ["interest cover", "1.99", "x", { level: "hot", band: "below 2.0x: hot band" }],
    ["interest cover", "2.50", "x", null],
    ["FCF / debt", "3", "%", { level: "warm", band: "0.0%–5.0% warm band" }],
    ["FCF / debt", "-1", "%", { level: "hot", band: "below 0.0%: hot band" }],
    ["FCF / debt", "0.03", "fraction", { level: "warm", band: "0.0%–5.0% warm band" }],
    ["gross leverage", "8", "x", { level: "hot", band: "7.0x and above: hot band" }],
  ])("%s %s %s", (label, value, unit, expected) => {
    expect(temperatureOf(figure(value, unit), label, defaults)).toEqual(expected);
  });

  it("draws the bounds the reply sends, with one decimal (M2)", () => {
    const sent = market({ leverage: [4, 6] });
    expect(temperatureOf(figure("4.5", "x"), "net leverage", sent)?.band).toBe("4.0x–6.0x warm band");
    expect(temperatureOf(figure("6", "x"), "net leverage", sent)?.band).toBe("6.0x and above: hot band");
  });

  it("keeps a bound that has more than one decimal as sent", () => {
    expect(bandPhrases("net leverage", market({ leverage: [5.25, 7] }))?.warm).toBe("5.25x–7.0x");
  });

  it("reads the defaults for a pair with a value missing, and with no market", () => {
    expect(bandPhrases("net leverage", market({ leverage: [6] }))).toEqual({ warm: "5.5x–7.0x", hot: "7.0x and above" });
    expect(bandPhrases("net leverage", null)).toEqual({ warm: "5.5x–7.0x", hot: "7.0x and above" });
    expect(temperatureOf(figure("6", "x"), "net leverage", undefined)?.level).toBe("warm");
  });

  it("is null for no figure, a missing value, another unit, an unread value or another field", () => {
    expect(temperatureOf(null, "net leverage", defaults)).toBeNull();
    expect(temperatureOf(figure(null, "x"), "net leverage", defaults)).toBeNull();
    expect(temperatureOf(figure("9", "%"), "net leverage", defaults)).toBeNull();
    expect(temperatureOf(figure("9", "x"), "FCF / debt", defaults)).toBeNull();
    expect(temperatureOf(figure("n/a", "%"), "FCF / debt", defaults)).toBeNull();
    expect(temperatureOf(figure("9", "x"), "revenue", defaults)).toBeNull();
    expect(bandPhrases("revenue", defaults)).toBeNull();
  });

  it("is null where the bounds are in the wrong order", () => {
    expect(temperatureOf(figure("6", "x"), "net leverage", market({ leverage: [7, 5.5] }))).toBeNull();
  });

  it("agrees with the kit's own band text for the defaults and for admin bounds", () => {
    const numbers = (text: string) => text.replaceAll(/\d+(\.\d+)?/gu, (n) => String(Number(n)));
    for (const [label, metric, value] of [
      ["net leverage", "netLeverage", "6.5"],
      ["net leverage", "netLeverage", "9"],
      ["interest cover", "interestCover", "2.2"],
      ["interest cover", "interestCover", "1"],
      ["FCF / debt", "fcfDebt", "3"],
      ["FCF / debt", "fcfDebt", "-2"],
    ] as const) {
      const unit = label === "FCF / debt" ? "%" : "x";
      const kit = temperatureMark(metric, value);
      const ours = temperatureOf(figure(value, unit), label, defaults);
      expect(ours?.level).toBe(kit?.level);
      expect(numbers(ours?.band ?? "")).toBe(numbers(kit?.band ?? ""));
    }
  });

  it("keeps `temperature` reading the level until GridView moves", () => {
    expect(temperature(figure("7", "x"), "net leverage", defaults)).toBe("hot");
    expect(temperature(figure("1", "x"), "net leverage", defaults)).toBe("none");
  });
});

describe("deltaTone: tone() through the field's key (C-D5-1)", () => {
  const delta = (field: string, label: string, prior: string, now: string, unit: string) => {
    const data = build(["a"], [fact("a", field, prior, unit, "FY2023", null), fact("a", field, now, unit)]);
    const row = must(rowsOf(data, must(groupOf(data.periodGroups, null)))[0]);
    return must(deltaOf(row, data, field, label, "YoY"));
  };

  it("carries the latest figure", () => {
    expect(delta(NET, "net leverage", "3.00", "2.25", "x").current).toBe("2.25");
  });

  it.each([
    [NET, "net leverage", "3.00", "2.25", "better"],
    [NET, "net leverage", "2.25", "3.00", "worse"],
    [NET, "net leverage", "3.00", "3.00", "flat"],
    [COVER, "interest cover", "3.20", "4.00", "better"],
    [COVER, "interest cover", "4.00", "3.20", "worse"],
    [GROSS, "gross leverage", "4.00", "3.00", "better"],
    [REVENUE, "revenue", "100", "120", "better"],
    [FCF, "FCF / debt", "3", "4", "none"],
  ])("%s %s %s to %s is %s", (field, label, prior, now, expected) => {
    expect(deltaTone(field, delta(field, label, prior, now, field === REVENUE ? "US$m" : "x"))).toBe(expected);
  });

  it("is none for a negative net leverage at either end (signal.ts:157-162)", () => {
    expect(deltaTone(NET, delta(NET, "net leverage", "-0.50", "-1.00", "x"))).toBe("none");
  });

  it("has the columns' delta field ids", () => {
    const data = build(["a"], []);
    expect(allColumns(data).filter((column) => column.delta !== undefined).length).toBeGreaterThan(0);
  });
});
