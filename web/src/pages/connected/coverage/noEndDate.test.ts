import { noEndDateIssuers } from "./noEndDate";
import { build } from "./replyFixture";

const base = build(["a"], []).periodGroups;
if (!base) throw new Error("fixture has no period groups");

describe("noEndDateIssuers", () => {
  it("orders by name then key and keeps one entry per issuer", () => {
    const leftOut = [
      { issuer: "q", name: "Same", period: null, reason: "end date not stated" },
      { issuer: "p", name: "Same", period: null, reason: "end date not stated" },
      { issuer: "p", name: "Same", period: "FY1", reason: "end date not stated" },
    ];
    expect(noEndDateIssuers({ ...base, leftOut })).toEqual([
      { key: "p", name: "Same" },
      { key: "q", name: "Same" },
    ]);
  });
});
