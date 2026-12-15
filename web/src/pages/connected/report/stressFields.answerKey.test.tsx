import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry } from "../publishedReport";
import { Downside, downsideView } from "./Downside";
import { AssumptionsByCase } from "./ForecastAssumptions";
import { ForecastPlanningGrid } from "./ForecastPlanningGrid";
import { driverTable, planningGrid } from "./forecastDrivers";
import { StressRow } from "./overview/StressRow";
import { downsideNotes, downsidePanels } from "./overview/stressData";
import { entry as moduleEntry, rowProps, section, table } from "./overview/rows.fixture";

afterEach(cleanup);

/* The answer key of .superpowers/sdd/stress-display/plan.md (revision 2), rows A1-A9, B1-B4, C1-C4, D1-D6. */

const BASE_HEADERS = [
  "Scenario ID",
  "Name",
  "EBITDA decline s",
  "Cash-interest increase k",
  "Anchor",
  "What the assumption leaves out",
  "Category",
  "Confidence",
];
const SCHEDULED = "Scheduled Part g";

/** A control and one stress case; `scheduled` of undefined leaves the column out. */
function rows(decline: string, increase: string, scheduled?: string) {
  const withColumn = (cells: string[], value: string) =>
    scheduled === undefined ? cells : [...cells, value];
  return [
    withColumn(["c", "Observed period", "0", "0", "LTM", "", "", ""], "0"),
    withColumn(
      ["a", "Cost and rate shock", decline, increase, "Stress", "Funding", "AI", "Medium"],
      scheduled ?? "",
    ),
  ];
}

function downsideEntry(
  decline: string,
  increase: string,
  scheduled?: string,
  headers: string[] = scheduled === undefined ? BASE_HEADERS : [...BASE_HEADERS, SCHEDULED],
): OutputEntry {
  const results = table(
    20,
    ["Metric", "a", "c", "Source"],
    [
      ["Free cash flow (USD millions)", "50.00", "62.00", "Filing p.1"],
      ["Interest cover (x)", "1.00", "1.70", "Filing p.2"],
    ],
  );
  const made = moduleEntry(
    "CP-2A",
    [],
    [
      section("T2DS.1 Scenarios", 2, table(3, headers, rows(decline, increase, scheduled))),
      section("T2DS.4 Stressed flows and metrics", 19, results),
    ],
  );
  return made;
}

function drawnAssumptions(entry: OutputEntry) {
  const data = downsideView(entry);
  if (!data) throw new Error("the scenario matrix was rejected");
  render(<Downside data={data} href={(line) => `#evidence/${String(line)}`} />);
  const tile = screen.getByRole("region", { name: "Downside scenarios" });
  const row = within(tile).getByRole("row", { name: /^Assumptions/ });
  return within(row)
    .getAllByRole("cell")
    .map((cell) => cell.textContent);
}

const STRESS = (lines: string) => `EBITDA decline 20.0%Cash-interest increase 40.0%${lines}`;

