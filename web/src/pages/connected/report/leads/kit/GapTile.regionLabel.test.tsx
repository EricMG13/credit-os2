// GapTile's region name can differ from `label`, like FigureTile's (C-S3-12): inside a BentoCard of
// the same name the tile blanks it rather than draw a duplicate landmark.
import { render, screen } from "@testing-library/react";
import { GapTile } from "./LeadFrame";

function tile(regionLabel?: string) {
  render(
    <GapTile span={6} label="Debt maturities" regionLabel={regionLabel} kicker="Debt maturities">
      The maturity ladder is not published.
    </GapTile>,
  );
}

describe("GapTile regionLabel", () => {
  it("an empty regionLabel draws no region named by the label", () => {
    tile("");
    expect(screen.queryByRole("region", { name: "Debt maturities" })).toBeNull();
    expect(screen.getByText("The maturity ladder is not published.")).toBeTruthy();
  });

  it("without regionLabel the region is named by the label as before", () => {
    tile();
    expect(screen.getByRole("region", { name: "Debt maturities" })).toBeTruthy();
  });
});
