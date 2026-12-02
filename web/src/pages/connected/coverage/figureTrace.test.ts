// Own tests: the S6-Q31 contract of figureTrace.
import { figureTrace } from "./figureTrace";
import { fact, instrument, NET } from "./replyFixture";

const SHA = "c".repeat(64);
const written = fact("p1", NET, "3.20", "x");
const gap = {
  ...fact("p2", NET, "–", "x", "FY2023"),
  gap: true,
  at: null,
  reason: "not disclosed",
};
const dm = instrument("p1", 1, { dm: { text: "100", unit: "bps" } });

describe("figureTrace", () => {
  it("cites a written figure from its own output, text and hash", () => {
    const trace = figureTrace("Scatter against DM", [written], []);
    expect(trace.citations).toEqual([
      {
        label: `p1 · ${NET} · FY2024`,
        file: "o",
        pages: null,
        quote: "3.20",
        reason: null,
        sha256: SHA,
      },
    ]);
    expect(trace.heading).toBe("Scatter against DM");
    expect(trace.evidenceItem).toBe("");
    expect(trace.sourceLinks ?? []).toEqual([]);
  });

  it("names issuers and fields through the reader's lookups when given", () => {
    const trace = figureTrace("Trend", [written], [], {
      names: { issuer: () => "Issuer P1", field: () => "net leverage" },
    });
    expect(trace.citations?.[0]?.label).toBe("Issuer P1 · net leverage · FY2024");
  });

  it("a gap cites its stated reason and no figure", () => {
    const [citation] = figureTrace("Trend", [gap], []).citations ?? [];
    expect(citation).toMatchObject({
      file: "o",
      quote: null,
      reason: "not disclosed",
      sha256: SHA,
    });
  });

  it("a gap with no stated reason invents none", () => {
    const [citation] = figureTrace("Trend", [{ ...gap, reason: undefined }], []).citations ?? [];
    expect(citation?.reason).toBeNull();
  });

  it("a market point cites the value as written, the RV book and the read time, with no hash", () => {
    const [citation] =
      figureTrace("Scatter against DM", [], [dm], { readAt: "12:00 UTC" }).citations ?? [];
    expect(citation).toEqual({
      label: "p1 · p1 1",
      file: "RV book",
      pages: null,
      quote: "100",
      reason: "RV book read 12:00 UTC",
      sha256: null,
    });
  });

  it("a market point for another measure cites that measure, and a missing one nothing", () => {
    const held = instrument("p1", 1, { spread: { text: "250", unit: "bps" } });
    expect(figureTrace("t", [], [held], { measure: "spread" }).citations?.[0]?.quote).toBe("250");
    expect(figureTrace("t", [], [held]).citations).toEqual([]);
  });

  it("with no read time the reason names the read and invents no time", () => {
    expect(figureTrace("t", [], [dm]).citations?.[0]?.reason).toBe("RV book read");
  });

  it("with nothing plotted it cites nothing", () => {
    expect(figureTrace("Trend", [], []).citations).toEqual([]);
  });
});
