// @vitest-environment jsdom
import { fireEvent, render, screen, within, cleanup } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LegacyVisuals } from ".";

/** A bullet row whose Threshold cell is a stated gap keeps the module's own words. */
function bullet(threshold: string, evidenceColumn = false, linkedEvidence = true) {
  const columnOffset = evidenceColumn ? 1 : 0;
  const evidenceCell = evidenceColumn ? ["agreement.pdf"] : [];
  const evidenceHeader = evidenceColumn ? ["Evidence"] : [];
  const { container } = render(
    <LegacyVisuals
      output={{
        charts: [
          {
            title: "Covenants",
            table: 20,
            kind: "bullet",
            label: [0],
            current: 2 + columnOffset,
            threshold: 1 + columnOffset,
            direction: 4 + columnOffset,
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
                ...evidenceHeader,
                "Threshold",
                "Current",
                "Headroom",
                "Direction",
                "Reporting unit",
                "Basis and limitation",
              ],
              rows: [
                {
                  cells: [
                    "Net leverage",
                    ...evidenceCell,
                    "5.0",
                    "4.2",
                    "0.8",
                    "Maximum",
                    "x",
                    "Agreement.",
                  ],
                },
                {
                  cells: [
                    "Interest cover",
                    ...evidenceCell,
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
      evidenceHref={linkedEvidence ? (line) => `#line-${String(line)}` : undefined}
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

it("screens cited stated gaps from the figure's Table view while retaining numeric thresholds", () => {
  bullet("Not calculable: credit_agreement.pdf page 112");
  const figure = screen.getByRole("figure", { name: "Covenants" });
  fireEvent.click(within(figure).getByRole("button", { name: "Table" }));
  const text = figure.textContent;
  expect(text).toContain("5.0");
  expect(text).not.toMatch(/credit_agreement\.pdf|page 112/);
});

it("screens the source Threshold column after the Evidence column is hidden", () => {
  bullet("Not calculable: credit_agreement.pdf page 112", true);
  const figure = screen.getByRole("figure", { name: "Covenants" });
  fireEvent.click(within(figure).getByRole("button", { name: "Table" }));
  const text = figure.textContent;
  expect(within(figure).getByRole("cell", { name: /^5\.0$/ })).toBeTruthy();
  expect(within(figure).queryByRole("columnheader", { name: /^Evidence$/ })).toBeNull();
  expect(
    within(figure).getByRole("cell", {
      name: "Not calculable; the reason is recorded in Evidence.",
    }),
  ).toBeTruthy();
  expect(text).not.toMatch(/credit_agreement\.pdf|page 112/);
});

it("screens a cited reason when its stated-gap cell wraps across lines", () => {
  const cell = "Not calculable: EBITDA\nnegative (credit_agreement.pdf page 112)";
  const text = bullet(cell);
  expect(text).toContain("Threshold not calculable: EBITDA");
  expect(text).not.toMatch(/credit_agreement\.pdf|page 112/);
  cleanup();
  bullet(cell);
  const figure = screen.getByRole("figure", { name: "Covenants" });
  fireEvent.click(within(figure).getByRole("button", { name: "Table" }));
  expect(
    within(figure).getByRole("cell", { name: /Not calculable: EBITDA\s+negative/ }),
  ).toBeTruthy();
  expect(figure.textContent).not.toMatch(/credit_agreement\.pdf|page 112/);
});

it("keeps the authored threshold in standalone tables without an Evidence drawer", () => {
  bullet("Not calculable: credit_agreement.pdf page 112", false, false);
  const figure = screen.getByRole("figure", { name: "Covenants" });
  fireEvent.click(within(figure).getByRole("button", { name: "Table" }));
  expect(
    within(figure).getByRole("cell", { name: "Not calculable: credit_agreement.pdf page 112" }),
  ).toBeTruthy();
});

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
