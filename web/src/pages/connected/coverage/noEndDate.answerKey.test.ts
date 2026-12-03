// S6-B0 K4a: the issuers left out only for "end date not stated" (plan §3.8, §6 K4a item 7).
// Reasons as the desk writes them: react_frontend/coverage_periods.py:20 ("end date not stated"), :81
// ("period kind not recognised").
import { noEndDateIssuers } from "./noEndDate";
import { build } from "./replyFixture";

const base = build(["a", "b"], []).periodGroups;
if (!base) throw new Error("fixture has no period groups");
const NO_END = "end date not stated";

describe("noEndDateIssuers answer key", () => {
  it("1. lists issuers with a no-end-date entry and in no group, by name then key", () => {
    const groups = {
      ...base,
      leftOut: [
        { issuer: "z", name: "Issuer Z", period: "FY2024", reason: NO_END },
        { issuer: "y", name: "Issuer Y", period: null, reason: NO_END },
        { issuer: "z", name: "Issuer Z", period: "FY2023", reason: NO_END },
        { issuer: "k", name: "Issuer K", period: "FY2024", reason: "period kind not recognised" },
        { issuer: "a", name: "Issuer A", period: "LTM", reason: NO_END }, // a is a member of the group
      ],
    };
    expect(noEndDateIssuers(groups)).toEqual([
      { key: "y", name: "Issuer Y" },
      { key: "z", name: "Issuer Z" },
    ]);
  });

  it("2. is empty with nothing left out, and with no groups at all", () => {
    expect(noEndDateIssuers({ ...base, leftOut: [] })).toEqual([]);
    expect(noEndDateIssuers(undefined)).toEqual([]);
  });
});
