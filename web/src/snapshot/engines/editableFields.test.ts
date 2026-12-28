import { describe, expect, it } from "vitest";
import * as ef from "./editableFields";

const jp = (raw: string) => JSON.parse(raw) as Record<string, string>;

describe("editableFields", () => {
  it("detects forbidden prototype keys and canonicalizes own entries", () => {
    for (const bad of ["__proto__", "constructor", "prototype"]) {
      expect(ef.isForbiddenKey(bad)).toBe(true);
      expect(ef.hasForbiddenKey(jp(`{"${bad}":"x"}`))).toBe(true);
    }
    expect(ef.isForbiddenKey("profile:company")).toBe(false);
    expect(ef.hasForbiddenKey({ "profile:company": "Acme", toString: "ok" })).toBe(false);
    const proto = Object.create({ inherited: "skip" }) as Record<string, string>;
    const inherited = Object.assign(proto, { "z:last": "3", "a:first": "1" });
    expect(Object.keys(ef.canonicalInputs(inherited))).toEqual(["a:first", "z:last"]);
    expect(Object.hasOwn(ef.canonicalInputs(inherited), "inherited")).toBe(false);
    const raw = '{"__proto__":"p","constructor":"c","prototype":"x","b":"2","a":"1"}';
    expect(JSON.stringify(ef.canonicalInputs(jp(raw)))).toBe('{"a":"1","b":"2"}');
  });

  it("resolves fields via Object.hasOwn only and distinguishes deliberate clears", () => {
    for (const [i, k, b, value, effective, overridden] of [
      [{}, "profile:company", "Northbridge", "Northbridge", "Northbridge", false],
      [{}, "toString", null, "", null, false],
      [jp('{"__proto__":"hack"}'), "__proto__", "Safe", "Safe", "Safe", false],
      [{ k: "Override" }, "k", "Baseline", "Override", "Override", true],
      [{ k: "" }, "k", "Baseline", "", null, true],
      [{ k: "   " }, "k", "Baseline", "   ", null, true],
      [{ k: "BB-" }, "k", null, "BB-", "BB-", true],
    ] as const) {
      expect(ef.resolveField(i, k, b)).toEqual({ value, effective, overridden });
    }
  });

  it("scopes text overrides, clears managed keys, detects edits, and builds slot keys", () => {
    const start = { "profile:sector": "Tech" };
    const edited = ef.setFieldOverride(start, "profile:company", "New Co", "Old Co");
    expect(Object.keys(edited)).toEqual(["profile:company", "profile:sector"]);
    expect(ef.setFieldOverride(edited, "profile:company", "Old Co", "Old Co")).toEqual(start);
    const cleared = ef.setFieldOverride(edited, "profile:company", "", "Old Co");
    expect(cleared).toEqual({ "profile:company": "", "profile:sector": "Tech" });
    expect(ef.resolveField(cleared, "profile:company", "Old Co").overridden).toBe(true);
    expect(ef.setFieldOverride({}, "profile:fitch", "", null)).toEqual({});
    expect(ef.setFieldOverride({ "profile:fitch": "BB" }, "profile:fitch", "   ", null)).toEqual(
      {},
    );
    expect(ef.setFieldOverride(start, "__proto__", "polluted", null)).toEqual(start);
    expect(ef.resetFieldOverride(edited, "profile:company")).toEqual(start);
    const mixed = jp(
      '{"__proto__":"x","constructor":"y","profile:company":"","assessment:M":"A",' +
        '"narrative:recentPerformance":"","catalyst:event:0:date":"Q2","transaction|0":"",' +
        '"new-issue|1":"99","bid:tlb":"99","figi:tlb":"BBG","rating:tlb":"B1","ask:tlb":"100",' +
        '"cap:tlb:maturity":"2030","rv:peer:0:dm3y":"400","rubric:basis:Scale":"Custom",' +
        '"custom:unmanaged":"Keep"}',
    );
    expect(ef.countTextOverrides(mixed)).toBe(13);
    expect(ef.clearManagedTextOverrides(mixed)).toEqual({
      "custom:unmanaged": "Keep",
    });
    const editCases: readonly (readonly [Record<string, string>, boolean])[] = [
      [{}, false],
      [{ "custom:unmanaged": "", oid: "  " }, false],
      [jp('{"__proto__":"x"}'), false],
      [{ "profile:company": "" }, true],
      [{ "narrative:businessDescription": "" }, true],
      [{ "catalyst:event:0:date": "" }, true],
      [{ "transaction|0": "" }, true],
      [{ "new-issue|1": "" }, true],
      [{ "bid:tlb": "" }, true],
      [{ "cap:tlb:name": "" }, true],
      [{ "rv:peer:0:bid": "" }, true],
      [{ "rubric:basis:Scale": "" }, true],
      [{ "rubric:basis:Scale": "Custom" }, true],
      [{ "custom:unmanaged": "Custom" }, true],
    ];
    for (const [sample, expected] of editCases) {
      expect(ef.hasEffectiveInputEdit(sample)).toBe(expected);
    }
    expect(ef.profileKey("company")).toBe("profile:company");
    expect(ef.profileKey("fitch")).toBe("profile:fitch");
    expect(ef.profileKey("issuerFigi")).toBe("profile:issuerFigi");
    expect(ef.shareholderKey(0)).toBe("profile:shareholder:0");
    expect(ef.assessmentKey("Management")).toBe("assessment:Management");
    expect(ef.narrativeKey("businessDescription")).toBe("narrative:businessDescription");
    expect(ef.narrativeKey("recentPerformance")).toBe("narrative:recentPerformance");
    expect(ef.narrativeItemKey("strength", 0)).toBe("narrative:strength:0");
    expect(ef.narrativeItemKey("weakness", 1)).toBe("narrative:weakness:1");
    expect(ef.catalystEventKey(0, "date")).toBe("catalyst:event:0:date");
    expect(ef.catalystEventKey(0, "event")).toBe("catalyst:event:0:event");
    expect(ef.catalystEventKey(0, "relevance")).toBe("catalyst:event:0:relevance");
    expect(ef.catalystTriggerKey(1, "trigger")).toBe("catalyst:trigger:1:trigger");
    expect(ef.catalystTriggerKey(1, "signal")).toBe("catalyst:trigger:1:signal");
    for (const [got, want] of [
      [ef.capInstrumentKey("tla", "figi"), "figi:tla"],
      [ef.capInstrumentKey("tla", "rating"), "rating:tla"],
      [ef.capInstrumentKey("tla", "bid"), "bid:tla"],
      [ef.capInstrumentKey("tla", "ask"), "ask:tla"],
      [ef.capInstrumentKey("tla", "name"), "cap:tla:name"],
      [ef.capInstrumentKey("tla", "spreadBps"), "cap:tla:spreadBps"],
      [ef.rvFieldKey("index", 0, "name"), "rv:index:0:name"],
      [ef.rvFieldKey("peer", 2, "dm3y"), "rv:peer:2:dm3y"],
      [ef.rubricBasisKey("Scale factor"), "rubric:basis:Scale factor"],
    ] as const) {
      expect(got).toBe(want);
    }
  });

  it("resolves, migrates, and resets RV quotes with legacy peer index compatibility", () => {
    const f = (v: string | null, overridden: boolean) => ({
      value: v ?? "",
      effective: v,
      overridden,
    });
    const meta: ef.RvLegacyMeta = { name: "Peer 2", figi: "BBG2", legacyIndex: 3 };
    const legacyOnly = { "bid:Peer 2:BBG2:3": "98.25" };
    const emptyLegacy = { "bid:Peer 2:BBG2:3": "" };
    const both = { ...legacyOnly, "rv:peer:1:bid": "99.5" };
    for (const [got, want] of [
      [ef.resolveRvQuote({}, "peer", 1, "bid", null, meta), f(null, false)],
      [ef.resolveRvQuote(emptyLegacy, "peer", 1, "bid", null, meta), f(null, false)],
      [ef.resolveRvQuote(emptyLegacy, "peer", 1, "bid", "99.0", meta), f(null, true)],
      [ef.resolveRvQuote(legacyOnly, "peer", 1, "bid", null, meta), f("98.25", true)],
      [ef.resolveRvQuote(legacyOnly, "index", 0, "bid", "99.0", null), f("99.0", false)],
      [ef.resolveRvQuote(both, "peer", 1, "bid", null, meta), f("99.5", true)],
    ] as const) {
      expect(got).toEqual(want);
    }
    expect(ef.setRvQuoteOverride(legacyOnly, "peer", 1, "bid", "99.5", null, meta)).toEqual({
      "rv:peer:1:bid": "99.5",
    });
    expect(ef.setRvQuoteOverride(legacyOnly, "peer", 1, "bid", "", null, meta)).toEqual({});
    expect(ef.resetRvQuoteOverride(both, "peer", 1, "bid", meta)).toEqual({});
  });

  it("computes exact scaled-decimal D409 Mid matching Python Decimal", () => {
    type Opt = string | null;
    const cases: readonly (readonly [Opt, Opt, Opt, boolean, Opt, boolean])[] = [
      ["99.0", null, "99.5", false, "99.5", false],
      ["100.1", "100.2", null, true, "100.15", true],
      ["99.25", "100.75", null, true, "100.00", true],
      ["99", "100", null, true, "99.5", true],
      ["99", "101", null, true, "100", true],
      ["1,000.25", "1,001.75", null, true, "1001.00", true],
      [".5", "1.5", null, true, "1.0", true],
      ["100.", "101.", null, true, "100.5", true],
      ["-1", "-2", null, true, "-1.5", true],
      ["-1.5", "1.5", null, true, "0.0", true],
      ["99", null, "99.5", true, null, false],
      ["99", "N/A", "99.5", true, null, false],
      ["99", ".", "99.5", true, null, false],
      ["9 9", "100", "99.5", true, null, false],
      ["99", "1,2,3.5", "99.5", true, null, false],
    ];
    for (const [bid, ask, base, overridden, mid, computed] of cases) {
      expect(ef.computeEffectiveMid(bid, ask, base, overridden)).toEqual({ mid, computed });
    }
  });
});
