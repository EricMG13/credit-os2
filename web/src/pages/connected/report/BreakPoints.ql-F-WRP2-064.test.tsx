// T-WRP2-064-B03 (D-WRP2-103). Synthetic CP-2A `Break points` table in the shape of the one read in
// leads/cp2aReal.test.tsx (a module-written table whose decline column is headed in percent), drawn
// through the Downside lead. Here the cells are bare numbers: the header states the unit.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { DownsideLead } from "./leads/cp2a";
import { bottomLine, leadProps, tableSection } from "./leads/lead.fixture";
import { entry, table } from "./overview/rows.fixture";

afterEach(cleanup);

describe("F-WRP2-064", () => {
  it("a percent headed column reads bare values as percent", () => {
    const breaks = table(
      70,
      ["Condition", "EBITDA decline, %"],
      [
        ["A", "0.8"],
        ["B", "1"],
      ],
    );
    const module = entry(
      "CP-2A",
      [],
      [...bottomLine("Stress breaks leverage first."), tableSection("Break points", breaks)],
    );

    render(<DownsideLead {...leadProps(module)} />);

    const ladder = screen.getByRole("region", { name: "EBITDA break points" });
    const chart = within(ladder).getByRole("img");
    // As written, 0.8 and 1 under a percent header are 0.8% and 1%: 0.008 and 0.01 of EBITDA.
    expect(chart).toHaveAccessibleName(/: A 0\.8%, B 1%\.?$/);
    expect(
      [...chart.querySelectorAll("[data-decline]")].map((bar) => bar.getAttribute("data-decline")),
    ).toEqual(["0.008", "0.01"]);
  });
});
