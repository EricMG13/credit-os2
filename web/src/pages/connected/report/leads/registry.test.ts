import { expect, it } from "vitest";
import { leadFor } from "./index";

it("registers a lead for each Sources, Financials and Validation and decision module this package owns", () => {
  for (const code of [
    "CP-0",
    "CP-1",
    "CP-1B",
    "CP-1C",
    "CP-1D",
    "CP-MODEL",
    "CP-L10",
    "CP-5",
    "CP-6",
  ])
    expect(leadFor(code), code).toBeTypeOf("function");
});

it("registers Evidence validation on a fixed template", () => {
  expect(leadFor("CP-5")?.slots?.map(({ title }) => title)).toEqual([
    "Clearance",
    "Remediation",
    "Support and contradiction map",
    "Findings",
  ]);
});

it("registers Committee decision on a fixed template", () => {
  expect(leadFor("CP-6")?.slots?.map(({ title }) => title)).toEqual([
    "Committee stance",
    "Challenged points",
    "Findings",
    "Portfolio limits",
    "Decision and watch",
  ]);
});

it("registers Short snapshot on fixed slots and keeps Credit Screening on its own lead", () => {
  expect(leadFor("CP-L10")?.slots?.map(({ title }) => title)).toEqual([
    "Key figures",
    "Change screen",
    "Findings",
  ]);
  expect(leadFor("CP-L10", "custom")).toBe(leadFor("CP-L10"));
  expect(leadFor("CP-L10", "credit_screening")?.slots).toBeUndefined();
  expect(leadFor("CP-L10", "credit_screening")).not.toBe(leadFor("CP-L10"));
  expect(leadFor("CP-6", "credit_screening")).toBe(leadFor("CP-6"));
});
