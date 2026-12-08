import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import type { LeadProps, ModuleSlot } from "./leads/types";
import { Modules } from "./Modules";
import { section, table, text } from "./fixtures/blocks";
import { regionNamed } from "./regionQueries";

const lead = vi.hoisted(() => ({
  current: undefined as undefined | ((props: LeadProps) => unknown),
}));
vi.mock("./leads", () => ({ leadFor: () => lead.current }));

afterEach(cleanup);
beforeEach(() => {
  lead.current = undefined;
});

function page(
  sections: Section[],
  extra: Partial<OutputEntry["output"]> = {},
  state = "Delivered",
) {
  const entry: OutputEntry = {
    selected: true,
    output: {
      id: "r/CP-2.md",
      module: "CP-2",
      label: "a",
      href: "",
      sha256: "a".repeat(64),
      ...extra,
    },
    sections,
  };
  const view = {
    entries: [entry],
    modules: [
      { id: "CP-1", name: "Financial foundation", state: "Delivered", outputs: [] },
      { id: "CP-2", name: "Fundamental credit", state, outputs: [entry] },
      { id: "CP-6", name: "Committee decision", state: "Delivered", outputs: [] },
    ],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  // The run's module table orders the reader's limitation rows (the header's source icon counts them).
  const run = {
    folder: "r",
    issuer: "Issuer",
    asOf: "2026-10-31",
    modules: { "CP-2": { outputs: ["r/CP-2.md"], default: "r/CP-2.md" } },
  } as unknown as PublishedRun;
  return render(
    <Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module="CP-2" />,
  );
}

const written: Section[] = [
  section("Findings", 2, 1),
  section("Bottom line", 3, 2, [
    text(3, "The credit is sound but thin."),
    text(4, "Cover is the risk."),
  ]),
  section("Key findings", 3, 5, [text(6, "Cover is 3.1x."), text(7, "Liquidity lasts to 2028.")]),
  section("Contrary evidence and what would change the view", 3, 8, [
    text(9, "A refinancing would."),
  ]),
  section("Metric table", 3, 10, [table(11, ["Metric", "FY2024"], [["Net leverage", "4.2x"]])]),
  section("Chart data: leverage", 3, 20, [
    table(21, ["Period", "Total debt / EBITDA"], [["FY2024", "4.2"]]),
  ]),
  section("Limitations", 3, 30, [text(31, "Only one period was supplied.")]),
];

it("draws the frame in reading order: header, findings beside the counter, limitations, records, next", () => {
  page(written, { charts: [{ table: 21, title: "Leverage", kind: "line" }] });
  const order = [
    screen.getByRole("heading", { level: 2, name: "Fundamental credit" }),
    regionNamed("Key findings"), // G-6
    regionNamed("Contrary evidence and what would change the view"), // G-6
    // G-8: the limitation rows are not drawn on the page.
    screen.getByRole("heading", { name: "Statements and records" }),
    screen.getByRole("link", { name: "Next module: Committee decision" }),
  ];
  expect(screen.queryByRole("region", { name: "Limitations of this module" })).toBeNull();
  expect(screen.getByRole("link", { name: "Next module: Committee decision" })).toHaveClass(
    "lg:col-span-12",
  );
  for (const [at, item] of order.entries())
    if (at)
      expect(order[at - 1]?.compareDocumentPosition(item)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  const header = screen.getByRole("region", { name: "Fundamental credit" }); // G-6
  expect(within(header).getByText("The credit is sound but thin.")).toBeVisible();
  expect(within(header).getByText("The credit is sound but thin.")).toBeVisible();
  expect(within(header).getByText("Cover is the risk.")).toBeVisible();
  expect(within(header).getByText("Credit · stage 3 of 5")).toBeVisible();
});

it("numbers the key findings and puts contrary evidence on the counter surface", () => {
  page(written);
  const findings = regionNamed("Key findings"); // G-6
  const items = within(findings).getAllByRole("listitem");
  const bodies = ["Cover is 3.1x.", "Liquidity lasts to 2028."];
  items.forEach((item, index) => {
    const content = within(item);
    // ruling 22: numbered "1." in written order
    expect(content.getByText(`${String(index + 1)}.`)).toBeVisible();
    // O-20: a lead-less paragraph is drawn in full, no disclosure
    expect(content.getByText(bodies[index] ?? "")).toBeVisible();
    expect(content.queryByText("Key findings", { selector: "summary" })).toBeNull();
  });
  expect(regionNamed(/^Contrary evidence/)).toHaveClass("bg-info-fill"); // G-6
});

it("draws no generic chart card: a chart's table is reachable in the records region instead", () => {
  page(written, { charts: [{ table: 21, title: "Leverage", kind: "line" }] });
  expect(screen.queryByRole("button", { name: "Chart" })).toBeNull();
  expect(screen.queryByText("4.2")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Show records" }));
  fireEvent.click(screen.getByRole("button", { name: /^Chart tables/ }));
  expect(screen.getByRole("heading", { level: 4, name: "Leverage" })).toBeVisible();
  expect(screen.getByText("4.2")).toBeVisible();
  fireEvent.click(
    within(screen.getByRole("group", { name: "Record kind" })).getByRole("button", {
      name: /^Statements/,
    }),
  );
  expect(screen.getByText("4.2x")).toBeVisible();
});

it("draws the module's lead directly under the header with the lead's props", () => {
  lead.current = vi.fn(({ entry }: LeadProps) => (
    <section aria-label="Lead">{entry.output.id}</section>
  ));
  page(written);
  const header = screen.getByRole("region", { name: "Fundamental credit" }); // G-6
  const drawn = regionNamed("Lead"); // G-6
  expect(drawn).toHaveTextContent("r/CP-2.md");
  expect(header.compareDocumentPosition(drawn)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  expect(drawn.compareDocumentPosition(regionNamed("Key findings"))).toBe(
    // G-6
    Node.DOCUMENT_POSITION_FOLLOWING,
  );
  const [props] = vi.mocked(lead.current).mock.calls[0] ?? [];
  expect(props?.entryIndex).toBe(0);
  expect(props?.run.folder).toBe("r");
  expect(props?.entry.output.module).toBe("CP-2");
});

it("draws nothing in the lead's place when a module has neither a lead nor typed figures", () => {
  const { container } = page(written);
  const header = screen.getByRole("region", { name: "Fundamental credit" }); // G-6
  expect(header.nextElementSibling).toBe(regionNamed("Key findings")); // G-6
  expect(container.querySelectorAll("[aria-label='Lead']")).toHaveLength(0);
});

it("draws a blocked module as not assessable with the reason as written", () => {
  page(
    [
      section("Findings", 2, 1),
      section("Bottom line", 3, 2, [
        text(3, "Not assessable: the executed documents were not supplied."),
      ]),
    ],
    {},
    "Not assessable",
  );
  const header = screen.getByRole("region", { name: "Fundamental credit" }); // G-6
  expect(header).toHaveClass("border-dashed");
  expect(within(header).getByText("Not assessable")).toBeVisible();
  expect(
    within(header).getByText("Not assessable: the executed documents were not supplied."),
  ).toBeVisible();
  expect(screen.queryByRole("region", { name: "Key findings" })).toBeNull();
});

it("draws the gap of each owed passage in place and lists a declared chart gap among the limitations", () => {
  page(
    [
      section("Findings", 2, 1),
      section("Bottom line", 3, 2, [text(3, "Thin.")]),
      section("Metric", 3, 4, [table(5, ["A", "B"], [["x", "1"]])]),
    ],
    {
      chartGaps: [
        { table: 5, title: "interest cover", gap: "Not supplied: cash interest is not stated" },
      ],
    },
  );
  for (const name of ["Key findings", "Contrary evidence and what would change the view"])
    expect(
      within(regionNamed(name)).getByText(/The module wrote no such passage/), // G-6
    ).toBeVisible();
  const limits = regionNamed("Limitations of this module"); // G-6
  expect(within(limits).getByText("interest cover: not drawn")).toBeVisible();
  expect(within(limits).getByText("Not supplied: cash interest is not stated")).toBeVisible();
  expect(within(limits).getByText(/The module wrote no such passage/)).toBeVisible();
  // Wording ruling: a gap sentence never says "handoff" to the reader.
  expect(screen.queryByText(/handoff/i)).toBeNull();
});

it("names the next module in stage order and links to it", () => {
  page(written);
  expect(screen.getByRole("link", { name: "Next module: Committee decision" })).toHaveAttribute(
    "href",
    "#modules/CP-6",
  );
});

it.each([
  ["holds only its Basis line", [text(3, "Basis: annual report, page 4")]],
  ["holds only a table", [table(3, ["Metric", "FY2024"], [["Cover", "3.1x"]])]],
])("says what is true when the Bottom line passage %s, and keeps what it holds", (_, blocks) => {
  page([section("Findings", 2, 1), section("Bottom line", 3, 2, blocks)]);
  const header = screen.getByRole("region", { name: "Fundamental credit" }); // G-6
  expect(within(header).getByText("This passage holds no text.")).toBeVisible();
  expect(within(header).queryByText(/no such passage/)).toBeNull();
  const block = blocks[0];
  if (block?.type === "table") expect(within(header).getByText("3.1x")).toBeVisible();
  else
    expect(
      within(header).getByRole("button", { name: "Show sources for Bottom line" }),
    ).toBeVisible();
});

it("draws no confidence meter for a module that is not assessable or unreadable", () => {
  const confidence = { value: 89, band: "High" };
  const blocked = [
    section("Findings", 2, 1),
    section("Bottom line", 3, 2, [text(3, "Not assessable: the documents were not supplied.")]),
  ];
  page(blocked, { confidence }, "Not assessable");
  expect(screen.queryByRole("group", { name: "Confidence score" })).toBeNull();
  cleanup();
  page([], { confidence, parseError: "the front matter is not valid YAML" });
  expect(screen.queryByRole("group", { name: "Confidence score" })).toBeNull();
  cleanup();
  // A delivered module keeps its meter.
  page(written, { confidence });
  expect(screen.getByRole("group", { name: "Confidence score" })).toBeVisible();
});

it("states an unreadable handoff once, with its reason, and no passage gaps", () => {
  page([], { parseError: "the front matter is not valid YAML" });
  expect(
    screen.getAllByText(
      /This module's output could not be read into sections: the front matter is not valid YAML/,
    ),
  ).toHaveLength(1);
  expect(screen.queryByText(/no such passage/)).toBeNull();
});

it("draws a rowless table in a passage as its stated gap, not an empty tile", () => {
  page([
    section("Findings", 2, 1),
    section("Bottom line", 3, 2, [text(3, "Thin.")]),
    section("Key findings", 3, 4, [table(5, ["Metric", "FY2024"], [])]),
  ]);
  const findings = regionNamed("Key findings"); // G-6
  expect(within(findings).getByText("This table has no rows.")).toBeVisible();
});

it("counts no limitation for a paragraph that holds only its Basis line", () => {
  page([
    ...written.filter(({ heading }) => heading !== "Limitations"),
    section("Limitations", 3, 30, [
      text(31, "Basis: annual report, page 9"),
      text(32, "One period only."),
    ]),
  ]);
  // G-8: the rows are not drawn; the header's source icon counts the one limitation.
  expect(screen.queryByRole("region", { name: "Limitations of this module" })).toBeNull();
  expect(screen.queryByText("One period only.")).toBeNull();
  expect(
    within(screen.getByRole("region", { name: "Fundamental credit" })).getByRole("button", {
      // G-6
      name: /^Sources · 1 limitation/,
    }),
  ).toBeVisible();
});

it("keeps a declared module's slots in order across handoff shapes and lists unused sections in Records", () => {
  const slots: ModuleSlot[] = [
    {
      id: "leverage",
      label: "Leverage",
      title: "Net leverage",
      size: "metric", // G-6
      read({ entry }) {
        const selected = entry.sections.find(({ heading }) =>
          ["Metric table", "Legacy leverage"].includes(heading),
        );
        const block = selected?.blocks.find((item) => item.type === "table");
        return selected && block
          ? { content: block.rows[0]?.cells[1], sectionLines: [selected.line] }
          : null;
      },
    },
    {
      id: "outlook",
      label: "Outlook",
      title: "Outlook by horizon",
      size: "prose", // G-6
      read: () => null,
    },
  ];
  lead.current = Object.assign(() => <p>Legacy body</p>, { slots });
  const assertOrder = () => {
    const nav = within(screen.getByRole("list", { name: "On this page" }));
    return nav.getAllByRole("button").map((button) => button.querySelector("span")?.textContent);
  };
  const first = page([
    ...written,
    section("Supporting trace", 3, 25, [text(26, "Basis: archive.pdf, page 2")]),
  ]);
  const header = screen.getByRole("region", { name: "Fundamental credit" }); // G-6
  // G-6: the header counts the unfilled slot beside its reader rows; a gap outranks a limitation.
  const limitation = within(header).getByRole("button", { name: /^Sources · 1 gap$/ }); // G-6
  expect(limitation).toHaveAttribute("data-trace-state", "gap"); // G-6
  fireEvent.click(limitation);
  const pane = within(screen.getByRole("dialog"));
  expect(pane.getByText("Only one period was supplied.")).toBeVisible();
  // G-8: the pane's Evidence link opens the module's rows in What's missing.
  expect(pane.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    "#evidence/missing/CP-2",
  );
  fireEvent.click(pane.getByRole("button", { name: "Close" }));
  expect(regionNamed("Net leverage")).toHaveTextContent("4.2x"); // G-6
  // G-6: the unfilled slot draws no card; the navigator still lists it as a gap and the header counts it.
  expect(screen.queryByRole("region", { name: "Outlook by horizon" })).toBeNull(); // G-6
  expect(screen.queryByRole("button", { name: "Outlook · gap" })).toBeNull(); // G-5: no dead link
  fireEvent.click(within(header).getByRole("button", { name: /^Sources · 1 gap$/ })); // G-6
  expect(within(screen.getByRole("dialog")).getByText("Outlook: not in this run")).toBeVisible(); // G-6
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }));
  // Tier 1 renders Key findings and Counter-case centrally above BentoGrid, never duplicated into Records.
  const findings = regionNamed("Findings");
  expect(within(findings).getByText("Cover is 3.1x.")).toBeVisible();
  expect(findings.compareDocumentPosition(regionNamed("Net leverage"))).toBe(
    Node.DOCUMENT_POSITION_FOLLOWING,
  );
  fireEvent.click(screen.getByRole("button", { name: "Show records" }));
  expect(screen.getByRole("link", { name: "Supporting trace" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-25$/),
  );
  expect(screen.queryByRole("link", { name: "Key findings" })).toBeNull();
  expect(screen.queryByText("Legacy body")).toBeNull();
  expect(assertOrder()).toEqual([
    "Bottom line",
    "Key findings",
    "Counter-case",
    "Leverage",
    "Records",
  ]); // G-5: no entry for the unfilled Outlook;

  first.unmount();
  page([
    section("Findings", 2, 1),
    section("Legacy leverage", 3, 42, [table(43, ["Metric", "FY2023"], [["Leverage", "5x"]])]),
    section("Historical footnote", 3, 51, [text(52, "Only audited periods are included.")]),
    section("Unused note", 3, 60, [text(61, "Basis: archive.pdf, page 3")]),
  ]);
  expect(assertOrder()).toEqual(["Bottom line", "Leverage", "Commentary", "Records"]); // G-5: no entry for the unfilled Outlook;
  expect(regionNamed("Net leverage")).toHaveTextContent("5x"); // G-6
  expect(
    within(regionNamed("Analytical commentary")).getByText("Only audited periods are included."),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "Bottom line · gap" })).toBeVisible();
  // G-8: no limitation row and no gap row, so no count is drawn (nothing collected is not "0").
  expect(screen.queryByText("0 limitations")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Show records" }));
  expect(screen.getByRole("link", { name: "Unused note" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-60$/),
  );
  expect(screen.queryByRole("link", { name: "Historical footnote" })).toBeNull();
});

it("counts the written limitations once in the header icon and lists them in its pane", () => {
  lead.current = Object.assign(() => null, { slots: [] });
  page([
    ...written.filter(({ heading }) => heading !== "Limitations"),
    section("Limitations", 3, 30, [
      text(
        31,
        "Lead: One period only\nOnly one period was supplied.\nBasis: annual-report.pdf, page 9",
      ),
      text(35, "Only one period was supplied."),
      text(37, "Basis: archive.pdf, page 4"),
      text(39, "The forward case has no refinancing assumptions."),
    ]),
  ]);

  const header = within(screen.getByRole("region", { name: "Fundamental credit" })); // G-6
  expect(header.queryByText("Only one period was supplied.")).toBeNull();
  fireEvent.click(header.getByRole("button", { name: "Sources · 2 limitations" }));

  const pane = within(screen.getByRole("dialog"));
  const limitations = within(pane.getByRole("region", { name: "Limitations" }));
  expect(limitations.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    "Only one period was supplied.",
    "The forward case has no refinancing assumptions.",
  ]);
  // C-S2-T10: the limitation's Basis reference is read in the header's source pane, beside its limitation
  expect(pane.getByText("annual-report.pdf, page 9")).toBeVisible();
  expect(pane.queryByText("archive.pdf, page 4")).toBeNull();
  expect(pane.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    "#evidence/missing/CP-2",
  );
});
