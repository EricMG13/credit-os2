import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import type { buildReportView } from "../reportView";
import { sectionsOf } from "./leads/markdown.fixture";
import { ANCHOR, ModuleNarrativeBand } from "./ModuleFrame";
import { Modules } from "./Modules";
import { slotRowsBesideGauges } from "./moduleSlotRows";

type View = ReturnType<typeof buildReportView>;
function output(id: string, selected = false): OutputEntry {
  return {
    selected,
    output: { id, module: "CP-1", label: id, href: "", sha256: id.repeat(64) },
    sections: [],
  };
}
function fixture(outputs: OutputEntry[]) {
  const view: View = {
    entries: outputs,
    modules: [
      { id: "CP-2", name: "Credit analysis", state: "Delivered", outputs: [] },
      { id: "CP-1", name: "Financial foundation", state: "Delivered", outputs },
    ],
    catalogue: undefined,
    lead: undefined,
    models: [],
  };
  return {
    view,
    run: { folder: "retained case", issuer: "Issuer", asOf: "2026-10-31" } as PublishedRun,
    snapshot: { chips: {} } as Snapshot,
  };
}

// G-6: an unfilled slot draws no card; the module header's source icon counts it and opens Evidence.
function openMarginsEvidence() {
  fireEvent.click(
    within(screen.getByRole("region", { name: "Financial foundation" })).getByRole("button", {
      name: "Sources · 11 gaps", // G-6, C-S3-13
    }),
  );
  return within(screen.getByRole("dialog")).getByRole("link", { name: "Open in Evidence" });
}