describe("Downside page (A)", () => {
  it("A1 draws the scheduled part under the cash interest", () => {
    expect(drawnAssumptions(downsideEntry("0.20", "0.40", "0.30"))[1]).toBe(
      STRESS("of which already scheduled 30.0%"),
    );
  });

  it("A1 draws the clause as its own third line", () => {
    const tile = (() => {
      drawnAssumptions(downsideEntry("0.20", "0.40", "0.30"));
      const region = screen.getByRole("region", { name: "Downside scenarios" });
      return within(within(region).getByRole("row", { name: /^Assumptions/ }));
    })();
    const cell = tile.getAllByRole("cell")[1];
    const lines = [...(cell?.children ?? [])].map(({ textContent }) => textContent);
    expect(lines).toEqual([
      "EBITDA decline 20.0%",
      "Cash-interest increase 40.0%",
      "of which already scheduled 30.0%",
    ]);
  });

  it("A2 reads a share written with its percent", () => {
    expect(drawnAssumptions(downsideEntry("0.20", "0.40", "0.30 (30%)"))[1]).toBe(
      STRESS("of which already scheduled 30.0%"),
    );
  });

  it("A3 draws zero as zero", () => {
    expect(drawnAssumptions(downsideEntry("0.20", "0.40", "0"))[1]).toBe(
      STRESS("of which already scheduled 0.0%"),
    );
  });

  it.each(["", "—", "Not supplied", "Not stated: no schedule", "n/a"])(
    "A4 says not stated for %j",
    (cell) => {
      expect(drawnAssumptions(downsideEntry("0.20", "0.40", cell))[1]).toBe(
        STRESS("of which already scheduled: not stated"),
      );
    },
  );

  it.each(["Downside", "Sensitivity"])(
    "A4 says not stated with a Designation column on a %s row",
    (designation) => {
      const entry = downsideEntry("0.20", "0.40", "");
      const first = entry.sections[0]?.blocks[0];
      if (first?.type !== "table") throw new Error("no table");
      first.headers.splice(2, 0, "Designation");
      first.rows.forEach((row, at) => row.cells.splice(2, 0, at === 0 ? "Control" : designation));
      expect(drawnAssumptions(entry)[1]).toBe(STRESS("of which already scheduled: not stated"));
    },
  );

  it.each(["about a third", "0.50"])("A5 says not readable for %j", (cell) => {
    expect(drawnAssumptions(downsideEntry("0.20", "0.40", cell))[1]).toBe(
      STRESS("of which already scheduled: not readable"),
    );
  });

  it("A5 says not readable when two columns carry the header", () => {
    const entry = downsideEntry("0.20", "0.40", "0.30", [
      ...BASE_HEADERS,
      SCHEDULED,
      "scheduled part g",
    ]);
    const section = entry.sections[0];
    const first = section?.blocks[0];
    if (first?.type !== "table") throw new Error("no table");
    first.rows.forEach((row) => row.cells.push("0.10"));
    expect(drawnAssumptions(entry)[1]).toBe(STRESS("of which already scheduled: not readable"));
  });

  it("A6 draws no scheduled line for the control or an increase of zero", () => {
    const cells = drawnAssumptions(downsideEntry("0.20", "0", "0.30"));
    expect(cells[0]).toBe("EBITDA decline 0.0%Cash-interest increase 0.0%");
    expect(cells[1]).toBe("EBITDA decline 20.0%Cash-interest increase 0.0%");
  });

  it("A7 leaves a table without the column as it was", () => {
    expect(drawnAssumptions(downsideEntry("0.20", "0.40"))[1]).toBe(
      "EBITDA decline 20.0%Cash-interest increase 40.0%",
    );
  });

  it.each([
    ["Scheduled part g", "0.30"],
    [" SCHEDULED PART G ", "0.30"],
    [SCHEDULED, " 0.30 "],
  ])("A8 reads header %j with cell %j", (header, cell) => {
    const headers = [...BASE_HEADERS, header];
    expect(drawnAssumptions(downsideEntry("0.20", "0.40", cell, headers))[1]).toBe(
      STRESS("of which already scheduled 30.0%"),
    );
  });

  it("A9 draws all of the increase as scheduled", () => {
    expect(drawnAssumptions(downsideEntry("0.20", "0.40", "0.4"))[1]).toBe(
      STRESS("of which already scheduled 40.0%"),
    );
  });
});

describe("Stress note (B)", () => {
  const stressLine = (scheduled?: string) =>
    downsidePanels(downsideEntry("0.20", "0.40", scheduled))?.assumptions.find((line) =>
      line.startsWith("Cost and rate shock: EBITDA"),
    );
  const sentence = (tail: string) =>
    `Cost and rate shock: EBITDA decline 20%, cash interest increase 40%${tail}.`;

  it("B1 adds the scheduled part", () => {
    expect(stressLine("0.30")).toBe(sentence(", of which already scheduled 30%"));
  });
  it("B1 draws the same sentence in the Overview tile and the Forecast notes", () => {
    const entry = downsideEntry("0.20", "0.40", "0.30");
    render(<StressRow {...rowProps([entry])} />);
    const tile = screen.getByRole("region", { name: "Downside scenarios" });
    expect(
      within(tile).getByText(sentence(", of which already scheduled 30%")),
    ).toBeInTheDocument();
    const notes = (downsideNotes(entry) ?? []).map(({ lead, text }) => `${lead}${text}`);
    expect(notes).toContain(sentence(", of which already scheduled 30%"));
  });
  it("B2 leaves the sentence as it was without the column", () => {
    expect(stressLine()).toBe(sentence(""));
  });
  it("B3 says not stated for an empty cell", () => {
    expect(stressLine("")).toBe(sentence(", of which already scheduled: not stated"));
  });
  it("B4 says not readable for words", () => {
    expect(stressLine("about a third")).toBe(
      sentence(", of which already scheduled: not readable"),
    );
  });
});

