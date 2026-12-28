import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { Modules } from "../Modules";
import { entry, section, table } from "../overview/rows.fixture";
import { leadProps } from "./fixtures/load";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function renderCp2(sections: OutputEntry["sections"], mapRows?: string[][]) {
  const withMap = mapRows
    ? [
        ...sections,
        section(
          "Map: credit-risk transmission",
          90,
          table(91, ["From", "Relationship", "Edge type", "To", "Evidence"], mapRows),
        ),
      ]
    : sections;
  const output = entry("CP-2", [], withMap);
  if (mapRows) {
    output.output.maps = [{ name: "credit-risk transmission", table: 91, gap: null }];
  }
  const { run, snapshot, view } = leadProps(output);
  render(
    <Modules
      run={run}
      snapshot={{ ...snapshot, chips: {} }}
      module="CP-2"
      view={{
        ...view,
        modules: [
          { id: "CP-2", name: "Fundamental credit", state: "Delivered", outputs: [output] },
        ],
      }}
    />,
  );
}

const found = { heading: "Findings", level: 2, line: 1, blocks: [] };

const passage = (heading: string, line: number, text: string): OutputEntry["sections"][number] => ({
  heading,
  level: 3,
  line,
  blocks: [{ type: "text", line: line + 1, end: line + 1, text }],
});

it("W-04: binds credit_effect / Credit Implication column variants and explicit mechanism effect clauses", () => {
  renderCp2([
    found,
    section(
      "cp2.cp_model_strengths_weaknesses",
      10,
      table(
        11,
        [
          "direction",
          "rank",
          "label",
          "mechanism",
          "credit_effect",
          "evidence_ids",
          "status",
          "source_id",
          "source_locator",
          "as_of",
        ],
        [
          [
            "STRENGTH",
            "1",
            "Installed aftermarket base",
            "Proprietary parts anchor repeat replacement demand",
            "Cushions EBITDA margin in OEM slowdowns",
            "M1",
            "READY",
            "10-K",
            "p.9",
            "2026-09-30",
          ],
          [
            "WEAKNESS",
            "1",
            "Elevated debt service",
            "Higher SOFR rates raise cash interest; Credit effect: Compresses FCF conversion after capex",
            "",
            "M2",
            "READY",
            "10-K",
            "p.45",
            "2026-09-30",
          ],
        ],
      ),
    ),
  ]);

  const strengths = screen.getByRole("list", { name: "Strengths" }).textContent;
  expect(strengths).toContain("Credit effectCushions EBITDA margin in OEM slowdowns");
  expect(strengths).toContain("Installed aftermarket base");
  expect(strengths.split("Installed aftermarket base")[1]).not.toMatch(/^Why.*Credit effect–/);

  const weaknesses = screen.getByRole("list", { name: "Weaknesses" }).textContent;
  expect(weaknesses).toContain("Credit effectCompresses FCF conversion after capex");
});

it("W-04: matches typed rows to T2.10 Credit Effect aliases and typographic dash/punctuation variants", () => {
  renderCp2([
    found,
    section(
      "cp2.cp_model_strengths_weaknesses",
      10,
      table(
        11,
        [
          "direction",
          "rank",
          "label",
          "mechanism",
          "evidence_ids",
          "status",
          "source_id",
          "source_locator",
          "as_of",
        ],
        [
          [
            "STRENGTH",
            "1",
            "Off-Highway resilience",
            "Aftermarket mix supports cash generation",
            "M1",
            "READY",
            "10-K",
            "p.12",
            "2026-09-30",
          ],
          [
            "WEAKNESS",
            "1",
            "Acquisition debt burden",
            "Term loan addition increases fixed charges",
            "M2",
            "READY",
            "10-K",
            "p.50",
            "2026-09-30",
          ],
        ],
      ),
    ),
    section(
      "T2.10 Materiality filter",
      30,
      table(
        31,
        ["Rank", "Driver", "Risk Mechanic", "Credit Effect", "Direction"],
        [
          [
            "1",
            "S1: **Off–Highway resilience.**",
            "High recurring replacement sales",
            "Protects deleveraging capacity",
            "Positive",
          ],
          [
            "2",
            "1. Acquisition debt burden:",
            "Debt-funded M&A closes near peak multiples",
            "Delays net leverage reduction below 3.0x",
            "Negative",
          ],
        ],
      ),
    ),
  ]);

  const strengths = within(screen.getByRole("list", { name: "Strengths" })).getAllByRole(
    "listitem",
  );
  expect(strengths[0]).toHaveTextContent("Credit effectProtects deleveraging capacity");

  const weaknesses = within(screen.getByRole("list", { name: "Weaknesses" })).getAllByRole(
    "listitem",
  );
  expect(weaknesses[0]).toHaveTextContent("Credit effectDelays net leverage reduction below 3.0x");
});

