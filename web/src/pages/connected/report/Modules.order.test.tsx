import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import type { buildReportView } from "../reportView";
import { CREDIT_LEADS } from "./leads/credit";
import { DECISION_LEADS } from "./leads/decision";
import { FINANCIAL_LEADS } from "./leads/financials";
import { STRUCTURE_LEADS } from "./leads/structure";
import { Modules } from "./Modules";
import { regionNamed } from "./regionQueries";

/** Every module with a lead of its own. */
const MODULE_CODES = Object.keys({
  ...FINANCIAL_LEADS,
  ...CREDIT_LEADS,
  ...STRUCTURE_LEADS,
  ...DECISION_LEADS,
});

type View = ReturnType<typeof buildReportView>;
type Sections = OutputEntry["sections"];

const CONTRARY = "Contrary evidence and what would change the view";

const passage = (heading: string, line: number): Sections[number] => ({
  heading,
  level: 3,
  line,
  blocks: [{ type: "text", line: line + 1, end: line + 1, text: `${heading} says so.` }],
});

const LEVERAGE: Sections[number] = {
  heading: "Leverage",
  level: 3,
  line: 29,
  blocks: [
    {
      type: "table",
      headers: ["Year", "Leverage"],
      line: 30,
      rows: [{ line: 31, cells: ["2026", "4.1x"] }],
    },
  ],
};

const TRANSMISSION: Sections[number] = {
  heading: "Transmission",
  level: 3,
  line: 39,
  blocks: [
    {
      type: "table",
      headers: ["From", "Relationship", "Edge type", "To", "Evidence"],
      line: 40,
      rows: [{ line: 41, cells: ["A", "Owns", "Ownership", "B", "Source 1"] }],
    },
  ],
};

const FINANCIALS: Sections[number] = {
  heading: "Financials and credit metrics",
  level: 3,
  line: 20,
  blocks: [
    {
      type: "table",
      headers: ["Metric", "FY2026", "Unit"],
      line: 21,
      rows: [{ line: 22, cells: ["Net debt", "100", "US$m"] }],
    },
  ],
};

function renderModule(sections: Sections, module = "CP-2", records = false, table?: string) {
  return render(moduleElement(sections, module, records, table));
}