it("defaults to financial foundation and the designated output, retaining alternate trace identity", () => {
  const props = fixture([output("a"), output("b", true)]);
  const { rerender } = render(<Modules {...props} />);
  expect(
    screen.getByRole("heading", { level: 2, name: "Financial foundation" }),
  ).toBeInTheDocument();
  // G-6: the header's gap pane opens the module's rows in What's missing (it is no longer the
  // unfilled slot's own tile, which linked the saved output's hash).
  expect(openMarginsEvidence()).toHaveAttribute("href", "#evidence/missing/CP-1"); // G-6
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  const saved = within(screen.getByRole("navigation", { name: "Saved outputs" }));
  expect(saved.getByRole("link", { name: "Output used in report" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  rerender(<Modules {...props} output="0" />);
  expect(openMarginsEvidence()).toHaveAttribute("href", "#evidence/missing/CP-1"); // G-6
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(saved.getByRole("link", { name: "Saved output 1" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  expect(saved.getByRole("link", { name: "Output used in report" })).not.toHaveAttribute(
    "aria-current",
  );
});

it("allows the sole retained output without a designation but withholds ambiguous multiples", () => {
  const { rerender } = render(<Modules {...fixture([output("a")])} />);
  expect(screen.queryByRole("region", { name: "Margins and KPIs" })).toBeNull(); // G-6
  rerender(<Modules {...fixture([output("a"), output("b")])} />);
  expect(screen.getByRole("heading", { name: "Module output unavailable" })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Open Evidence" })).toBeNull();
});

it.each(["", "00", "01", "-1", "+1", "1e0", "1.0", " 1", "2", "999999999999999999999999"])(
  "does not substitute the default for an invalid or absent output address: %j",
  (address) => {
    render(<Modules {...fixture([output("a"), output("b", true)])} output={address} />);
    expect(screen.getByRole("heading", { name: "Module output unavailable" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open Evidence" })).toBeNull();
  },
);

it("respects explicit modules and does not substitute for an unknown module", () => {
  const props = fixture([output("a", true)]);
  const { rerender } = render(<Modules {...props} module="CP-2" />);
  expect(screen.getByRole("heading", { name: "Credit analysis" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Module output unavailable" })).toBeInTheDocument();
  rerender(<Modules {...props} module="missing" />);
  expect(screen.getByText("This module is unavailable in the published run.")).toBeInTheDocument();
  expect(screen.queryByLabelText("Module")).toBeNull();
});

it("leads CP-1 with the module's own bottom line, not a sentence the app wrote", () => {
  const lead = "Leverage is high but liquidity covers the next two years.";
  const entry = output("a", true);
  entry.sections = [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    {
      heading: "Bottom line",
      level: 3,
      line: 2,
      blocks: [{ type: "text", line: 3, end: 3, text: lead }],
    },
    {
      heading: "Period table",
      level: 3,
      line: 5,
      blocks: [
        {
          type: "table",
          headers: ["Period", "Start", "End"],
          line: 6,
          rows: [{ line: 7, cells: ["FY2026", "2026-01-01", "2026-12-31"] }],
        },
      ],
    },
    {
      heading: "Financials and credit metrics",
      level: 3,
      line: 10,
      blocks: [
        {
          type: "table",
          headers: ["Metric", "FY2026", "Unit"],
          line: 11,
          rows: [
            { line: 12, cells: ["(Total debt plus financing obligations) / EBITDA", "5.4", "x"] },
          ],
        },
      ],
    },
  ];
  const props = fixture([entry]);
  props.view.catalogue = {
    id: "first",
    issuer: "A",
    name: "A",
    title: "",
    date: "2027-01-01",
    period: "",
    sector: "",
    metrics: { cash: { value: 0, unit: "US$m", period: "2026-12-31" } },
  };
  render(<Modules {...props} />);
  expect(screen.queryByText(/Lease-adjusted gross leverage is/)).toBeNull();
  expect(screen.getByText(lead)).toBeVisible();
});

function renderModule(extra: Partial<OutputEntry["output"]>, withBottomLine = false) {
  const entry = output("c", true);
  entry.output = { ...entry.output, module: "CP-2", ...extra };
  entry.sections = [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    ...(withBottomLine
      ? [
          {
            heading: "Bottom line",
            level: 3,
            line: 2,
            blocks: [
              {
                type: "text" as const,
                line: 3,
                end: 3,
                text: "Reported liquidity covers the next payment.",
              },
            ],
          },
        ]
      : []),
    {
      heading: "Confidence inputs",
      level: 3,
      line: 4,
      blocks: [
        {
          type: "table",
          headers: ["Input", "Value"],
          line: 5,
          rows: [{ line: 6, cells: ["Coverage", "High"] }],
        },
      ],
    },
  ];
  const props = fixture([]);
  props.view.modules[0] = { ...props.view.modules[0], outputs: [entry] } as View["modules"][number];
  props.view.entries = [entry];
  return render(<Modules {...props} module="CP-2" />);
}

it("places a published zero and its confidence band in the module header with a separate trace", async () => {
  renderModule({ confidence: { value: 0, band: "Insufficient Information" } }, true);
  const header = within(screen.getByRole("region", { name: "Credit analysis" })); // G-6
  const score = within(header.getByRole("group", { name: "Confidence score" }));
  expect(score.getByText("0", { exact: true })).toBeVisible(); // G-9: the ring gauge draws no "/ 100"
  expect(score.getByRole("meter")).toHaveAttribute("aria-valuenow", "0");
  expect(score.getByText("Insufficient Information")).toBeVisible();
  expect(screen.queryByText("Confidence score")).toBeNull();
  expect(header.getByText("Reported liquidity covers the next payment.")).toBeVisible();
  expect(header.getByRole("button", { name: "Show sources for the bottom line" })).toBeVisible();
  fireEvent.click(score.getByRole("button", { name: "Show sources for the confidence score" }));
  expect(await screen.findByRole("dialog")).toHaveTextContent("Coverage");
});

it("shows the published confidence score with its band", () => {
  renderModule({ confidence: { value: 72, band: "Medium" } });
  const score = screen.getByRole("group", { name: "Confidence score" });
  expect(score).toHaveTextContent("72");
  expect(score).not.toHaveTextContent("/ 100"); // G-9: the ring gauge draws no "/ 100"
  expect(score).toHaveTextContent("Medium");
  expect(
    within(score).getByRole("button", { name: "Show sources for the confidence score" }),
  ).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Confidence inputs" })).toBeNull();
});

it("shows why there is no score", () => {
  renderModule({ confidence: { missing: "The confidence inputs could not be read." } });
  expect(screen.getByRole("group", { name: "Confidence score" })).toHaveTextContent(
    "Not scored: The confidence inputs could not be read.",
  );
});

it("draws nothing for a run that predates the score", () => {
  renderModule({});
  expect(screen.queryByText("Confidence score")).toBeNull();
  expect(screen.queryByRole("group", { name: "Confidence score" })).toBeNull();
});

it("skips no heading level on a module page that draws a relationship map", () => {
  const map = {
    type: "table" as const,
    line: 20,
    headers: ["From", "Relationship", "Edge type", "To", "Evidence"],
    rows: [{ line: 21, cells: ["A", "Owns", "Ownership", "B", "Source 1"] }],
  };
  const entry: OutputEntry = {
    selected: true,
    output: {
      id: "m",
      module: "CP-2",
      label: "m",
      href: "",
      sha256: "m".repeat(64),
      maps: [{ name: "credit-risk transmission", table: 20 }],
    },
    sections: [
      {
        heading: "Bottom line",
        level: 3,
        line: 10,
        blocks: [{ type: "text", line: 11, end: 11, text: "A verdict." }],
      },
      { heading: "Transmission", level: 3, line: 19, blocks: [map] },
    ],
  };
  const props = fixture([]);
  props.view.modules[0] = { ...props.view.modules[0], outputs: [entry] } as View["modules"][number];
  props.view.entries = [entry];
  const { container } = render(<Modules {...props} module="CP-2" />);
  expect(screen.getByRole("heading", { name: "Credit-risk transmission" })).toBeInTheDocument();
  const levels = Array.from(container.querySelectorAll("h1,h2,h3,h4,h5,h6"), (node) =>
    Number(node.tagName.slice(1)),
  );
  levels.forEach((level, at) => {
    expect(level).toBeLessThanOrEqual((levels[at - 1] ?? 1) + 1);
  });
});

afterEach(cleanup);

const CODE = /\(CP-[A-Za-z0-9]+\)/;
type Sections = OutputEntry["sections"];

// These cases exercise generic passage rendering on a module without a fixed template.
function renderSections(sections: Sections, extra: Partial<OutputEntry["output"]> = {}) {
  const entry = output("c", true);
  const module = "CP-2B";
  entry.output = { ...entry.output, module, ...extra };
  entry.sections = sections;
  const props = fixture([]);
  props.view.modules[0] = {
    id: module,
    name: "Credit analysis",
    state: "Delivered",
    outputs: [entry],
  };
  props.view.entries = [entry];
  return render(<Modules {...props} module={module} />);
}

const FINDINGS: Sections[number] = { heading: "Findings", level: 2, line: 1, blocks: [] };

it("drops the code of a named module from a row's trace drawer statement", async () => {
  renderSections([
    FINDINGS,
    {
      heading: "Cash position",
      level: 3,
      line: 3,
      blocks: [
        {
          type: "table",
          line: 4,
          headers: ["Item", "Amount", "Source"],
          rows: [
            {
              line: 6,
              cells: [
                "Cash runway",
                "14 months",
                "Financial foundation (CP-1); filing.pdf, page 3",
              ],
            },
          ],
        },
      ],
    },
  ]);
  expect(document.body.textContent).not.toMatch(CODE);
  fireEvent.click(screen.getByRole("button", { name: "Show records" }));
  fireEvent.click(screen.getByRole("button", { name: "Show sources for Cash runway" }));
  const drawer = await screen.findByRole("dialog");
  expect(drawer.textContent).toContain("Financial foundation");
  expect(drawer.textContent).toContain("filing.pdf, page 3");
  expect(drawer.textContent).not.toMatch(CODE);
});

it("drops the code of a named module from a paragraph's trace drawer statement", async () => {
  renderSections([
    FINDINGS,
    {
      heading: "Credit implication",
      level: 3,
      line: 3,
      blocks: [
        {
          type: "text",
          line: 4,
          end: 5,
          text: "Cash covers the year, as Liquidity (CP-2D) sets out.\nBasis: Liquidity (CP-2D)",
        },
      ],
    },
  ]);
  fireEvent.click(screen.getByRole("button", { name: "Show sources for this passage" }));
  const drawer = await screen.findByRole("dialog");
  expect(drawer.textContent).toContain("as Liquidity sets out");
  expect(drawer.textContent).not.toMatch(CODE);
});

it("tints the Modules passage that opened sources until Escape closes them", async () => {
  renderSections([
    FINDINGS,
    {
      heading: "Credit implication",
      level: 3,
      line: 3,
      blocks: [{ type: "text", line: 4, end: 4, text: "Cash covers the year." }],
    },
  ]);
  const source = screen.getByRole("button", { name: "Show sources for this passage" });
  fireEvent.click(source);
  const drawer = await screen.findByRole("dialog");
  expect(source).toHaveAttribute("aria-expanded", "true");
  const item = source.closest("[data-trace-item]");
  expect(item?.matches(':has([aria-expanded="true"])')).toBe(true);
  await waitFor(() => {
    expect(drawer.contains(document.activeElement)).toBe(true);
  });
  fireEvent.keyDown(document.activeElement ?? drawer, { key: "Escape" });
  await waitFor(() => expect(source).toHaveAttribute("aria-expanded", "false"));
  expect(item?.matches(':has([aria-expanded="true"])')).toBe(false);
});

it("drops the code from a calculation node's source in the trace drawer", async () => {
  renderSections([
    FINDINGS,
    {
      heading: "Key findings",
      level: 3,
      line: 3,
      blocks: [
        {
          type: "text",
          line: 4,
          end: 5,
          text: "Contractual principal is USD 25,068 million.\nBasis: calculation C05",
        },
      ],
    },
    {
      heading: "Calculations",
      level: 2,
      line: 20,
      blocks: [
        {
          type: "table",
          line: 21,
          headers: ["ID", "Calculation", "Inputs", "Result", "Source"],
          rows: [
            {
              line: 23,
              cells: [
                "C05",
                "Contractual principal",
                "24880 +188",
                "25068",
                "Financial foundation (CP-1); filing.pdf, pages 73-73",
              ],
            },
          ],
        },
      ],
    },
  ]);
  fireEvent.click(screen.getByRole("button", { name: "Show sources for this passage" }));
  const drawer = await screen.findByRole("dialog");
  expect(drawer.textContent).toContain("Contractual principal");
  expect(drawer.textContent).toContain("filing.pdf, pages 73-73");
  expect(drawer.textContent).not.toMatch(CODE);
});

it("names a row's trace control without the code in the Module cell", () => {
  renderSections([
    FINDINGS,
    {
      heading: "What changed: the analysis",
      level: 3,
      line: 3,
      blocks: [
        {
          type: "table",
          line: 4,
          headers: ["Module", "Status", "Cause", "Why"],
          rows: [
            { line: 6, cells: ["Liquidity (CP-2D)", "Unchanged", "None", "Nothing differs."] },
          ],
        },
      ],
    },
  ]);
  fireEvent.click(screen.getByRole("button", { name: "Show records" }));
  expect(screen.getByRole("button", { name: "Show sources for Liquidity" })).toBeInTheDocument();
  const coded = screen
    .getAllByRole("button")
    .map((button) => button.getAttribute("aria-label") ?? button.textContent)
    .filter((name) => CODE.test(name));
  expect(coded).toEqual([]);
});

it("opens the confidence score's trace on the inputs the score was computed from", async () => {
  renderModule({ confidence: { value: 72, band: "Medium" } });
  fireEvent.click(
    within(screen.getByRole("group", { name: "Confidence score" })).getByRole("button", {
      name: "Show sources for the confidence score",
    }),
  );
  const drawer = await screen.findByRole("dialog");
  expect(drawer.textContent).not.toContain("Basis was not recorded for this item");
  expect(drawer.textContent).toContain("Coverage");
  expect(drawer.textContent).toContain("High");
});

it("draws the reader passages in order and a gap for the missing one", () => {
  const CONTRARY = "Contrary evidence and what would change the view";
  const text = (heading: string, line: number): Sections[number] => ({
    heading,
    level: 3,
    line,
    blocks: [{ type: "text", line: line + 1, end: line + 1, text: `${heading} says so.` }],
  });
  renderSections([
    FINDINGS,
    text("Limitations", 2),
    text("Bottom line", 4),
    text("Key findings", 6),
  ]);
  // The header carries the bottom line under the module's name; the passages follow in the owed order.
  const header = screen.getByRole("region", { name: "Credit analysis" }); // G-6
  expect(within(header).getByText("Bottom line says so.")).toBeVisible();
  // G-8: the limitation rows are not drawn on the page; they are listed in What's missing.
  const regions = ["Key findings", CONTRARY].map((name) =>
    screen.getByRole("region", { name: name }),
  ); // G-6
  [header, ...regions].slice(1).forEach((region, at) => {
    const before = [header, ...regions][at] as HTMLElement;
    expect(before.compareDocumentPosition(region) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
  expect(regions[1]).toHaveTextContent("Not established for this run");
  expect(screen.queryByText("Limitations says so.")).toBeNull();
});

it("draws no bottom-line gap beside the module's own summary", () => {
  renderSections(
    [
      FINDINGS,
      {
        heading: "Key findings",
        level: 3,
        line: 2,
        blocks: [{ type: "text", line: 3, end: 3, text: "Margins held." }],
      },
    ],
    { summary: { bottomLine: "Leverage is stable.", confidence: "", limitation: "", line: 3 } },
  );
  const header = within(screen.getByRole("region", { name: "Credit analysis" })); // G-6
  expect(header.getByText("Leverage is stable.")).toBeInTheDocument();
  expect(header.queryByText(/Not established for this run/)).not.toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Bottom line" })).not.toBeInTheDocument();
  const limitations = screen.getByRole("region", { name: "Limitations of this module" }); // G-6
  expect(limitations).toHaveTextContent("Not established for this run");
});

// A summary whose line the handoff does not hold has no trace; the header's control must not
// throw for it (the page before the frame drew the missing-trace marker instead).
it("draws a summary bottom line whose handoff line is not held, without a crash", () => {
  renderSections(
    [
      FINDINGS,
      {
        heading: "Key findings",
        level: 3,
        line: 2,
        blocks: [{ type: "text", line: 3, end: 3, text: "Margins held." }],
      },
    ],
    { summary: { bottomLine: "Leverage is stable.", confidence: "", limitation: "", line: 9 } },
  );
  expect(screen.getByText("Leverage is stable.")).toBeInTheDocument();
});

const CONTRARY_HEADING = "Contrary evidence and what would change the view";
const passage = (
  heading: string,
  line: number,
  text = `${heading} says so.`,
): Sections[number] => ({
  heading,
  level: 3,
  line,
  blocks: text ? [{ type: "text", line: line + 1, end: line + 1, text }] : [],
});
const gapOf = (name: string) => screen.getByRole("heading", { name }).closest("section");

it("gaps a passage whose section has no blocks", () => {
  renderSections([
    FINDINGS,
    passage("Bottom line", 2),
    passage("Key findings", 4),
    passage(CONTRARY_HEADING, 6, ""),
    passage("Limitations", 8),
  ]);
  expect(screen.queryByText("Limitations says so.")).toBeNull(); // G-8
  expect(gapOf(CONTRARY_HEADING)).toHaveTextContent("Not established for this run");
});

it("gaps a passage holding only a method note", () => {
  renderSections([
    FINDINGS,
    passage("Bottom line", 2),
    passage("Key findings", 4),
    passage(CONTRARY_HEADING, 6, "Module status: complete."),
    passage("Limitations", 8),
  ]);
  expect(screen.queryByText("Limitations says so.")).toBeNull(); // G-8
  expect(screen.queryByText("Module status: complete.")).not.toBeInTheDocument();
  expect(gapOf(CONTRARY_HEADING)).toHaveTextContent("Not established for this run");
});

it("shows the bottom-line gap when the summary band is dropped for a reference", () => {
  renderSections([FINDINGS, passage("Key findings", 2)], {
    summary: {
      bottomLine: "See report.pdf for the view.",
      confidence: "",
      limitation: "",
      line: 9,
    },
  });
  expect(screen.getByText("Key findings says so.")).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Credit analysis" })).toHaveTextContent(
    // G-6
    "Not established for this run",
  );
});

it("draws a nested section named like a passage and keeps the real passage", () => {
  renderSections([
    FINDINGS,
    passage("Bottom line", 2),
    passage("Key findings", 4),
    passage(CONTRARY_HEADING, 6),
    {
      heading: "Cash",
      level: 3,
      line: 8,
      blocks: [{ type: "text", line: 9, end: 9, text: "Cash is ample." }],
    },
    {
      heading: "Limitations",
      level: 4,
      line: 10,
      blocks: [{ type: "text", line: 11, end: 11, text: "Nested caveat on cash." }],
    },
    passage("Limitations", 12),
  ]);
  expect(screen.queryByText("Limitations says so.")).toBeNull(); // G-8
  expect(screen.getByText("Cash is ample.")).toBeInTheDocument();
  expect(screen.getByText("Nested caveat on cash.")).toBeInTheDocument();
});

it("picks the passage slot by role and line when a nested section of the same name comes first", () => {
  renderSections([
    FINDINGS,
    passage("Bottom line", 2),
    passage("Key findings", 4),
    passage(CONTRARY_HEADING, 6),
    {
      heading: "Cash",
      level: 3,
      line: 8,
      blocks: [{ type: "text", line: 9, end: 9, text: "Cash is ample." }],
    },
    {
      heading: "Limitations",
      level: 4,
      line: 10,
      blocks: [{ type: "text", line: 11, end: 11, text: "Nested caveat on cash." }],
    },
    passage("Limitations", 12),
  ]);
  // G-8: the real passage's rows are not drawn; the nested section stays a section of its own.
  expect(screen.queryByRole("region", { name: "Limitations of this module" })).toBeNull();
  expect(screen.queryByText("Limitations says so.")).toBeNull();
  const nested = within(screen.getByRole("region", { name: "Limitations" })); // G-6
  // C-S2-I2: a lead-less paragraph is drawn in full, no summary to open
  expect(nested.getByText("Nested caveat on cash.")).toBeVisible();
  const before = (first: string, second: string) =>
    Boolean(
      screen.getByText(first).compareDocumentPosition(screen.getByText(second)) &
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  // Ruling H1: Limitations follow Contrary evidence; the module's own sections come after.
  // G-8: the Limitations rows are not drawn, so only the sections' own order remains.
  expect(before("Cash is ample.", "Nested caveat on cash.")).toBe(true);
});

it("counts a passage drawn as a chart as present", () => {
  renderSections(
    [
      FINDINGS,
      passage("Bottom line", 2),
      passage("Key findings", 4),
      {
        heading: CONTRARY_HEADING,
        level: 3,
        line: 6,
        blocks: [
          {
            type: "table",
            line: 7,
            headers: ["Year", "Value"],
            rows: [{ line: 8, cells: ["2025", "4"] }],
          },
        ],
      },
      passage("Limitations", 10),
    ],
    { chartGaps: [{ title: "Chart", table: 7, unit: "x", columns: [1], gap: "no data" }] },
  );
  expect(screen.queryByText("Limitations says so.")).toBeNull(); // G-8
  expect(screen.queryByText(/The module wrote no such passage/)).not.toBeInTheDocument();
});

// docs/rulings/2026-11-16-reporting-currency-from-sources.md: the run's currency is CP-1's money
// unit, which the catalogue records with the run's cash figure.
it.each([
  ["GBPm", "Market levels are US market quotes in US dollars; this run reports in £m."],
  ["US$m", null],
])(
  "notes US market quotes on the security decisions of a %s run only when not USD",
  (unit, text) => {
    const entry = output("s", true);
    entry.output = { ...entry.output, module: "CP-3", label: "Security selection" };
    entry.sections = [
      FINDINGS,
      {
        heading: "Security decision summary",
        level: 3,
        line: 2,
        blocks: [
          {
            type: "table",
            line: 4,
            headers: [
              "Instrument",
              "Market level (1 Oct 2026)",
              "Rank",
              "Relative value",
              "Recommendation",
              "Source",
            ],
            rows: [
              {
                line: 6,
                cells: [
                  "Secured notes",
                  "$99.00; yield 7.00%",
                  "First lien",
                  "Fair",
                  "Neutral",
                  "p.1",
                ],
              },
            ],
          },
        ],
      },
    ];
    const props = fixture([]);
    props.view.modules = [
      { id: "CP-3", name: "Security selection", state: "Delivered", outputs: [entry] },
    ];
    props.view.entries = [entry];
    props.view.catalogue = {
      id: "first",
      issuer: "A",
      name: "A",
      title: "",
      date: "2026-11-01",
      period: "",
      sector: "",
      metrics: { cash: { value: "1250", unit, period: "2026-06-30" } },
    };
    render(<Modules {...props} module="CP-3" />);
    const decisions = screen.getByRole("region", { name: "Instrument decisions" }); // G-6
    if (text) expect(within(decisions).getByText(text)).toHaveAttribute("role", "note");
    else expect(within(decisions).queryByText(/US market quotes/)).toBeNull();
  },
);

it("D-03: draws a quiet Open News tab link on the CP-NEWS module page", () => {
  const entry = output("n", true);
  entry.output = { ...entry.output, module: "CP-NEWS", label: "Issuer news" };
  entry.sections = [
    FINDINGS,
    {
      heading: "Bottom line",
      level: 3,
      line: 2,
      blocks: [{ type: "text", line: 3, end: 3, text: "No material credit news in window." }],
    },
  ];
  const props = fixture([]);
  props.view.modules = [
    { id: "CP-NEWS", name: "Issuer news", state: "Delivered", outputs: [entry] },
  ];
  props.view.entries = [entry];
  render(<Modules {...props} module="CP-NEWS" />);
  const link = screen.getByRole("link", { name: "Open News tab" });
  expect(link).toBeVisible();
  expect(link).toHaveAttribute("href", "#news");
});

it("lists <= 3 word StageNav labels with matching DOM anchors across Tier 1, slots, Tier 2, and Records", () => {
  const entry = output("c", true);
  entry.output = { ...entry.output, module: "CP-1B", label: "Earnings & margin" };
  entry.sections = [
    FINDINGS,
    {
      heading: "Bottom line",
      level: 3,
      line: 2,
      blocks: [{ type: "text", line: 3, end: 3, text: "Margins held steady." }],
    },
    {
      heading: "Key findings",
      level: 3,
      line: 4,
      blocks: [{ type: "text", line: 5, end: 5, text: "Operating margin expanded 40 bps." }],
    },
    {
      heading: "Against the view",
      level: 3,
      line: 6,
      blocks: [{ type: "text", line: 7, end: 7, text: "Input inflation could compress margin." }],
    },
    {
      heading: "What would change it",
      level: 3,
      line: 8,
      blocks: [{ type: "text", line: 9, end: 9, text: "A 10% volume drop." }],
    },
    {
      heading: "Segment commentary",
      level: 3,
      line: 10,
      blocks: [{ type: "text", line: 11, end: 11, text: "Aftermarket growth stayed resilient." }],
    },
  ];
  const props = fixture([]);
  props.view.modules = [
    { id: "CP-1B", name: "Earnings & margin", state: "Delivered", outputs: [entry] },
  ];
  props.view.entries = [entry];
  render(<Modules {...props} module="CP-1B" />);

  expect(screen.getByRole("region", { name: "Counter-case" })).toBeVisible();
  expect(screen.getByRole("heading", { level: 4, name: "Against the view" })).toBeVisible();
  expect(screen.getByRole("heading", { level: 4, name: "What would change it" })).toBeVisible();

  const onThisPage = screen.getByRole("list", { name: "On this page" });
  const buttons = within(onThisPage).getAllByRole("button");
  const labels = buttons.map((button) => (button.querySelector("span")?.textContent ?? "").trim());
  expect(labels).toEqual(["Bottom line", "Key findings", "Counter-case", "Commentary", "Records"]);
  for (const label of labels) {
    expect(label.split(/\s+/).filter(Boolean).length).toBeLessThanOrEqual(3);
  }
  for (const id of [
    "module-bottom-line",
    "module-key-findings",
    "module-contrary",
    "module-commentary",
    "module-records",
  ]) {
    expect(document.getElementById(id)).not.toBeNull();
  }
});

it("ModuleNarrativeBand returns null when both keyFindings and counterSections are empty (G-5)", () => {
  const { container } = render(
    <ModuleNarrativeBand
      narrative={{
        keyFindings: [],
        counterSections: [],
        sectionLines: new Set(),
        inlineTableLines: new Set(),
      }}
      entry={output("e", true)}
      folder="r"
    />,
  );
  expect(container).toBeEmptyDOMElement();
});

it("slotRowsBesideGauges emits Findings gap once only when an assessed non-data module lacks Tier 1", () => {
  const cp1bEmpty = output("e", true);
  cp1bEmpty.output.module = "CP-1B";
  expect(slotRowsBesideGauges(cp1bEmpty, [])).toEqual([
    {
      kind: "unfilled-slot",
      module: "CP-1B",
      severity: null,
      reason: "Findings: not in this run",
      dedupKey: "CP-1B|unfilled-slot|findings",
    },
  ]);
  expect(
    slotRowsBesideGauges(cp1bEmpty, [
      {
        slot: {
          id: "findings",
          size: "prose",
          title: "Findings",
          label: "Findings",
          read: () => null,
        },
        filled: null,
      },
    ]),
  ).toHaveLength(1);

  const cp1cEmpty = output("c", true);
  cp1cEmpty.output.module = "CP-1C";
  expect(slotRowsBesideGauges(cp1cEmpty, [])).toEqual([]);

  const cp0Empty = output("z", true);
  cp0Empty.output.module = "CP-0";
  expect(slotRowsBesideGauges(cp0Empty, [])).toEqual([]);
});

it("resolves reader-safe module slugs like issuer-news to CP-NEWS while withholding unknown slugs", () => {
  const newsOutput: OutputEntry = {
    selected: true,
    output: {
      id: "news-1",
      module: "CP-NEWS",
      label: "Issuer news",
      href: "",
      sha256: "9".repeat(64),
    },
    sections: [],
  };
  const props = fixture([output("a", true)]);
  props.view.entries.push(newsOutput);
  props.view.modules.push({
    id: "CP-NEWS",
    name: "Issuer news",
    state: "Delivered",
    outputs: [newsOutput],
  });

  const { rerender } = render(<Modules {...props} module="issuer-news" />);
  expect(screen.getByRole("heading", { level: 2, name: "Issuer news" })).toBeInTheDocument();

  rerender(<Modules {...props} module="CP-NEWS" />);
  expect(screen.getByRole("heading", { level: 2, name: "Issuer news" })).toBeInTheDocument();

  rerender(<Modules {...props} module="no-such-module" />);
  expect(screen.getByText("This module is unavailable in the published run.")).toBeInTheDocument();
});

// U16-08 and U16-16 answer key (frozen; the fixer may not edit these cases). jsdom has no layout,
// so scroll-driven tracking is not keyed here: gap: browser proof needed.
function legacyPage(module: string, name: string) {
  const entry = output("legacy", true);
  entry.output = { ...entry.output, module, label: name };
  entry.sections = sectionsOf(
    readFileSync(resolve(__dirname, "../../../../../proof/handoffs/CP-NEWS.md"), "utf8"),
  );
  const props = fixture([]);
  props.view.modules = [{ id: module, name, state: "Delivered", outputs: [entry] }];
  props.view.entries = [entry];
  render(<Modules {...props} module={module} />);
}

const railEntries = () =>
  within(screen.getByRole("list", { name: "On this page" })).getAllByRole("button");

const LABEL_ANCHOR: Record<string, string> = {
  "Bottom line": ANCHOR.bottomLine,
  "Key findings": ANCHOR.findings,
  "Contrary evidence": ANCHOR.contrary,
  Limitations: ANCHOR.limitations,
  "Statements and records": ANCHOR.records,
};

it.each([
  ["U16-08", "CP-NEWS", "Issuer news"],
  ["U16-16", "CP-ZZ9", "Older module"],
])("%s marks exactly one On this page entry current on a legacy page", (_row, module, name) => {
  legacyPage(module, name);
  const current = railEntries().filter(
    (entry) => entry.getAttribute("aria-current") === "location",
  );
  expect(current).toHaveLength(1);
});

it.each([
  ["U16-08", "CP-NEWS", "Issuer news"],
  ["U16-16", "CP-ZZ9", "Older module"],
])("%s lists only sections that mount on a legacy page", (_row, module, name) => {
  Element.prototype.scrollIntoView = vi.fn();
  legacyPage(module, name);
  const entries = railEntries();
  expect(entries.length).toBeGreaterThan(0);
  for (const entry of entries) {
    const anchor = LABEL_ANCHOR[(entry.textContent ?? "").trim()];
    if (anchor) expect(document.getElementById(anchor)).not.toBeNull();
    else expect(document.querySelector('[id^="module-section-"]')).not.toBeNull();
  }
});

it("U16-16 leaves a module with no saved output a way out beyond the module list", () => {
  const props = fixture([]);
  props.view.modules = [{ id: "CP-ZZ9", name: "Older module", state: "Not run", outputs: [] }];
  render(<Modules {...props} module="CP-ZZ9" />);
  expect(screen.getByRole("heading", { name: "Module output unavailable" })).toBeInTheDocument();
  const exits = screen
    .getAllByRole("link")
    .filter((link) => link.closest("nav") === null)
    .map((link) => link.getAttribute("href") ?? "");
  expect(exits.some((href) => href === "#modules" || href.startsWith("#evidence"))).toBe(true);
});
