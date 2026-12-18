import { describe, expect, it } from "vitest";
import { entry, section, table } from "../overview/rows.fixture";
import { readBridge } from "./earningsQualityData";

const HEAD = [
  "Step",
  "Amount",
  "Basis",
  "Supported / Challenged / Rejected",
  "Cumulative EBITDA",
  "Evidence ID",
];

function bridgeWith(change: string) {
  return entry(
    "CP-1D",
    [],
    [
      section(
        "T1D.4 Quality-Adjusted EBITDA Bridge",
        10,
        table(12, HEAD, [
          ["Starting EBITDA", "USD 100m", "Inherited", "Supported", "USD 100m", "E1"],
          ["Remove add-back", change, "Recurrent", "Rejected", "USD 30m", "E2"],
          ["Analytical EBITDA", "USD 30m", "Closing", "Supported", "USD 30m", "E3"],
        ]),
      ),
    ],
  );
}

describe("explicit bridge minus sign", () => {
  it("reads the U+2212 minus exactly as the hyphen minus", () => {
    const hyphen = readBridge(bridgeWith("-USD 70m"));
    expect(hyphen.state).toBe("ready");
    const typographic = readBridge(bridgeWith("\u2212USD 70m"));
    expect(typographic).toEqual(hyphen);
  });
});
