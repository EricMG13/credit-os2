// Answer key (C-S3-12): FigureTile's region name can differ from `label`, so a tile inside a
// same-named card does not draw a duplicate landmark; the Figure / Table switch keeps `label`.
import { render, screen } from "@testing-library/react";
import { cp1Entry, leadProps } from "../fixtures/load";
import { FigureTile } from "./LeadFrame";

const TABLE = {
  caption: "Debt maturities, USD m",
  headers: ["Year", "Amount, USD m"],
  rows: [["2027", "1,000"]],
};

function tile(regionLabel?: string) {
  render(
    <FigureTile
      props={leadProps(cp1Entry())}
      span={6}
      label="Debt maturities"
      regionLabel={regionLabel}
      kicker="x"
      title="Debt maturities"
      source="debt maturities"
      table={TABLE}
    >
      <svg role="img" aria-label="Maturities" />
    </FigureTile>,
  );
}

describe("FigureTile regionLabel (C-S3-12)", () => {
  it("an empty regionLabel draws no named region; the switch keeps the label", () => {
    tile("");
    expect(screen.queryByRole("region", { name: "Debt maturities" })).toBeNull();
    expect(screen.getByRole("group", { name: "Debt maturities: figure or table" })).toBeTruthy();
  });

  it("without regionLabel the region is named by the label as before", () => {
    tile();
    expect(screen.getByRole("region", { name: "Debt maturities" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Debt maturities: figure or table" })).toBeTruthy();
  });
});