const YEARS = [
  { year: 2026, start: "2026-04-01", end: "2027-03-31" },
  { year: 2027, start: "2027-04-01", end: "2028-03-31" },
  { year: 2028, start: "2028-04-01", end: "2029-03-31" },
];
const inputs = (shock: Record<string, unknown>, scale: number | string = 1) => ({
  currency: "USD",
  scale,
  years: YEARS,
  base_drivers: {
    dividends: { values: ["4348", "0", "0"] },
    revenue_growth: { values: ["0.05", "0.04", "0.03"] },
  },
  downside_shock: shock,
});
const BASE_ROW = "First-year cash interest before the shock";
const withBase = (value: unknown) => inputs({ ebitda_decline: "0.20", rate_increase_base: value });

function gridRow(document: Record<string, unknown>, name: RegExp) {
  render(<ForecastPlanningGrid document={document} selectedCase="downside" />);
  const grid = within(screen.getByRole("region", { name: "Assumptions by case table" }));
  return grid.queryByRole("row", { name });
}
const cellTexts = (row: HTMLElement) =>
  within(row)
    .getAllByRole("cell")
    .map(({ textContent }) => textContent);

describe("Forecast grid (C)", () => {
  it("C1 draws the base in the first year only, under Financing, with the money unit", () => {
    const document = withBase("36.00");
    const row = gridRow(document, /^First-year cash interest before the shock/);
    expect(row).not.toBeNull();
    if (!row) return;
    expect(cellTexts(row).slice(0, 3)).toEqual(["$36m", "–", "–"]);
    const written = planningGrid(document, "downside")
      .groups.flatMap(({ rows }) => rows)
      .find(({ name }) => name === BASE_ROW);
    expect(written?.inputs).toContainEqual(["downside_shock", "rate_increase_base"]);
    const dividends = within(
      screen.getByRole("region", { name: "Assumptions by case table" }),
    ).getByRole("row", { name: /^Dividends/ });
    const unitOf = (th: HTMLElement | null) => /\(.*\)$/.exec(th?.textContent ?? "")?.[0];
    const header = (item: HTMLElement) => item.querySelector("th");
    expect(unitOf(header(row))).toBeDefined();
    expect(unitOf(header(row))).toBe(unitOf(header(dividends)));
    const groups = planningGrid(document, "downside").groups;
    expect(groups.find(({ rows }) => rows.some(({ name }) => name === BASE_ROW))?.name).toBe(
      "Financing",
    );
  });

  it("C2 draws no such row when the key is absent", () => {
    const row = gridRow(inputs({ ebitda_decline: "0.20" }), /^First-year cash interest/);
    expect(row).toBeNull();
  });

  it("C3 states it once in the driver table, in the block's unit", () => {
    const { rows } = driverTable(withBase("36.00"));
    const found = rows.find(({ key }) => key === "rate_increase_base");
    expect(found?.name).toBe(BASE_ROW);
    expect(found?.unit).toBe("USD millions");
    expect(found?.cells.map(({ text }) => text)).toContain("36.00");
    const shockAt = rows.length ? driverTable(withBase("36.00")).cases.length - 1 : -1;
    expect(found?.cells.map(({ text }) => text)).toEqual(
      found?.cells.map((_, at) => (at === shockAt ? "36.00" : "–")),
    );
  });

  it("C4 leaves the fraction increase at 7.7% in every year", () => {
    const document = inputs({
      ebitda_decline: "0.20",
      rate_increase: "0.076923",
      rate_increase_base: "36.00",
    });
    const row = gridRow(document, /^Downside cash-interest increase/);
    if (!row) throw new Error("row missing");
    expect(cellTexts(row).slice(0, 3)).toEqual(["7.7%", "7.7%", "7.7%"]);
  });
});

function recordedShock(document: Record<string, unknown>, seen: string[] = []) {
  render(
    <AssumptionsByCase
      document={document}
      source={(name, selection) => {
        seen.push(`${name}|${selection?.inputPath?.join(".") ?? ""}`);
        return <button type="button">{`trace ${name}`}</button>;
      }}
    />,
  );
  const details = screen
    .getByText("Recorded drivers, rationale and limitations")
    .closest("details");
  details?.setAttribute("open", "");
  return within(screen.getByRole("region", { name: "Recorded downside shock" }));
}
const entries = (region: ReturnType<typeof recordedShock>) =>
  [...region.getAllByRole("term")].map((term) => [
    term.textContent,
    term.nextElementSibling?.textContent,
  ]);

