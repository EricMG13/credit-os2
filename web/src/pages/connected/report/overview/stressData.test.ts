import { expect, it } from "vitest";
import { downsidePanels } from "./stressData";
import { entry, section, table } from "./rows.fixture";

it("reads T2DS.1 by tableId under a reworded heading for overview stress bars and ignores T2DS.10", () => {
  const scenariosTable = {
    ...table(
      96,
      ["Scenario ID", "Name", "EBITDA decline s", "Cash-interest increase k"],
      [
        ["s00", "Control", "0", "0"],
        ["s01", "Cost shock", "0.1 (10%)", "0"],
      ],
    ),
    tableId: "T2DS.1",
  };
  const made = entry(
    "CP-2A",
    [],
    [
      section("Scenarios", 95, scenariosTable),
      section(
        "T2DS.4 Stressed flows and metrics",
        105,
        table(106, ["Metric", "s00", "s01", "Source"], [["Net leverage (x)", "4.0", "5.2", "F"]]),
      ),
    ],
  );
  const read = downsidePanels(made);
  expect(read?.cases).toEqual([
    { id: "s00", name: "Control", control: true },
    { id: "s01", name: "Cost shock", control: false },
  ]);
  expect(read?.panels[0]?.cells.map((cell) => cell.value)).toEqual([4, 5.2]);
  expect(read?.assumptions).toEqual([
    "Control: the case with no shock applied.",
    "Cost shock: EBITDA decline 10%, cash interest increase 0%.",
  ]);

  scenariosTable.tableId = "T2DS.10";
  const collision = downsidePanels(made);
  expect(collision?.cases).toEqual([
    { id: "s00", name: "Case 1", control: false },
    { id: "s01", name: "Case 2", control: false },
  ]);
});

it("keeps legacy T2DS.1 heading lookup working without tableId", () => {
  const legacy = entry(
    "CP-2A",
    [],
    [
      section(
        "T2DS.1 Scenarios",
        95,
        table(
          96,
          ["Scenario ID", "Name", "EBITDA decline s", "Cash-interest increase k"],
          [
            ["s00", "Control", "0", "0"],
            ["s01", "Demand stress", "0.2 (20%)", "0"],
          ],
        ),
      ),
      section(
        "T2DS.4 Stressed flows and metrics",
        105,
        table(106, ["Metric", "s00", "s01", "Source"], [["Net leverage (x)", "3.5", "4.8", "F"]]),
      ),
    ],
  );
  const read = downsidePanels(legacy);
  expect(read?.cases.map(({ name }) => name)).toEqual(["Control", "Demand stress"]);
});
