// Answer key S3-T4a, ruling G-29 (Financial foundation cash conversion, after S7's reader).
// Northbridge synthetic run, as of 2025-03-31. Visible text and roles only; the implementer does
// not edit this file.
import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { northbridge, renderModulePage, textOf } from "./answerKey.fixture";

afterEach(cleanup);

function cashConversion() {
  renderModulePage("CP-1", "Financial foundation", northbridge("CP-1"));
  return textOf(screen.getByRole("region", { name: "Cash conversion" }));
}

describe("G-29 cash conversion first level", () => {
  it("G-29 FY24: the first level reads $500m, labelled Reported EBITDA", () => {
    const text = cashConversion();
    expect(text).toMatch(/Reported EBITDA\s*\$500m|\$500m\s*Reported EBITDA/);
  });

  it("G-29 FY23: the first level reads $410m, labelled Adjusted EBITDA", () => {
    const text = cashConversion();
    expect(text).toMatch(/Adjusted EBITDA\s*\$410m|\$410m\s*Adjusted EBITDA/);
  });

  it("G-29 no first level reads 'not supplied' where Reported EBITDA is written", () => {
    expect(cashConversion()).not.toMatch(/Reported EBITDA[^$]{0,40}not supplied/i);
  });

  it("G-29 no step is added to make FY24's bridge reach $275m", () => {
    expect(cashConversion()).not.toContain("$275m");
  });
});