it("W-04: binds Outlook Downside and Management levers across Qualitative downside section and varied openings", () => {
  renderCp2([
    found,
    passage(
      "Outlook, tailwinds and headwinds",
      10,
      "Short-term outlook (12-24m): Aftermarket volume steadies margins.",
    ),
    passage(
      "Outlook, tailwinds and headwinds",
      12,
      "Medium-term outlook (3-5y): Organic cash flow reduces net leverage.",
    ),
    passage(
      "Qualitative downside / stress scenario",
      20,
      "Under a downside scenario, freight demand contracts 15% and compresses EBITDA.",
    ),
    passage(
      "Qualitative downside / stress scenario",
      22,
      "**Management levers:** Management can pause buybacks and sequence discretionary capex.",
    ),
  ]);

  const outlook = within(screen.getByRole("region", { name: "Outlook" }));
  const downside = within(outlook.getByRole("region", { name: "Downside" }));
  const levers = within(outlook.getByRole("region", { name: "Management levers" }));

  expect(downside.getByText(/freight demand contracts 15%/)).toBeVisible();
  expect(downside.queryByText(/Management can pause buybacks/)).toBeNull();
  expect(levers.getByText(/Management can pause buybacks/)).toBeVisible();
  expect(downside.queryByText("–")).toBeNull();
  expect(levers.queryByText("–")).toBeNull();
});

it("W-04: matches bulleted Downside triggers and Management actions inside Outlook section", () => {
  renderCp2([
    found,
    {
      heading: "Outlook and qualitative downside",
      level: 3,
      line: 10,
      blocks: [
        {
          type: "text",
          line: 11,
          end: 11,
          text: "- **Downside triggers:** A simultaneous defense cut and OEM build delay reduces FCF.",
        },
        {
          type: "text",
          line: 12,
          end: 12,
          text: "- Available management levers include revolver draw deferral and M&A halt.",
        },
      ],
    },
  ]);

  const outlook = within(screen.getByRole("region", { name: "Outlook" }));
  expect(
    within(outlook.getByRole("region", { name: "Downside" })).getByText(/defense cut/),
  ).toBeVisible();
  expect(
    within(outlook.getByRole("region", { name: "Management levers" })).getByText(/M&A halt/),
  ).toBeVisible();
});

it("W-04: gives Transmission full width, a complete 420px connection list, and a wide SVG", () => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({ width: 420 } as DOMRect);

  renderCp2(
    [found],
    [
      ["Input cost spike", "erodes", "assumption", "Gross margin compression", "E1"],
      ["Gross margin compression", "reduces", "assumption", "EBITDA shortfall", "E2"],
      ["EBITDA shortfall", "narrows", "test outcome", "Covenant headroom tightens", "E3"],
      ["Covenant headroom tightens", "limits", "test outcome", "Refinancing access risk", "E4"],
    ],
  );

  const card = screen
    .getByRole("region", { name: "Credit-risk transmission" })
    .closest("section[aria-label]");
  expect(card).toHaveClass("col-span-12");
  const panel = within(screen.getByRole("region", { name: "Credit-risk transmission" }));
  expect(panel.queryByRole("img", { name: /Directed relationship graph/ })).toBeNull();
  expect(card?.querySelector(".overflow-x-auto")).toBeNull();
  const key = within(panel.getByRole("list", { name: "Connection key" }));
  expect(key.getAllByRole("listitem").map((el) => el.textContent)).toEqual([
    "Input cost spike → Gross margin compression · assumptionerodes",
    "Gross margin compression → EBITDA shortfall · assumptionreduces",
    "EBITDA shortfall → Covenant headroom tightens · test outcomenarrows",
    "Covenant headroom tightens → Refinancing access risk · test outcomelimits",
  ]);
  const trace = panel.getByRole("link", { name: "Source for Credit-risk transmission" });
  expect(trace).toHaveAttribute("href", expect.stringMatching(/-91$/));
  fireEvent.click(panel.getByRole("button", { name: "Table" }));
  const links = panel.getAllByRole("link", { name: /^Source for .+ to / });
  expect(links.map((a) => a.getAttribute("href")?.slice(-3))).toEqual(["-93", "-94", "-95", "-96"]);
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({ width: 960 } as DOMRect);
  fireEvent.click(panel.getByRole("button", { name: "Figure" }));
  const graph = screen.getByRole("img", { name: /Directed relationship graph/ });
  expect(Number(graph.getAttribute("width"))).toBeLessThanOrEqual(960);
  expect(graph.querySelectorAll("[data-map-edge]")).toHaveLength(4);
  expect(graph.closest(".overflow-x-auto")).toBeNull();
});

