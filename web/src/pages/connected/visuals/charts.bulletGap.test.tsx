import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LegacyVisuals } from ".";

/** A bullet row whose Threshold cell is a stated gap keeps the module's own words. */
function bullet(threshold: string) {
  const { container } = render(
    <LegacyVisuals
      output={{
        charts: [
          {
            title: "Covenants",
            table: 20,
            kind: "bullet",
            label: [0],
            current: 2,
            threshold: 1,
            direction: 4,
          },
        ],
      }}
      sections={[
        {
          blocks: [
            {
              type: "table",
              line: 20,
              headers: [
                "Test",
                "Threshold",
                "Current",
                "Headroom",
                "Direction",
                "Reporting unit",
                "Basis and limitation",
              ],
              rows: [
                { cells: ["Net leverage", "5.0", "4.2", "0.8", "Maximum", "x", "Agreement."] },
                {
                  cells: [
                    "Interest cover",
                    threshold,
                    "3.10",
                    "No test",
                    "Minimum",
                    "x",
                    "Agreement.",
                  ],
                },
              ],
            },
          ],
        },
      ]}
      evidenceHref={(line) => `#line-${String(line)}`}
    />,
  );
  return container.querySelector("figure")?.textContent ?? "";
}

/** The threshold sentence the chart draws for the row whose threshold is a stated gap. */
function thresholdLine(threshold: string) {
  bullet(threshold);
  const spans = [...document.querySelectorAll("figure span")];
  return spans.find((span) => span.textContent.includes("Threshold"))?.textContent.trim() ?? "";
}

/** The visible sub-label of the Interest cover row (gap threshold) and of the Net leverage row (5.0). */
function subLabels(threshold: string) {
  bullet(threshold);
  return [...document.querySelectorAll("figure [data-sub]")].map((n) => n.textContent.trim());
}

describe("a bullet row's sub-label", () => {
  it.each([
    "Not calculable: credit_agreement.pdf page 112",
    "Not applicable: no maintenance covenant (Facility agreement, page 112)",
    "Not supplied: credit_agreement.pdf page 112",
  ])("carries no reason, citation or unit for the gap %s", (cell) => {
    const subs = subLabels(cell).join(" | ");
    expect(subs).toContain("Minimum");
    expect(subs).not.toMatch(/\.pdf|page|112|Facility|maintenance|Not (calculable|applicable)/i);
    expect(subs).not.toContain("Minimum x");
  });

  it("still shows a stated value exactly as written", () => {
    expect(subLabels("Not calculable: x")).toContain("Maximum 5.0x");
  });
});

describe("a bullet row whose threshold is a stated gap", () => {
  it.each([
    [
      "Not applicable: no maintenance covenant",
      "Threshold not applicable: no maintenance covenant",
    ],
    ["Not calculable: EBITDA negative", "Threshold not calculable: EBITDA negative"],
    ["not applicable: lower case", "Threshold not applicable: lower case"],
  ])("states %s as the module wrote it", (cell, expected) => {
    const text = bullet(cell);
    expect(text).toContain(expected);
    expect(text).not.toContain("Threshold not supplied");
  });

  it("draws a cited reason without its citation", () => {
    const text = thresholdLine(
      "Not applicable: no maintenance covenant (Facility agreement, page 112)",
    );
    expect(text.endsWith("Threshold not applicable: no maintenance covenant")).toBe(true);
  });

  it("says the reason is in Evidence when the reason is only a citation", () => {
    const text = thresholdLine("Not calculable: credit_agreement.pdf page 112");
    expect(text.endsWith("Threshold not calculable; the reason is recorded in Evidence.")).toBe(
      true,
    );
  });

  it("keeps Not supplied: as Threshold not supplied", () => {
    expect(bullet("Not supplied: x")).toContain("Threshold not supplied");
  });
});
