// E-RP-08 (redo D-1): the maturity wall draws a compact period; the written label stays the key.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { StructureRow } from "./StructureRow";
import { entry, rowProps, section, table } from "./rows.fixture";

afterEach(cleanup);

const wallEntry = (rows: string[][]) =>
  entry(
    "CP-1",
    [{ title: "Debt maturities", table: 10, unit: "US$m", columns: [1] }],
    [
      section(
        "Chart data: debt maturities",
        9,
        table(10, ["Period", "Debt maturing", "Reporting unit", "Basis and limitation"], rows),
      ),
    ],
  );

const drawnTexts = (root: Element) =>
  [...root.querySelectorAll("text, tspan")].map((node) => node.textContent.trim());

it("draws the wall's years as FY26, FY27, FY28 and a later bucket as FY30+", () => {
  render(
    <StructureRow
      {...rowProps([
        wallEntry([
          ["FY2026", "500", "US$m", ""],
          ["FY2027", "Not supplied: the schedule stops here", "US$m", ""],
          ["FY2028", "1,250", "US$m", ""],
          ["FY2030 onward", "300", "US$m", ""],
        ]),
      ])}
    />,
  );
  const wall = screen.getByRole("region", { name: "Maturity wall" });
  const drawn = drawnTexts(wall);
  expect(drawn).toEqual(expect.arrayContaining(["FY26", "FY27", "FY28", "FY30+"]));
  expect(drawn.filter((text) => /^FY20\d\d/.test(text))).toEqual([]);
  // The module's reason keeps the written period, as in the trace drawer.
  expect(wall.textContent).toContain("FY2027: the schedule stops here.");
  // The written period stays the mark's key (and so its trace), never changed by the display.
  expect(wall.querySelector('[data-bar="FY2026"]')).not.toBeNull();
});

it("draws a label the formatter cannot parse as written", () => {
  render(
    <StructureRow
      {...rowProps([
        wallEntry([
          ["FY2026", "500", "US$m", ""],
          ["Thereafter", "300", "US$m", ""],
        ]),
      ])}
    />,
  );
  const wall = screen.getByRole("region", { name: "Maturity wall" });
  expect(drawnTexts(wall)).toEqual(expect.arrayContaining(["FY26", "Thereafter"]));
});
