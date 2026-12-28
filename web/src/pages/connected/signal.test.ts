import { describe, expect, it } from "vitest";
import cases from "./signal.cases.json";
import { changeText, exactDifference, tone } from "./signal";

describe("signal answer key", () => {
  it.each(cases.exactDifference)("exactDifference(%s, %s)", (current, prior, expected) => {
    expect(exactDifference(current ?? "", prior ?? "")).toBe(expected);
  });
  it.each(cases.changeText)("changeText(%s, %s)", (change, unit, expected) => {
    expect(changeText(change, unit)).toBe(expected);
  });
  it.each(cases.tone)("tone(%s, %s)", (key, change, expected) => {
    expect(tone(key, change)).toBe(expected);
  });
});

describe("negative multiples are neutral", () => {
  it("returns none when current or prior multiple is negative", () => {
    expect(tone("net_leverage", "-0.86", "-1.36", "-0.50")).toBe("none");
    expect(tone("net_leverage", "-2.00", "-0.50", "1.50")).toBe("none");
    expect(tone("net_leverage", "2.00", "1.50", "-0.50")).toBe("none");
    expect(tone("leverage", "-0.50", "−1.20", "−0.70")).toBe("none");
    expect(tone("coverage", "0.50", "-0.20", "-0.70")).toBe("none");
  });

  it("the three multiples need endpoints at or above zero", () => {
    // C-D5-2 (c)
    expect(tone("net_leverage", "-0.75", "2.25", "3.00")).toBe("better");
    expect(tone("net_leverage", "0.50", "0.50", "0.00")).toBe("worse"); // C-D5-2 (c): zero endpoint judged
    expect(tone("leverage", "-0.50", "0.00", "0.50")).toBe("better"); // C-D5-2 (c): zero endpoint judged
    expect(tone("coverage", "0.50", "0.50", "0.00")).toBe("better");
    expect(tone("leverage", "-0.50", "0.75", " ")).toBe("none");
    expect(tone("leverage", "-0.50", "unknown", "0.75")).toBe("none");
  });
});
