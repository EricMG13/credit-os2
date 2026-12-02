import { groupOf, rowsOf, type Reply } from "./model";
import { scatterHasFigures, trendHasFigures } from "./panelReaders";
import { build, fact, instrument, NET } from "./replyFixture";

function rowsFor(data: Reply) {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("no group");
  return rowsOf(data, group);
}

describe("scatterHasFigures", () => {
  it("is false with a figure and no instrument", () => {
    const data = build(["a"], [fact("a", NET, "4.00", "x")]);
    expect(scatterHasFigures(data, rowsFor(data))).toBe(false);
  });

  it("is false with an instrument and no Coverage data figure", () => {
    const data = build(["a"], [], {
      instruments: [instrument("a", 1, { dm: { text: "100", unit: "bps" } })],
    });
    expect(scatterHasFigures(data, rowsFor(data))).toBe(false);
  });

  it("is false where the only figure is a gap", () => {
    const gap = { ...fact("a", NET, "–", "x"), gap: true, at: null, reason: "not disclosed" };
    const data = build(["a"], [gap], {
      instruments: [instrument("a", 1, { dm: { text: "100", unit: "bps" } })],
    });
    expect(scatterHasFigures(data, rowsFor(data))).toBe(false);
  });

  it("is true with a figure and a 3-to-5-year spread (any of the three measures counts)", () => {
    const data = build(["a"], [fact("a", NET, "4.00", "x")], {
      instruments: [instrument("a", 1, { spread: { text: "250", unit: "bps" } })],
    });
    expect(scatterHasFigures(data, rowsFor(data))).toBe(true);
  });

  it("the figure and the instrument may belong to different rows", () => {
    const data = build(["a", "b"], [fact("a", NET, "4.00", "x")], {
      instruments: [instrument("b", 1, { yield: { text: "7.5%", unit: "%" } })],
    });
    expect(scatterHasFigures(data, rowsFor(data))).toBe(true);
  });
});

describe("trendHasFigures", () => {
  it("is true with a written figure", () => {
    const data = build(["a"], [fact("a", NET, "4.00", "x")]);
    expect(trendHasFigures(data, rowsFor(data))).toBe(true);
  });

  it("is false with no rows", () => {
    const data = build(["a"], [fact("a", NET, "4.00", "x")]);
    expect(trendHasFigures(data, [])).toBe(false);
  });

  it("is false with no fact or only a gap", () => {
    const none = build(["a"], []);
    expect(trendHasFigures(none, rowsFor(none))).toBe(false);
    const gap = { ...fact("a", NET, "–", "x"), gap: true, at: null, reason: "not disclosed" };
    const only = build(["a"], [gap]);
    expect(trendHasFigures(only, rowsFor(only))).toBe(false);
  });
});