it("W-04: keeps general 'Management has/retains' guidance out of Management levers while matching real lever clauses", () => {
  renderCp2([
    found,
    passage(
      "Outlook and qualitative downside",
      10,
      "Management has guided 2027 EBITDA margin toward 29% across core defense platforms.",
    ),
    passage(
      "Outlook and qualitative downside",
      12,
      "Management has prioritized debt-funded acquisitions over near-term gross deleveraging.",
    ),
    passage(
      "Outlook and qualitative downside",
      14,
      "Management retains discretion to declare special dividends from surplus cash.",
    ),
    passage(
      "Outlook and qualitative downside",
      16,
      "Management retains flexibility to defer discretionary capex and pause M&A.",
    ),
  ]);

  const outlook = within(screen.getByRole("region", { name: "Outlook" }));
  const levers = within(outlook.getByRole("region", { name: "Management levers" }));

  expect(levers.getByText(/defer discretionary capex/)).toBeVisible();
  expect(levers.queryByText(/guided 2027 EBITDA/)).toBeNull();
  expect(levers.queryByText(/debt-funded acquisitions/)).toBeNull();
  expect(levers.queryByText(/special dividends/)).toBeNull();

  // Those three policy/guidance paragraphs stay in Other outlook passages.
  expect(outlook.getByText(/guided 2027 EBITDA/)).toBeVisible();
  expect(outlook.getByText(/debt-funded acquisitions/)).toBeVisible();
  expect(outlook.getByText(/special dividends/)).toBeVisible();
});

it("W-04: does not duplicate a leading 'Credit effect:' clause inside Why when no mechanism precedes it", () => {
  renderCp2([
    found,
    section(
      "cp2.cp_model_strengths_weaknesses",
      10,
      table(
        11,
        [
          "direction",
          "rank",
          "label",
          "mechanism",
          "evidence_ids",
          "status",
          "source_id",
          "source_locator",
          "as_of",
        ],
        [
          [
            "WEAKNESS",
            "1",
            "Refinancing concentration",
            "Credit effect: Compresses interest coverage in 2028",
            "M1",
            "READY",
            "10-K",
            "p.45",
            "2026-09-30",
          ],
        ],
      ),
    ),
  ]);

  const card = within(screen.getByRole("list", { name: "Weaknesses" })).getAllByRole("listitem")[0];
  if (!card) throw new Error("Weakness card missing");
  const dds = [...card.querySelectorAll("dd")].map((el) => el.textContent);
  expect(dds[0]).not.toContain("Compresses interest coverage in 2028");
  expect(dds[1]).toContain("Compresses interest coverage in 2028");
});

it("W-04: legacy Column renders why when a slim typed ledger uses why instead of mechanism", async () => {
  const { CreditLead } = await import("./cp2");
  const { leadProps } = await import("./lead.fixture");
  const output = entry(
    "CP-2",
    [],
    [
      found,
      section(
        "cp2.cp_model_strengths_weaknesses",
        10,
        table(
          11,
          ["direction", "rank", "label", "why", "credit effect"],
          [["STRENGTH", "1", "Aftermarket parts", "High switching cost", "Defends margin"]],
        ),
      ),
    ],
  );
  render(<CreditLead {...leadProps(output)} />);
  expect(screen.getByText("High switching cost")).toBeVisible();
});
