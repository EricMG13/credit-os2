import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { LegacyVisuals } from ".";

// A CP-1 revenue and EBITDA period table whose last EBITDA is a stated gap. The reader accepts
// `Not supplied:`, `Not calculable:` and `Not applicable:` (any case); the chart must draw them all.
const HEADERS = ["Period", "Revenue", "EBITDA", "Reporting unit", "Basis and limitation"];

function draw(gap: string) {
  return render(
    <LegacyVisuals
      output={{
        charts: [{ title: "Revenue and EBITDA", table: 20, unit: "USD millions", columns: [1, 2] }],
      }}
      sections={[
        {
          blocks: [
            {
              type: "table",
              line: 20,
              headers: HEADERS,
              rows: [
                { cells: ["FY2024", "1,100", "280", "USD millions", "Reported."], line: 22 },
                { cells: ["FY2025", "1,200", gap, "USD millions", "Reported."], line: 23 },
              ],
            },
          ],
        },
      ]}
      evidenceHref={(line) => `#line-${String(line)}`}
    />,
  );
}

it.each([
  "Not supplied: not stated",
  "Not calculable: negative EBITDA",
  "not applicable: no EBITDA reported",
])("draws a period table whose EBITDA cell reads %s", (gap) => {
  draw(gap);
  expect(screen.getByRole("figure", { name: "Revenue and EBITDA" })).toBeInTheDocument();
  expect(screen.queryByText(/cannot be read as a number/)).toBeNull();
});
