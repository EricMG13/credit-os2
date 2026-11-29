import { expect, it } from "vitest";
import { TEMPLATE } from "./goldenFixtures";
import {
  hasModuleOptions,
  hasNonDefaultValuation,
  readModuleOptions,
  readValuation,
  sendableModuleOptions,
  sendableValuation,
} from "./valuation";

it("reads a missing valuation as the service's default", () => {
  expect(sendableValuation(readValuation(undefined))).toEqual({
    peer_source: "cp_dr_public",
    basis: "auto",
    issuer_market: {
      market_cap_m: "",
      net_debt_m: "",
      ev_m: "",
      ebitda_basis: "LTM",
      as_of: "",
      source: "",
    },
    peers: [],
    precedents: [],
    user_multiple: { value: "", basis: "LTM", rationale: "" },
  });
});

it("sends a list of named peers without figures typed before the switch", () => {
  const form = {
    ...readValuation({ peer_source: "user_list" }),
    peers: [
      { name: " A ", ticker: "A", ev_m: "5" },
      { name: "", ticker: "" },
    ],
  };
  expect(sendableValuation(form).peers).toEqual([
    { name: "A", ticker: "A", ev_m: "", ebitda_m: "", as_of: "", source: "" },
  ]);
});

it("sends no choice for a module the pathway does not run", () => {
  const form = readModuleOptions({ cp3_mode: "clo_screening", cp6_deep_debate: true });
  expect(sendableModuleOptions(form, { cp3: false, cp6: false })).toEqual({
    cp3_mode: "",
    cp6_deep_debate: false,
  });
  expect(sendableModuleOptions(form, { cp3: true, cp6: true })).toEqual({
    cp3_mode: "clo_screening",
    cp6_deep_debate: true,
  });
});

it("recognises default vs non-default valuation and carried module options", () => {
  expect(hasNonDefaultValuation(readValuation(undefined))).toBe(false);
  expect(hasNonDefaultValuation(readValuation(TEMPLATE.valuation))).toBe(false);
  expect(hasNonDefaultValuation(readValuation({ peer_source: "none" }))).toBe(true);
  expect(hasNonDefaultValuation(readValuation({ basis: "blend" }))).toBe(true);
  expect(hasNonDefaultValuation(readValuation({ peers: [{ name: "Peer A" }] }))).toBe(true);
  expect(hasNonDefaultValuation(readValuation({ precedents: [{ target: "Target A" }] }))).toBe(
    true,
  );
  expect(hasNonDefaultValuation(readValuation({ issuer_market: { ev_m: "5000" } }))).toBe(true);
  expect(hasNonDefaultValuation(readValuation({ issuer_market: { ebitda_basis: "NTM" } }))).toBe(
    true,
  );
  expect(hasNonDefaultValuation(readValuation({ user_multiple: { value: "8.5" } }))).toBe(true);
  expect(hasNonDefaultValuation(readValuation({ user_multiple: { basis: "NTM" } }))).toBe(true);

  expect(hasModuleOptions(undefined, { cp3: true, cp6: true })).toBe(false);
  expect(hasModuleOptions([], { cp3: true, cp6: true })).toBe(false);
  expect(hasModuleOptions({ cp3_mode: "", cp6_deep_debate: false }, { cp3: true, cp6: true })).toBe(
    true,
  );
  expect(
    hasModuleOptions({ cp3_mode: "", cp6_deep_debate: false }, { cp3: false, cp6: false }),
  ).toBe(false);
});
