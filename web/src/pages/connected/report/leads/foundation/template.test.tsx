import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../../publishedReport";
import { Modules } from "../../Modules";
import { entry, section, table } from "../../overview/rows.fixture";
import { cp1Entry, leadProps } from "../fixtures/load";
import { headerRegion, regionNamed } from "../../regionQueries";
import { foundationSlots } from "./template";

afterEach(cleanup);

function foundation(entry: OutputEntry) {
  const { run, view, snapshot } = leadProps(entry);
  return (
    <Modules
      run={run}
      snapshot={{ ...snapshot, chips: {} }}
      module="CP-1"
      view={{
        ...view,
        modules: [
          { id: "CP-1", name: "Financial foundation", state: "Delivered", outputs: [entry] },
        ],
      }}
    />
  );
}

function visibleSlots() {
  return Array.from(
    document.querySelectorAll<HTMLElement>("[id^=module-slot-]"),
    (node) => node.id,
  );
}

const slots = [
  "module-slot-gauges",
  "module-slot-margins",
  "module-slot-earnings-debt",
  "module-slot-cash-conversion",
  "module-slot-debt-stack",
  "module-slot-maturities",
];

it("draws only the CP-1 cards a publication fills, in the template's order", () => {
  const first = render(foundation(cp1Entry()));
  // G-6: a slot that read nothing (here the margins) draws no card.
  expect(visibleSlots()).toEqual(slots.filter((id) => id !== "module-slot-margins")); // G-6
  const earnings = regionNamed("Earnings and debt"); // G-6
  expect(within(earnings).queryByText("Total debt / EBITDA", { exact: true })).toBeNull();
  // C-S3-11: the card is the one region; the slot's div is inside it, not around a second region.
  const slot = earnings.querySelector("#module-slot-earnings-debt");
  expect(slot?.tagName).toBe("DIV");
  first.unmount();

  const sparse = entry(
    "CP-1",
    [],
    [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      section("Unused detail", 10, table(11, ["Item"], [["Only in Records"]])),
    ],
  );
  render(foundation(sparse));
  expect(visibleSlots()).toEqual([]); // item U: no gauge figure collected, no Credit gauges card
  expect(screen.queryByRole("region", { name: "Margins and KPIs" })).toBeNull(); // G-6
  // The header's source icon counts the unfilled slots; it does not draw them.
  fireEvent.click(
    within(headerRegion("Financial foundation")).getAllByRole("button", {
      name: /^Sources · \d+ gaps$/,
    })[0] as HTMLElement,
  ); // G-6
  expect(
    within(screen.getByRole("dialog")).getByText(/Margins and KPIs: not in this run/),
  ).toBeVisible(); // G-6
});

it("uses the typed observation and carries its missing reason to the header's sources gap list without substituting older chart data", () => {
  const supplied = entry(
    "CP-1",
    [],
    [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      section(
        "Chart data: leverage",
        10,
        table(
          11,
          ["Period", "Total debt / EBITDA", "Net debt / EBITDA", "Reporting unit"],
          [["FY2024", "3.50", "2.50", "x"]],
        ),
      ),
      section(
        "Coverage data",
        22,
        table(
          23,
          ["Field", "Period", "Value", "Unit", "Basis"],
          [
            ["gross leverage", "FY2024 / 2024-09-30", "6.53", "x", "Reported basis"],
            [
              "net leverage",
              "FY2024 / 2024-09-30",
              "Not supplied: cash unavailable.",
              "x",
              "Reported basis",
            ],
          ],
        ),
      ),
      {
        heading: "Key findings",
        level: 3,
        line: 40,
        blocks: [
          {
            type: "text",
            line: 41,
            end: 42,
            text: "Lead: Debt is high\nBorrowing outstrips EBITDA.",
          },
        ],
      },
    ],
  );
  render(foundation(supplied));
  const gauges = within(regionNamed("Credit gauges")); // G-6
  expect(gauges.getByText("6.53x")).toBeVisible();
  // G-3: temperature is a dot with the band as its name, never the word Warm.
  expect(gauges.getByLabelText(/^warm: /)).toHaveAttribute("data-temperature", "warm");
  expect(gauges.queryByText("Warm")).toBeNull();
  expect(gauges.queryByText("3.50x")).toBeNull();
  expect(gauges.queryByText("2.50x")).toBeNull();
  expect(screen.getByText("Debt is high")).toBeVisible();
  // G-15: a figure the run does not supply draws no tile (MetricTile value null); never a zero.
  expect(gauges.queryByText("Net leverage")).toBeNull();
  // G-5: the reason the handoff gave is listed in the header's sources pane (gaps), the lead-level
  // surface that links on to Evidence; Evidence's own What's missing page is not drawn here.
  fireEvent.click(
    within(headerRegion("Financial foundation")).getAllByRole("button", {
      name: /^Sources · \d+ gaps?$/,
    })[0] as HTMLElement,
  );
  expect(
    within(screen.getByRole("dialog")).getByText(/Not supplied: cash unavailable\./),
  ).toBeVisible();
});

it("draws Key findings as S2's numbered lead list via Tier 1 and removes the legacy findings slot", () => {
  const written = entry(
    "CP-1",
    [],
    [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "Key findings",
        level: 3,
        line: 40,
        blocks: [
          {
            type: "text",
            line: 41,
            end: 42,
            text: "Lead: Debt is high\nBorrowing outstrips EBITDA.",
          },
        ],
      },
    ],
  );
  render(foundation(written));
  expect(document.getElementById("module-slot-findings")).toBeNull();
  expect(foundationSlots.some(({ id }) => id === "findings")).toBe(false);
  const findings = screen.getByRole("region", { name: "Findings" });
  const list = within(findings).getByRole("list", { name: /Key findings, leads/ });
  expect(within(list).getByText("1.")).toBeInTheDocument();
});

it("S3-T4: the four gauge tiles span the row (G-6)", () => {
  expect(foundationSlots.find(({ id }) => id === "gauges")?.size).toBe("table");
});
