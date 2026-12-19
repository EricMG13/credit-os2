import { describe, expect, it } from "vitest";
import { entry, section, table } from "../../overview/rows.fixture";
import { interestCover } from "./foundationData";

describe("interest cover: a stated-gap row's unit", () => {
  it("does not break the one-unit check; stated years draw and the gap year stays a gap", () => {
    const cover = interestCover(
      entry(
        "CP-1",
        [],
        [
          section(
            "Chart data: interest cover",
            10,
            table(
              11,
              ["Period", "EBITDA / cash interest", "Reporting unit", "Basis and limitation"],
              [
                ["FY2023", "3.1x", "x", "b"],
                ["FY2024", "Not supplied: interest not disclosed", "n/a", "b"],
                ["FY2022", "2.9", "x", "b"],
              ],
            ),
          ),
        ],
      ),
    );
    expect(cover?.unit).toBe("x");
    expect(cover?.values.map((v) => [v.label, v.cell?.kind])).toEqual([
      ["FY2022", "number"],
      ["FY2023", "number"],
      ["FY2024", "gap"],
    ]);
  });
});