function moduleElement(sections: Sections, module = "CP-2", records = false, table?: string) {
  const entry: OutputEntry = {
    selected: true,
    output: {
      id: "a",
      module,
      label: "a",
      href: "",
      sha256: "a".repeat(64),
      charts: [{ title: "Leverage", table: 30, kind: "periods" }],
      maps: [{ name: "credit-risk transmission", table: 40 }],
    },
    sections: [{ heading: "Findings", level: 2, line: 1, blocks: [] }, ...sections],
  };
  const view: View = {
    entries: [entry],
    modules: [{ id: module, name: "Credit analysis", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  };
  return (
    <Modules
      view={view}
      run={
        {
          folder: "case",
          issuer: "Issuer",
          asOf: "2026-10-31",
          // The run's module table orders the reader's limitation rows (the header's source icon).
          modules: { [module]: { outputs: ["a"], default: "a" } },
        } as unknown as PublishedRun
      }
      snapshot={{ chips: {} } as Snapshot}
      records={records}
      table={table}
    />
  );
}

/** The names of the page's blocks in the order they are drawn: header, figures, findings, limitations. */
function drawn() {
  const marks = [...document.querySelectorAll("h2, h3, section[aria-label]")];
  const names = marks.map((node) => node.getAttribute("aria-label") ?? node.textContent);
  // A tile names its region and its heading alike: each block is listed once, where it first appears.
  const unique = names.filter((name, at) => names.indexOf(name) === at);
  return unique.filter((name) =>
    [
      "Credit analysis",
      "Credit-risk transmission",
      "Key findings",
      CONTRARY,
      "Limitations of this module",
      "Liquidity view",
    ].includes(name),
  );
}

afterEach(cleanup);

it("keeps the Fundamental credit slots in reading order and the limitation in its drawer", () => {
  renderModule([
    passage("Limitations", 2),
    passage("Bottom line", 4),
    passage("Key findings", 6),
    passage(CONTRARY, 8),
    TRANSMISSION,
  ]);
  // U-15 (f4c9ba721, cp2.fixed.test.tsx "no empty rank or horizon shells"): a ranked or outlook slot
  // with nothing written draws no card; the header's Sources count carries it as a gap instead.
  const names = [
    "Credit analysis",
    "Findings",
    "Credit-risk transmission",
    "Statements and records",
  ];
  const regions = names.map((name, at) =>
    at === 0 ? screen.getByRole("region", { name: name }) : regionNamed(name),
  ); // G-6
  regions.slice(1).forEach((region, index) => {
    expect(regions[index]?.compareDocumentPosition(region)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });
  expect(screen.queryByRole("region", { name: "Ranked strengths and weaknesses" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Outlook" })).toBeNull();
  const findings = within(regionNamed("Findings")); // G-6
  // C-S2-I2: a lead-less paragraph is drawn in full, no summary to open
  expect(findings.getByText("Key findings says so.")).toBeVisible();
  fireEvent.click(
    within(screen.getByRole("region", { name: "Credit analysis" })).getByRole("button", {
      // G-6
      // U-15 (f4c9ba721): the empty ranked and outlook slots count as gaps, so the name reads 2 gaps;
      // the limitation is still reached in the drawer below.
      name: /^Sources · 2 gaps/,
    }),
  ); // G-8
  expect(within(screen.getByRole("dialog")).getByText(/Limitations says so/)).toBeVisible();
});

it("keeps the missing transmission slot and draws no header count of zero", () => {
  renderModule([passage("Bottom line", 4), passage("Key findings", 6), passage(CONTRARY, 8)]);
  // G-6: the transmission slot read nothing, so no card is drawn; the header counts it.
  expect(screen.queryByRole("region", { name: "Credit-risk transmission" })).toBeNull(); // G-6
  expect(
    within(screen.getByRole("region", { name: "Credit analysis" })).getByRole("button", {
      name: /gap/,
    }),
  ).toBeVisible(); // G-6
  // G-8: with no limitation row and no gap row the header draws no count (not "0 limitations").
  expect(screen.getByRole("region", { name: "Credit analysis" })).not.toHaveTextContent(
    // G-6
    "0 limitations",
  );
});

it("draws only the header and the records when only the bottom line is owed", () => {
  renderModule([passage("Bottom line", 4), FINANCIALS], "CP-1");
  expect(drawn()).toEqual(["Credit analysis"]);
  expect(screen.queryByRole("region", { name: "Key findings" })).toBeNull();
  // The table is not in the flow: it is reachable in the records region, after the header.
  expect(screen.queryByRole("heading", { name: "Financials and credit metrics" })).toBeNull();
  const header = screen.getByRole("region", { name: "Credit analysis" }); // G-6
  const records = regionNamed("Statements and records"); // G-6
  expect(header.compareDocumentPosition(records)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  fireEvent.click(within(records).getByRole("button", { name: "Show records" }));
  expect(
    within(records).getByRole("heading", { name: "Financials and credit metrics" }),
  ).toBeInTheDocument();
});

it("opens the records on first draw when the address names them", () => {
  renderModule([passage("Bottom line", 4), FINANCIALS], "CP-1", true);
  const records = regionNamed("Statements and records"); // G-6
  expect(within(records).getByRole("button", { name: "Hide records" })).toBeInTheDocument();
  expect(
    within(records).getByRole("heading", { name: "Financials and credit metrics" }),
  ).toBeInTheDocument();
});

it("opens the records on the table the address names", () => {
  const PRINCIPAL = {
    heading: "Debt principal to carrying value",
    level: 3,
    line: 50,
    blocks: [
      {
        type: "table" as const,
        headers: ["Period", "Contractual principal", "Carrying value"],
        line: 51,
        rows: [{ line: 52, cells: ["FY2024", "Not supplied: not calculable", "1400"] }],
      },
    ],
  };
  renderModule(
    [passage("Bottom line", 4), FINANCIALS, PRINCIPAL],
    "CP-1",
    true,
    "debt principal to carrying value",
  );
  const records = regionNamed("Statements and records"); // G-6
  expect(within(records).getByText("Not supplied: not calculable")).toBeInTheDocument();
});

it("opens the records on the newly named table when the address changes within the module", () => {
  const principal = {
    heading: "Debt principal to carrying value",
    level: 3,
    line: 50,
    blocks: [
      {
        type: "table" as const,
        headers: ["Period", "Contractual principal", "Carrying value"],
        line: 51,
        rows: [{ line: 52, cells: ["FY2024", "Principal stated", "1400"] }],
      },
    ],
  };
  const sections = [passage("Bottom line", 4), FINANCIALS, principal];
  const { rerender } = renderModule(sections, "CP-1");
  expect(screen.getByRole("button", { name: "Show records" })).toBeInTheDocument();
  rerender(moduleElement(sections, "CP-1", true, "financials and credit metrics"));
  expect(screen.getByRole("button", { name: "Hide records" })).toBeInTheDocument();
  expect(screen.queryByText("Principal stated")).toBeNull();
  rerender(moduleElement(sections, "CP-1", true, "debt principal to carrying value"));
  expect(screen.getByText("Principal stated")).toBeInTheDocument();
});

const FIXED_MODULES = [
  "CP-0",
  "CP-1",
  "CP-1A",
  "CP-1B",
  "CP-1C",
  "CP-1D",
  "CP-2",
  "CP-DR",
  "CP-2D",
  "CP-2E",
  "CP-2G",
  "CP-2H",
  "CP-3",
  "CP-4",
  "CP-3C",
  "CP-3D",
  "CP-4C",
  "CP-5",
  "CP-6",
  "CP-L10",
];

it.each(MODULE_CODES.filter((code) => !FIXED_MODULES.includes(code)))(
  "%s draws a drawing section written as prose once, in the module's words",
  (module) => {
    const words = "The issuer did not disclose the segment split, so no mix is drawn.";
    for (const heading of ["Chart data: segment mix", "Events: segment mix", "Map: segment mix"]) {
      const { container, unmount } = renderModule(
        [
          passage("Bottom line", 4),
          {
            heading,
            level: 3,
            line: 40,
            blocks: [{ type: "text", line: 41, end: 41, text: words }],
          },
        ],
        module,
      );
      const text = container.textContent;
      expect(text.split(words)).toHaveLength(2);
      expect(text).not.toMatch(/could not read segment mix/i);
      unmount();
    }
  },
);

it.each(FIXED_MODULES)("%s lists an unused passage under the module's Records", (module) => {
  renderModule([passage("Bottom line", 4), passage("Chart data: segment mix", 40)], module);
  expect(screen.queryByText("Chart data: segment mix says so.")).toBeNull();
  const records = within(regionNamed("Statements and records")); // G-6
  fireEvent.click(records.getByRole("button", { name: "Show records" }));
  const held = within(records.getByRole("list", { name: "Held in Evidence" }));
  expect(held.getByRole("link", { name: /segment mix/i })).toHaveAttribute(
    "href",
    expect.stringMatching(/#evidence\/.+-40$/u),
  );
});

it("keeps the header, slots and Evidence link when a Fundamental credit handoff is empty", () => {
  renderModule([]);
  expect(screen.getByRole("region", { name: "Credit analysis" })).toHaveTextContent("Bottom line"); // G-6
  expect(regionNamed("Statements and records")).toHaveTextContent(
    // G-6
    "No records in this run",
  );
  // G-6: an unfilled slot draws no card; the header's source icon counts it and links to Evidence.
  // U-15 (f4c9ba721): the wholly empty ranked and outlook slots are counted too, so four gaps, not two.
  expect(screen.queryByRole("region", { name: "Credit-risk transmission" })).toBeNull(); // G-6
  fireEvent.click(
    within(screen.getByRole("region", { name: "Credit analysis" })).getByRole("button", {
      name: "Sources · 4 gaps",
    }), // G-6
  );
  expect(
    within(screen.getByRole("dialog")).getByRole("link", { name: "Open in Evidence" }),
  ).toHaveAttribute("href", expect.stringContaining("#evidence/"));
});

it.each(["CP-2", "CP-2D", "CP-2E"])(
  "%s keeps unused chart descriptors under Chart tables",
  (module) => {
    renderModule(
      [
        passage("Bottom line", 4),
        passage("Key findings", 6),
        passage(CONTRARY, 8),
        passage("Limitations", 10),
        LEVERAGE,
      ],
      module,
    );
    expect(screen.queryByRole("heading", { name: "Leverage" })).toBeNull();
    // The navigator lists the page's sections, never a chart that is not drawn.
    const sections = within(screen.getByRole("list", { name: "On this page" }));
    expect(sections.queryByRole("button", { name: "Leverage" })).toBeNull();
    const records = within(regionNamed("Statements and records")); // G-6
    fireEvent.click(records.getByRole("button", { name: "Show records" }));
    const kinds = within(records.getByRole("group", { name: "Record kind" }));
    fireEvent.click(kinds.getByRole("button", { name: /^Chart tables/ }));
    expect(records.getByRole("heading", { name: "Leverage" })).toBeInTheDocument();
    expect(records.getByText("4.1x")).toBeInTheDocument();
  },
);

it("keeps the Liquidity limitations in the header drawer and the written view in its slot", () => {
  renderModule(
    [
      passage("Bottom line", 2),
      passage("Key findings", 4),
      passage(CONTRARY, 6),
      passage("Limitations", 8),
      passage("Liquidity view", 10),
    ],
    "CP-2D",
  );
  const liquidity = within(regionNamed("Liquidity view")); // G-6
  // C-S2-I2: a lead-less paragraph is drawn in full, no summary to open
  expect(liquidity.getByText("Liquidity view says so.")).toBeVisible();
  expect(screen.queryByRole("region", { name: "Limitations of this module" })).toBeNull();
  fireEvent.click(
    within(screen.getByRole("region", { name: "Credit analysis" })).getByRole("button", {
      // G-6
      name: "Sources · 3 gaps", // G-6: the three unfilled slots outrank the limitation
    }),
  );
  expect(within(screen.getByRole("dialog")).getByText(/Limitations says so/)).toBeVisible();
});