describe("Recorded downside shock (D)", () => {
  it("D1 adds a third entry with its own trace control", () => {
    const seen: string[] = [];
    const region = recordedShock(withBase("36.00"), seen);
    expect(entries(region)[2]).toEqual([BASE_ROW, "$36.00m"]);
    expect(entries(region)).toHaveLength(3);
    expect(seen).toContain(`${BASE_ROW}|downside_shock.rate_increase_base`);
    expect(region.getByRole("button", { name: `trace ${BASE_ROW}` })).toBeInTheDocument();
  });

  it("D2 keeps two entries for a block without the key", () => {
    const region = recordedShock(inputs({ ebitda_decline: "0.20", rate_increase: "0.30" }));
    expect(entries(region).map(([label]) => label)).toEqual([
      "EBITDA decline",
      "Cash-interest increase",
    ]);
  });

  it.each([null, "", "  "])("D3 draws nothing for %j", (value) => {
    const document = withBase(value);
    expect(
      planningGrid(document, "downside")
        .groups.flatMap(({ rows }) => rows)
        .some(({ name }) => name === BASE_ROW),
    ).toBe(false);
    expect(driverTable(document).rows.some(({ key }) => key === "rate_increase_base")).toBe(false);
    const region = recordedShock(document);
    expect(entries(region).map(([label]) => label)).toEqual([
      "EBITDA decline",
      "Cash-interest increase",
    ]);
  });

  it("D4 draws zero as zero in the grid and the record", () => {
    const document = withBase("0");
    cleanup();
    const row = gridRow(document, /^First-year cash interest before the shock/);
    if (!row) throw new Error("row missing");
    expect(cellTexts(row).slice(0, 3)).toEqual(["$0m", "–", "–"]);
    cleanup();
    expect(entries(recordedShock(document))[2]).toEqual([BASE_ROW, "$0m"]);
  });

  it("D5 states the thousands unit after the figure", () => {
    const region = recordedShock(
      inputs({ ebitda_decline: "0.20", rate_increase_base: "36000" }, 1000),
    );
    expect(entries(region)[2]).toEqual([BASE_ROW, "36000 USD thousands"]);
  });

  it("D5 states the thousands unit after a number written as a number", () => {
    const region = recordedShock(
      inputs({ ebitda_decline: "0.20", rate_increase_base: 36000 }, 1000),
    );
    expect(entries(region)[2]).toEqual([BASE_ROW, "36000 USD thousands"]);
  });

  it("D6 sends a value carrying a reference to Evidence, with no unit", () => {
    const region = recordedShock(withBase("36.00 (CP-1, p. 2)"));
    expect(entries(region)[2]).toEqual([BASE_ROW, "See Evidence."]);
  });
});

describe("Fix round 1 (F1-F3)", () => {
  const baseRows = (document: Record<string, unknown>) =>
    planningGrid(document, "downside")
      .groups.flatMap(({ rows }) => rows)
      .filter(({ name }) => name === BASE_ROW);
  const withYears = (years: unknown[]) => ({ ...withBase("36.00"), years });
  const yearObject = (year: unknown) => ({ year, start: "2026-04-01", end: "2027-03-31" });

  it.each([
    [[yearObject("bad"), yearObject(2027), yearObject(2028)]],
    [[yearObject(2026), yearObject(2026), yearObject(2028)]],
  ])("F1 draws the base in no column when the first year is unreadable (%j)", (years) => {
    const [row] = baseRows(withYears(years));
    expect(row?.cells).toHaveLength(years.length);
    const texts = row?.cells.flatMap(({ base, changes }) => [base, ...changes.map((c) => c.text)]);
    expect(texts?.length).toBeGreaterThan(0);
    expect(texts?.every((text) => text === "–")).toBe(true);
  });

  it.each([[{ values: ["36.00"] }], [{ values: [null, "36.00"] }], [{}], [[]], [true]])(
    "F2 draws nothing for a base of %j",
    (value) => {
      const document = withBase(value);
      expect(baseRows(document)).toHaveLength(0);
      expect(driverTable(document).rows.some(({ key }) => key === "rate_increase_base")).toBe(
        false,
      );
      expect(entries(recordedShock(document))).toHaveLength(2);
    },
  );

  it("F3 reads a padded base as its trimmed figure", () => {
    const document = withBase(" 36.00 ");
    const [row] = baseRows(document);
    expect(row?.cells[0]?.changes.map(({ text }) => text)).toEqual(["$36m"]);
    const found = driverTable(document).rows.find(({ key }) => key === "rate_increase_base");
    expect(found?.cells.map(({ text }) => text)).toContain("36.00");
    cleanup();
    expect(entries(recordedShock(document))[2]).toEqual([BASE_ROW, "$36.00m"]);
  });
});
