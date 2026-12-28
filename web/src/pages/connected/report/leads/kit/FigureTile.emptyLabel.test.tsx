// A FigureTile with `regionLabel=""` names no region: the section carries no `aria-label` attribute at all.
import { render } from "@testing-library/react";
import { cp1Entry, leadProps } from "../fixtures/load";
import { FigureTile } from "./LeadFrame";

describe("FigureTile empty regionLabel", () => {
  it("renders no aria-label attribute on the tile", () => {
    const { container } = render(
      <FigureTile
        props={leadProps(cp1Entry())}
        span={6}
        label="Debt maturities"
        regionLabel=""
        kicker="x"
        title="Debt maturities"
        source="debt maturities"
      >
        <svg role="img" aria-label="Maturities" />
      </FigureTile>,
    );
    expect(container.querySelector("section.cs-report-tile")?.hasAttribute("aria-label")).toBe(
      false,
    );
  });
});
