import { describe, expect, it } from "vitest";
import { disambiguateTimes, ordinal, shortPathway } from "./timeLabels";

describe("shortPathway", () => {
  it("drops the closing noun of a pathway and shortens Credit screening", () => {
    expect(shortPathway("Full credit assessment")).toBe("Full");
    expect(shortPathway("Credit snapshot")).toBe("Credit snapshot");
    expect(shortPathway("Deep credit snapshot")).toBe("Deep");
    expect(shortPathway("Relative value selection")).toBe("Relative value");
    expect(shortPathway("Credit screening")).toBe("Screening");
    expect(shortPathway("Earnings Update")).toBe("Earnings Update");
  });
});

describe("ordinal", () => {
  it("writes English ordinals, including the teens", () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 101].map(ordinal)).toEqual([
      "1st",
      "2nd",
      "3rd",
      "4th",
      "11th",
      "12th",
      "13th",
      "21st",
      "22nd",
      "23rd",
      "101st",
    ]);
  });
});

type Run = { id: string; at?: string };
const same = () => true;
const rows = (items: Run[], key: (item: Run, time: string) => string = (_, time) => time) =>
  disambiguateTimes(
    items,
    same,
    (item) => item.at,
    (item, _same, time) => key(item, time),
  );

describe("disambiguateTimes", () => {
  it("gives a lone run no time and no collision", () => {
    const [only] = rows([{ id: "a", at: "2026-03-31T16:45:00Z" }]);
    expect([only?.collides, only?.time]).toEqual([false, ""]);
  });

  it("writes each colliding run's UTC time to the minute when the minutes differ; a run with no time gets none (atlas-lite-notime)", () => {
    const out = rows([
      { id: "pm", at: "2026-03-31T16:45:00Z" },
      { id: "am", at: "2026-03-31T09:15:00Z" },
      { id: "notime" },
    ]);
    expect(out.map((row) => [row.item.id, row.collides, row.time, row.dup])).toEqual([
      ["pm", true, "16:45 UTC", false],
      ["am", true, "09:15 UTC", false],
      ["notime", true, "", false],
    ]);
  });

  it("falls back to seconds when two runs share a minute", () => {
    const out = rows([
      { id: "a", at: "2026-03-31T09:15:10Z" },
      { id: "b", at: "2026-03-31T09:15:40Z" },
    ]);
    expect(out.map((row) => row.time)).toEqual(["09:15:10 UTC", "09:15:40 UTC"]);
  });

  it("numbers runs that still share a key, in order", () => {
    const out = rows([{ id: "a" }, { id: "b" }, { id: "c" }], () => "same");
    expect(out.map((row) => [row.dup, row.pos])).toEqual([
      [true, 1],
      [true, 2],
      [true, 3],
    ]);
  });
});
