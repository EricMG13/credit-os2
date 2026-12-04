// G-28: every card of Financial foundation and Earnings changes that shows periods follows the
// page's chip (Credit gauges, Margins and KPIs, Earnings and debt; Results). Expected values are
// written by hand from the fixtures below, never read from the production calculation.
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../../publishedReport";
import { entry, section, table } from "../../overview/rows.fixture";
import { renderModulePage, textOf } from "../../answerKey.fixture";
import { addRow, ltmCp1 } from "../fixtures/mutations";
import { cp1Entry } from "../fixtures/load";

afterEach(cleanup);

const kindChips = () => screen.queryAllByRole("radio", { name: /^(FY|LTM|Quarter)$/ });
const press = (name: string) => {
  fireEvent.click(screen.getByRole("radio", { name }));
};

/** The accepted CP-1 with an LTM row and its KPI dashboard replaced by one of FY2023, FY2024 and LTM Dec-2024 margins. */
function withMargins(): OutputEntry {
  const base = ltmCp1();
  return {
    ...base,
    sections: [
      ...base.sections.filter(({ heading }) => heading !== "T4.10 KPI dashboard"),
      section(
        "T4.10 KPI dashboard",
        900,
        table(
          901,
          ["KPI Category", "Metric Name", "FY2023", "FY2024", "LTM Dec-2024", "Analyst Note"],
          [["Margin", "Gross margin", "40.00%", "60.00%", "62.00%", "Test."]],
        ),
      ),
    ],
  };
}

const margins = () => within(screen.getByRole("region", { name: "Margins and KPIs" }));

it("Margins and KPIs: FY compares the two fiscal years year on year, LTM shows the LTM column alone", () => {
  renderModulePage("CP-1", "Financial foundation", withMargins());
  expect(
    margins()
      .getAllByRole("columnheader")
      .map((item) => textOf(item)),
  ).toEqual(["Metric", "FY23", "FY24", "Δ YoY", "Sources"]);
  expect(margins().getByText("+2,000bps YoY")).toBeVisible();
  press("LTM");
  expect(
    margins()
      .getAllByRole("columnheader")
      .map((item) => textOf(item)),
  ).toEqual(["Metric", "LTM Dec-24", "Δ YoY", "Sources"]);
  expect(margins().getByText("62.0%")).toBeVisible();
  expect(margins().queryByText("60.0%")).toBeNull();
  expect(margins().queryByText(/bps/)).toBeNull();
});

it("a card with no figures of the chosen kind is not drawn, and the chips stay in a card that is", () => {
  renderModulePage("CP-1", "Financial foundation", ltmCp1());
  expect(screen.getByRole("region", { name: "Credit gauges" })).toBeVisible();
  press("LTM");
  // Only the revenue chart states an LTM row: the gauges (leverage, cover, cash) have none.
  expect(screen.queryByRole("region", { name: "Credit gauges" })).toBeNull();
  expect(document.getElementById("module-slot-gauges")).toBeNull();
  expect(kindChips().map((chip) => chip.textContent)).toEqual(["FY", "LTM"]);
  expect(kindChips()[1]).toHaveAttribute("aria-checked", "true");
  press("FY");
  expect(screen.getByRole("region", { name: "Credit gauges" })).toBeVisible();
});

it("Earnings and debt draws the LTM period alone after pressing LTM", () => {
  renderModulePage("CP-1", "Financial foundation", ltmCp1());
  const card = () => textOf(screen.getByRole("region", { name: "Earnings and debt" }));
  expect(card()).toMatch(/FY24/);
  press("LTM");
  expect(card()).toMatch(/LTM Dec-24/);
  expect(card()).not.toMatch(/FY(20)?24/);
  expect(card()).not.toMatch(/FY(20)?23/);
});

const PAIR = [
  "Measure",
  "Prior period",
  "Prior",
  "Current period",
  "Current",
  "Reporting unit",
  "Basis and limitation",
];

function earningsChanges() {
  return entry(
    "CP-1B",
    [],
    [
      section(
        "Chart data: prior and current results",
        1,
        table(3, PAIR, [
          ["Revenue", "FY2023", "100", "FY2024", "110", "US$m", "Test."],
          ["Costs", "LTM Dec-2023", "70", "LTM Dec-2024", "80", "US$m", "Test."],
        ]),
      ),
    ],
  );
}

it("Earnings changes: the chips offer FY and LTM and the Results card keeps the pairs of the kind chosen", () => {
  renderModulePage("CP-1B", "Earnings changes", earningsChanges());
  expect(kindChips().map((chip) => chip.textContent)).toEqual(["FY", "LTM"]);
  const results = () => textOf(screen.getByRole("region", { name: "Results" }));
  expect(results()).toContain("Revenue");
  expect(results()).not.toContain("Costs");
  press("LTM");
  expect(results()).toContain("Costs");
  expect(results()).not.toContain("Revenue");
  expect(kindChips()[1]).toHaveAttribute("aria-checked", "true");
});

// G-28 fix round 1: the chips offer only kinds a following card draws, so a chosen kind always
// leaves the card hosting the chips on the page.
it("a quarter stated only by the segment schedule is not offered: the chips stay FY and nothing is stuck", () => {
  const base = cp1Entry();
  const withQuarter = addRow(base, "Segment schedule", [
    "Airframe",
    "Q3 2025",
    "100",
    "50",
    "USD millions",
    "Test.",
    "Test.",
  ]);
  renderModulePage("CP-1", "Financial foundation", withQuarter);
  expect(kindChips().map((chip) => chip.textContent)).toEqual(["FY"]);
  expect(screen.getByRole("region", { name: "Credit gauges" })).toBeVisible();
});

it("Earnings changes: a kind no Results row survives is not offered", () => {
  const input = entry(
    "CP-1B",
    [],
    [
      section(
        "Chart data: prior and current results",
        1,
        table(3, PAIR, [["Revenue", "FY2023", "100", "FY2024", "110", "US$m", "Test."]]),
      ),
      section("Headline results", 10, table(12, ["Measure", "FY2023", "LTM Dec-2024"], [])),
    ],
  );
  renderModulePage("CP-1B", "Earnings changes", input);
  expect(kindChips().map((chip) => chip.textContent)).not.toContain("LTM");
  expect(screen.getByRole("region", { name: "Results" })).toBeVisible();
});
