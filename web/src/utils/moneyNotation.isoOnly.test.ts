import { afterEach, expect, it, vi } from "vitest";
import { unitLabel } from "../pages/connected/moneyUnits";
import { displayNumber } from "./displayNumber";
import { currencySymbol, moneyCode } from "./moneyNotation";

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

it("keeps CNH, a desk code Intl omits, as money", () => {
  expect(moneyCode("CNH millions")).toBe("CNH");
  expect(currencySymbol("CNH")).toBe("CNH");
  expect(displayNumber("5", "CNH millions", "inline")).toBe("CNH 5m");
  expect(moneyCode("BTU millions")).toBeUndefined();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
});

it("loads and falls back to any three-capital code when Intl.supportedValuesOf is missing", async () => {
  vi.stubGlobal("Intl", { ...Intl, supportedValuesOf: undefined, NumberFormat: Intl.NumberFormat });
  vi.resetModules();
  const mod = await import("./moneyNotation");
  expect(mod.moneyCode("GBP millions")).toBe("GBP");
  expect(mod.moneyCode("BTU millions")).toBe("BTU");
});
