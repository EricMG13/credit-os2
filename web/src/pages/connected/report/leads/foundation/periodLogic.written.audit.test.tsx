// E-RP-08 (S8.1 review): compact labels are applied at draw sites only. Period logic, the data the
// tiles read and the trace drawer keep the written label (the reviewer's probes: withUnstated on
// written two-digit labels, Segments' drawn period, the drawer's written gap line).
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { periodLabel } from "@/utils/periodLabel";
import { statedPeriod } from "@/pages/connected/report/leads/kit/tables";
import { segmentPeriods } from "@/pages/connected/report/leads/foundation/segmentsGeometry";
import { segmentView } from "@/pages/connected/report/leads/foundation/foundationData";
import { withUnstated } from "@/pages/connected/report/leads/foundation/periodsData";
import { cp1Entry, leadProps } from "../fixtures/load";
import { entry, section, table } from "../../overview/rows.fixture";
import { setCell } from "../fixtures/mutations";
import { sourcesText } from "../fixtures/sourceNote";
import { MaturityTile } from "./Maturity";
import { SegmentsTile } from "./Segments";

afterEach(cleanup);

const SCHEDULE = "Segment schedule";

/** The accepted handoff's eight schedule rows, the first four under `first`, the rest under `second`. */
function renamed(first: string, second: string) {
  let data = cp1Entry();
  for (const row of [0, 1, 2, 3]) data = setCell(data, SCHEDULE, row, "Period", first);
  for (const row of [4, 5, 6, 7]) data = setCell(data, SCHEDULE, row, "Period", second);
  return data;
}

describe("Segments reads the written period and draws its compact form", () => {
  it("a pro forma date beside the dated period: the drawn period is the written logic's choice", () => {
    const data = renamed("PF 2024-09-30", "2024-09-30");
    const view = segmentView(data);
    const chosen = view && segmentPeriods(view)?.drawn;
    expect(chosen).toBeDefined();
    render(<SegmentsTile lead={leadProps(data)} />);
    const tile = screen.getByRole("region", { name: "Segments" });
    expect(tile.textContent).toContain(`Segments \u00b7 $m, ${periodLabel(chosen ?? "")}`);
    // The dated reported period, not the pro forma one, is what the bars draw.
    expect(chosen).toBe("2024-09-30");
  });
});

describe("withUnstated on written two-digit labels", () => {
  it("FY23, FY25 written by the module: no unstated slot added (base behaviour)", () => {
    const periods = ["FY23", "FY25"].map((l) => statedPeriod(l));
    const out = withUnstated(periods);
    expect(out.map((p) => p.label)).toEqual(["FY23", "FY25"]);
  });
});

describe("the trace drawer and data attributes keep the written period", () => {
  it("reads FY2026: ... in the drawer and the gap key, while the axis draws FY26", () => {
    const data = entry(
      "CP-1",
      [{ title: "Debt maturities", table: 10, unit: "US$m", columns: [1] }],
      [
        section(
          "Chart data: debt maturities",
          9,
          table(
            10,
            ["Period", "Debt maturing", "Reporting unit", "Basis and limitation"],
            [
              ["FY2025", "100", "US$m", "Unaudited."],
              ["FY2026", "Not supplied: refinancing terms pending", "US$m", "Unaudited."],
              ["FY2027", "300", "US$m", "Unaudited."],
            ],
          ),
        ),
      ],
    );
    render(<MaturityTile lead={leadProps(data)} />);
    const tile = screen.getByRole("region", { name: "Debt maturities" });
    expect(sourcesText(tile)).toContain("FY2026: refinancing terms pending.");
    expect(sourcesText(tile)).not.toContain("FY26:");
    expect(
      [...tile.querySelectorAll("[data-gap]")].map((el) => el.getAttribute("data-gap")),
    ).toEqual(["FY2026: Not supplied: refinancing terms pending"]);
    expect([...tile.querySelectorAll("svg text")].map((el) => el.textContent)).toEqual(
      expect.arrayContaining(["FY25", "FY26", "FY27"]),
    );
  });
});

describe("the Segments drawer note keeps the written periods", () => {
  it("names the drawn and undrawn periods as the schedule wrote them", () => {
    const data = renamed("H1 2024", "2024-09-30");
    render(<SegmentsTile lead={leadProps(data)} />);
    const tile = screen.getByRole("region", { name: "Segments" });
    expect(sourcesText(tile)).toContain(
      "Bars show 2024-09-30. The schedule also states H1 2024; it is in the table view.",
    );
  });
});
