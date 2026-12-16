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
        '"new-issue|1":"99","bid:tlb":"99","figi:tlb":"BBG","rating:tlb":"B1","ask:tlb":"100"}',
    );
    expect(ef.countTextOverrides(mixed)).toBe(6);
    expect(ef.clearManagedTextOverrides(mixed)).toEqual({
      "ask:tlb": "100",
      "bid:tlb": "99",
      "figi:tlb": "BBG",
      "rating:tlb": "B1",
    });
    const editCases: readonly (readonly [Record<string, string>, boolean])[] = [
      [{}, false],
      [{ "bid:tlb": "", oid: "  " }, false],
      [jp('{"__proto__":"x"}'), false],
      [{ "profile:company": "" }, true],
      [{ "narrative:businessDescription": "" }, true],
      [{ "catalyst:event:0:date": "" }, true],
      [{ "transaction|0": "" }, true],
      [{ "new-issue|1": "" }, true],
      [{ "bid:tlb": "99" }, true],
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
  });
});
