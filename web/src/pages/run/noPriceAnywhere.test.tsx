// WEBAPP-Q-009 (ruling 2026-12-16, coverage/F-5): no price, spend or cap figure on Start, Review &
// Submit or Run activity, in any state the fixture draws. Expected: nothing price-like is drawn.
import { screen } from "@testing-library/react";
import { fixture, showFixture } from "./test-helpers";
import { pricesDrawn, priceMatches } from "./noPrice.testkit";

describe("the price pattern itself", () => {
  it.each([
    "Cap $20 · est. cost $14",
    "Spent $8.4 of $30 cap",
    "Budget $30",
    "USD 7.40",
    "Spending cap",
  ])("catches %s", (text) => {
    expect(priceMatches(text)).not.toEqual([]);
  });
  it.each(["no-cost test", "Capital structure", "Run limit reached"])("lets %s through", (text) => {
    expect(priceMatches(text)).toEqual([]);
  });
  it("flags Market cap (cap is a price word)", () => {
    expect(priceMatches("Market cap rank")).toEqual(["cap"]);
  });
});

const drafts = (fixture.params["/run/start/:draft"] ?? []).map((p) => p["draft"]);
const runs = (fixture.params["/run/activity/:run"] ?? []).map((p) => p["run"]);

describe("Fixture run-start pages (/run/start/:draft); the connected Review is covered in ReviewStep.cost.audit", () => {
  it("the start entry draws no price, spend or cap", () => {
    showFixture("/run/start");
    expect(pricesDrawn()).toEqual([]);
  });

  it.each(drafts)("%s: no price, spend or cap", (draft) => {
    showFixture(`/run/start/${String(draft)}`);
    expect(screen.getAllByRole("heading").length).toBeGreaterThan(0);
    expect(pricesDrawn()).toEqual([]);
  });
});

describe("Run activity", () => {
  it.each(runs)("%s: no price, spend or cap", (id) => {
    showFixture(`/run/activity/${String(id)}`);
    expect(screen.getAllByRole("heading").length).toBeGreaterThan(0);
    expect(pricesDrawn()).toEqual([]);
  });

  it("the Runs index draws no price, spend or cap", () => {
    showFixture("/run/runs");
    expect(pricesDrawn()).toEqual([]);
  });
});
