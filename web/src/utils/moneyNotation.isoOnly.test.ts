import { expect, it } from "vitest";
import { unitLabel } from "../pages/connected/moneyUnits";
import { displayNumber } from "./displayNumber";

// docs/rulings/2026-11-26-money-unit-symbols.md: only an "<ISO code> millions" is money.
it("draws a three-capital unit that is not an ISO 4217 currency as a plain unit", () => {
  expect(displayNumber("5", "BTU millions", "inline")).toBe(
    displayNumber("5", "MWh millions", "inline").replace("MWh", "BTU"),
  );
  expect(displayNumber("5", "BTU millions", "inline")).toBe("5 BTU millions");
  expect(unitLabel("BTU millions")).toBe("BTU millions");
  expect(unitLabel("BTUm")).toBe("BTUm");
});

it("still draws an ISO currency as its symbol", () => {
  expect(unitLabel("GBP millions")).toBe("£m");
  expect(displayNumber("5", "CHF millions", "inline")).toBe("CHF 5m");
});
