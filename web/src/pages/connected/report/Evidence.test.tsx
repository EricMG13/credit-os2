import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { hasRecordedGap, ReportEvidence } from "./Evidence";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";

const emptyEvidence = {
  sources: [],
  unused: [],
  unrecorded: [],
  noSourcesModules: [],
  handoffs: [],
  zip: null,
  downloads: [],
  record: { hashes: [], instructions: [], calls: [], cap: null },
};

function evidenceEntry(
  module: string,
  id: string,
  selected: boolean,
  blocks: OutputEntry["sections"][number]["blocks"],
): OutputEntry {
  return {
    output: {
      id,
      sha256: "a".repeat(64),
      module,
      label: "Saved alternate",
      href: `${id}.md`,
    },
    selected,
    sections: [{ heading: "Gaps", level: 2, line: 4, blocks }],
  };
}

function renderGaps(entries: OutputEntry[], module = "CP-1") {
  return renderEvidence(entries, `gaps/${module}`);
}

function renderEvidence(
  entries: OutputEntry[],
  target: string,
  evidence: PublishedRun["evidence"] = emptyEvidence,
  chips: Snapshot["chips"] = {},
) {
  const run = { folder: "case", evidence } as unknown as PublishedRun;
  const snapshot = {
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
    chips,
  } as unknown as Snapshot;
  return render(
    <ReportEvidence
      snapshot={snapshot}
      run={run}
      entries={entries}
      target={target}
      mode="synthetic"
    />,
  );
}

afterEach(cleanup);

describe("published evidence gaps", () => {
  it("does not count an explicit None handoff as a gap", () => {
    expect(hasRecordedGap([{ type: "text", line: 46, end: 46, text: "None." }])).toBe(false);
  });

  it("counts actual text and structured gap records", () => {
    expect(
      hasRecordedGap([
        { type: "text", line: 46, end: 46, text: "No current facility headroom was supplied." },
      ]),
    ).toBe(true);
    expect(
      hasRecordedGap([
        {
          type: "table",
          line: 47,
          headers: ["Item", "Reason"],
          rows: [{ line: 48, cells: ["Liquidity", "No dated forecast"] }],
        },
      ]),
    ).toBe(true);
    expect(hasRecordedGap([])).toBe(false);
  });

  it("excludes no-gap rows and the comparison ledger from gap counts", () => {
    expect(
      hasRecordedGap([
        {
          type: "table",
          line: 47,
          headers: ["Gap", "Severity"],
          rows: [{ line: 48, cells: ["None", ""] }],
        },
      ]),
    ).toBe(false);
    expect(
      hasRecordedGap([
        {
          type: "table",
          line: 47,
          headers: ["Earlier ref", "Current ref", "Limitation"],
          rows: [{ line: 48, cells: ["E1", "C1", "Different scope"] }],
        },
      ]),
    ).toBe(false);
  });

  it("renders each row from every module output, preserves effects, and links to the row line", () => {
    const saved = evidenceEntry("CP-1", "CP-1/alternate.md", false, [
      {
        type: "table",
        line: 5,
        headers: ["Gap", "Severity", "Effect"],
        rows: [
          { line: 6, cells: ["None.", "", "No effect"] },
          {
            line: 7,
            cells: ["Refinancing data unavailable", "High", "Could increase liquidity pressure"],
          },
        ],
      },
    ]);
    renderGaps([
      saved,
      evidenceEntry("CP-2G", "CP-2G/gaps.md", true, [
        { type: "text", line: 12, end: 12, text: "Different module gap." },
      ]),
    ]);

    expect(screen.getByRole("heading", { name: "Recorded gaps" })).toBeVisible();
    const ledger = within(screen.getByRole("table", { name: "Recorded gaps" }));
    // G-6: unfilled-slot rows are listed beside the register's own; these count the register's.
    expect(
      ledger.getAllByRole("row").filter((row) => !/not in this run/.test(row.textContent)), // G-6
    ).toHaveLength(2);
    expect(ledger.getByRole("row", { name: /Refinancing data unavailable/ })).toHaveTextContent(
      "Material",
    );
    expect(screen.getByText("Financial foundation · Saved alternate")).toBeVisible();
    expect(
      ledger.getByRole("link", { name: "Show sources for Refinancing data unavailable" }),
    ).toHaveAttribute(
      "href",
      `/report/case#evidence/${encodeURIComponent(saved.output.id)}~${saved.output.sha256}-7`,
    );
    expect(screen.queryByText("Different module gap.")).toBeNull();
  });

  it("uses the exact authored gap text in the flat Critical ledger", () => {
    const entry = evidenceEntry("CP-1", "CP-1/gaps.md", true, [
      {
        type: "table",
        line: 5,
        headers: ["Gap ID", "Gap", "Severity", "Effect"],
        rows: [
          { line: 6, cells: ["G-01", "None.", "", "No effect"] },
          {
            line: 7,
            cells: ["G-02", "Missing covenant schedule", "Critical", "Could hide a breach"],
          },
        ],
      },
    ]);
    renderGaps([entry]);
    const ledger = within(screen.getByRole("table", { name: "Recorded gaps" }));
    expect(ledger.getByRole("row", { name: /Missing covenant schedule/ })).toHaveTextContent(
      "Critical",
    );
    // G-6: unfilled-slot rows are listed beside the register's own; these count the register's.
    expect(
      ledger.getAllByRole("row").filter((row) => !/not in this run/.test(row.textContent)), // G-6
    ).toHaveLength(2);
    expect(screen.queryByText("G-02")).toBeNull();
  });

  it("preserves fallback titles, zero details, row order and source lines with sparse cells", () => {
    const entry = evidenceEntry("CP-1", "CP-1/fallback.md", true, [
      {
        type: "table",
        line: 5,
        headers: ["ID", "Severity", "Description", "Amount", "Empty", "Reason"],
        rows: [
          { line: 6, cells: ["G-1", " Critical ", " Missing debt ", "0", "", " Last "] },
          { line: 7, cells: ["G-2", "", "Sparse trailing cells"] },
          { line: 8, cells: ["G-3", "High"] },
          { line: 9, cells: ["G-4", "High", " N/A "] },
        ],
      },
    ]);
    renderGaps([entry]);
    const ledger = within(screen.getByRole("table", { name: "Recorded gaps" }));
    expect(ledger.getByRole("row", { name: /Missing debt/ })).toHaveTextContent("Critical");
    expect(ledger.getByRole("row", { name: /Sparse trailing cells/ })).toBeVisible();
    const links = ledger.getAllByRole("link", { name: /Show sources for/ });
    expect(links.map((link) => link.getAttribute("href"))).toEqual(
      [6, 7].map(
        (line) =>
          `/report/case#evidence/${encodeURIComponent(entry.output.id)}~${entry.output.sha256}-${String(line)}`,
      ),
    );
  });

  it("rejects ID-only rows and excludes only paired comparison ledgers", () => {
    expect(
      hasRecordedGap([
        {
          type: "table",
          line: 5,
          headers: ["ID", "Severity"],
          rows: [{ line: 6, cells: ["0", "Low"] }],
        },
      ]),
    ).toBe(false);
    expect(
      hasRecordedGap([
        {
          type: "table",
          line: 5,
          headers: ["Earlier ref", "Gap"],
          rows: [{ line: 6, cells: ["E1", "Missing current evidence"] }],
        },
      ]),
    ).toBe(true);
  });

  it("handles empty lists and an unknown module filter without showing another module's rows", () => {
    const empty = renderGaps([]);
    expect(screen.getByText("No gaps for this selection.")).toBeVisible();
    empty.unmount();
    renderGaps(
      [
        evidenceEntry("CP-2G", "CP-2G/gaps.md", true, [
          { type: "text", line: 12, end: 12, text: "Different module gap." },
        ]),
      ],
      "CP-unknown",
    );
    expect(screen.getByText("No gaps for this selection.")).toBeVisible();
    expect(screen.queryByText("Different module gap.")).toBeNull();
  });
});

it("does not repeat the retained-preview notice inside the Evidence page", () => {
  const run = { folder: "case", evidence: emptyEvidence } as unknown as PublishedRun;
  const snapshot = {
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
    chips: {},
    preview: { reason: "Retained method check; listing withheld." },
  } as unknown as Snapshot;
  render(
    <ReportEvidence snapshot={snapshot} run={run} entries={[]} target="summary" mode="synthetic" />,
  );
  expect(screen.queryByRole("note")).toBeNull();
  expect(screen.getByRole("heading", { name: "Evidence" })).toBeInTheDocument();
});

it("keeps filtered Trust coverage, alternate handoffs and source identities across evidence tabs", () => {
  const entries = [
    evidenceEntry("CP-1", "selected", true, []),
    evidenceEntry("CP-1", "alternate", false, []),
    evidenceEntry("CP-2G", "other", true, []),
  ];
  const source = {
    name: "Issuer filing",
    type: "PDF",
    documentDate: "2026-10-31",
    readBy: ["CP-1"],
    sha256: "source-digest",
  };
  const evidence = {
    ...emptyEvidence,
    sources: [source],
    unused: [{ ...source, name: "Other module", readBy: ["CP-2G"] }],
    unrecorded: [{ ...source, name: "Use unknown", sha256: null }],
  };
  const summary = renderEvidence(entries, "summary/CP-1", evidence);
  const coverage = within(
    screen.getByRole("table", { name: "Document coverage by period and type" }),
  );
  expect(coverage.getByRole("rowheader", { name: "Period not recorded" })).toBeVisible();
  expect(coverage.getByRole("row", { name: /Type not recorded/ })).toHaveTextContent("2");
  summary.unmount();
  const trace = renderEvidence(entries, "trace/CP-1", evidence);
  expect(
    screen.getByRole("link", { name: "Financial foundation · Saved alternate" }),
  ).toHaveAttribute("href", `/report/case#evidence/alternate~${"a".repeat(64)}`);
  expect(screen.queryByRole("link", { name: /Forward credit model/ })).toBeNull();
  trace.unmount();
  const sources = renderEvidence(entries, "sources/CP-1", evidence);
  expect(screen.getByText("Issuer filing")).toBeVisible();
  expect(screen.getByText("source-digest")).toBeVisible();
  expect(screen.getByText("Use unknown")).toBeVisible();
  expect(screen.queryByText("Other module")).toBeNull();
  expect(screen.queryByText("Supplied but unnamed in handoffs")).toBeNull();
  sources.unmount();
  renderEvidence(entries, "sources/CP-unknown", evidence);
  expect(screen.getByText("No issuer files are listed for CP-unknown.")).toBeVisible();
  expect(screen.queryByText("Issuer filing")).toBeNull();
});

it("does not admit a stale evidence address or display the handoff list for it", () => {
  const entry = evidenceEntry("CP-1", "saved", true, []);
  renderEvidence([entry], `saved~${"b".repeat(64)}`);
  expect(screen.getByRole("alert")).toHaveTextContent("Evidence link unavailable");
  expect(screen.queryByRole("heading", { name: "Handoffs" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Run evidence" })).toBeNull();
});

// Decision 9 (OQ-04, C5-011): supplied source files are listed only, never opened from the report.
it("lists retained files from the source inventory without a link to open them", () => {
  const sha256 = "d".repeat(64);
  const href = `/connected/sources/case/${sha256}/Issuer.txt`;
  renderEvidence([], "sources", {
    ...emptyEvidence,
    sources: [
      { name: "Issuer.txt", type: "txt", documentDate: null, readBy: [], sha256, href },
      {
        name: "Missing.txt",
        type: "txt",
        documentDate: null,
        readBy: [],
        sha256,
        sourceWarning: "Retained source is unavailable",
      },
    ],
  });
  expect(screen.getByText("Issuer.txt")).toBeVisible();
  expect(screen.queryByRole("link", { name: "Open source file: Issuer.txt" })).toBeNull();
  expect(document.querySelector(`a[href="${href}"]`)).toBeNull();
  expect(screen.queryByRole("link", { name: "Open source file: Missing.txt" })).toBeNull();
  expect(screen.getByText("Retained source is unavailable")).toBeVisible();
});

it("preserves citation identity, warnings and cited pages without links or invented detail", () => {
  const entry = evidenceEntry("CP-1", "case/CP-1.md", true, [
    { type: "text", line: 5, end: 5, text: "A dated facility confirmation was not supplied." },
  ]);
  const hash = "c".repeat(64);
  const href = `/connected/sources/case/${hash}/filing.txt`;
  const missing = {
    label: "Source identity missing",
    quote: null,
    excerpt: null,
    file: null,
    source: null,
    sha256: null,
    reason: null,
  };
  renderEvidence(
    [entry],
    `${encodeURIComponent(entry.output.id)}~${entry.output.sha256}`,
    emptyEvidence,
    {
      [`${entry.output.id}:5`]: [
        {
          ...missing,
          label: "Filing citation",
          file: "filing.txt",
          source: "Fallback should not replace filename",
          sha256: hash,
          href,
          pageHref: `${href}?page=2&end=3`,
          excerpt: "Exact retained source passage.",
          reason: "Printed page numbering differs.",
          quote_found: false,
        },
        { ...missing, label: "Named source only", source: "Issuer presentation" },
        missing,
        { ...missing, label: "Empty filename", file: "", source: "Do not coerce empty to missing" },
      ],
    },
  );
  const item = (label: string) => {
    const li = screen.getByText(label, { exact: true }).closest("li");
    if (!li) throw new Error(`Missing citation list item: ${label}`);
    return within(li);
  };
  const citation = item("Filing citation");
  expect(citation.getByText("filing.txt", { exact: true })).toBeVisible();
  expect(citation.queryByText("Fallback should not replace filename")).toBeNull();
  expect(citation.getByText("Exact retained source passage.").tagName).toBe("BLOCKQUOTE");
  expect(
    citation.getByText(
      "Printed page numbering differs. The recorded quote or value was not located on the cited page.",
    ),
  ).toBeVisible();
  expect(citation.queryAllByRole("link")).toEqual([]);
  expect(citation.getByText("Cited pages 2–3")).toBeVisible();
  expect(citation.getByText(hash).tagName).toBe("CODE");
  expect(item("Named source only").getByText("Issuer presentation")).toBeVisible();
  expect(item("Named source only").queryByRole("link")).toBeNull();
  expect(item("Source identity missing").queryByRole("link")).toBeNull();
  expect(item("Source identity missing").queryByText(hash)).toBeNull();
  expect(item("Empty filename").queryByText("Do not coerce empty to missing")).toBeNull();
});

const CODE = /\(CP-[A-Za-z0-9]+\)/;

it("drops the code of a named module from a gap row's traced detail", () => {
  const entry = evidenceEntry("CP-1", "out", true, [
    {
      type: "table",
      line: 5,
      headers: ["Gap", "Severity", "Effect"],
      rows: [{ line: 7, cells: ["No facility headroom", "High", "Limits Liquidity (CP-2D)"] }],
    },
  ]);
  renderEvidence([entry], `out~${entry.output.sha256}-7`);
  expect(document.body.textContent).toContain("Limits Liquidity");
  expect(document.body.textContent).not.toMatch(CODE);
});

it("draws a handoff's Sources row with the file name as stored", () => {
  const entry = evidenceEntry("CP-1", "out", true, []);
  entry.sections = [
    {
      heading: "Sources",
      level: 2,
      line: 4,
      blocks: [
        {
          type: "table",
          line: 5,
          headers: ["Source document name", "Use"],
          rows: [{ line: 7, cells: ["Deck (CP-1) Q3.pdf", "Liquidity figures"] }],
        },
      ],
    },
  ];
  renderEvidence([entry], `out~${"a".repeat(64)}`);
  expect(screen.getByRole("cell", { name: "Deck (CP-1) Q3.pdf" })).toBeInTheDocument();
});

// Owner ruling 2026-11-26: the symbol notation is for reader pages; Evidence keeps the raw cell.
it("draws a handoff table's Unit cells as the module wrote them, not as a currency symbol", () => {
  const entry = evidenceEntry("CP-1", "out", true, []);
  entry.sections = [
    {
      heading: "T4.4 Income statement",
      level: 3,
      line: 4,
      blocks: [
        {
          type: "table",
          line: 5,
          headers: ["Line item", "FY2024", "Unit"],
          rows: [
            { line: 7, cells: ["Net sales", "7940", "USD millions"] },
            { line: 8, cells: ["Operating income", "3,463", "GBP millions"] },
          ],
        },
      ],
    },
  ];
  renderEvidence([entry], `out~${"a".repeat(64)}`);
  expect(screen.getByRole("cell", { name: "USD millions" })).toBeVisible();
  expect(screen.getByRole("cell", { name: "GBP millions" })).toBeVisible();
  expect(document.body.textContent).not.toMatch(/\$m|£m/);
});

it.each(["Deck Q3.pdf", "Deck (CP-1) Q3.pdf"])(
  "lists the source record of a figure whose Basis names %j",
  (name) => {
    const entry = evidenceEntry("CP-1", "out", true, []);
    entry.sections = [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "Key findings",
        level: 3,
        line: 3,
        blocks: [
          { type: "text", line: 4, end: 5, text: `Cash covers the year.\nBasis: ${name}, page 3` },
        ],
      },
    ];
    const evidence = {
      ...emptyEvidence,
      sources: [
        {
          name,
          type: "PDF",
          documentDate: "2026-10-31",
          readBy: ["CP-1"],
          sha256: "source-digest",
        },
      ],
    } as unknown as PublishedRun["evidence"];
    renderEvidence([entry], `out~${"a".repeat(64)}-4`, evidence);
    expect(screen.getByRole("heading", { name: "How it was derived" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Source records" })).toBeInTheDocument();
  },
);

it("shows the service's comparison note in full on the Record tab", () => {
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  const note =
    "changes: not produced \u2014 cpos_live_not_accepted: CP-8 not accepted within bounds";
  const run = {
    folder: "case",
    evidence: emptyEvidence,
    changes: { note },
  } as unknown as PublishedRun;
  const snapshot = {
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  } as unknown as Snapshot;
  render(
    <ReportEvidence snapshot={snapshot} run={run} entries={[]} target="record" mode="synthetic" />,
  );
  // A comparison note opens the run record, so the link that sends a reader to it lands on it.
  expect(
    screen.getByText("Show the run record", { selector: "summary" }).closest("details"),
  ).toHaveAttribute("open");
  expect(screen.getByText("Comparison note:")).toBeVisible();
  expect(screen.getByText(note)).toBeVisible();
  vi.unstubAllGlobals();
});

it("renders a tableError block diagnostic with its message and line number in Evidence without crashing", () => {
  const entry = evidenceEntry("CP-2A", "out", true, []);
  entry.sections = [
    {
      heading: "Findings",
      level: 2,
      line: 1,
      blocks: [],
    },
    {
      heading: "T2DS.1 Scenarios",
      level: 3,
      line: 10,
      blocks: [
        {
          type: "tableError",
          line: 12,
          message: "Malformed table separator at line 13",
          raw: "| Scenario ID | Name |\n| --- |",
        },
      ],
    },
  ];
  renderEvidence([entry], `out~${"a".repeat(64)}-12`);
  const diagnostic = within(
    screen.getByRole("note", { name: "Table parse diagnostic at line 12" }),
  );
  expect(diagnostic.getByText(/Malformed table separator at line 13/)).toBeVisible();
  expect(diagnostic.getByText(/Line 12/)).toBeVisible();
  expect(diagnostic.getByText(/\| Scenario ID \| Name \|/)).toBeVisible();
  cleanup();

  // Also works in whole-handoff view and inside FORECAST_INPUTS without accessing block.text.
  const forecastEntry = evidenceEntry("CP-2G", "out-2g", true, []);
  forecastEntry.sections = [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    {
      heading: "Forecast inputs (machine-readable)",
      level: 3,
      line: 4,
      blocks: [
        {
          type: "tableError",
          line: 6,
          message: "Malformed table at line 7",
          raw: "| Field | Value |\n| Broken |",
        },
      ],
    },
  ];
  renderEvidence([forecastEntry], `out-2g~${"a".repeat(64)}-6`);
  expect(screen.getByText(/Line 6: Malformed table at line 7/)).toBeVisible();
});

describe("a text block and a fault block on one line", () => {
  const sha = "a".repeat(64);
  const entry = () => {
    const item = evidenceEntry("CP-1B", "out", true, []);
    item.sections = [
      {
        heading: "Findings",
        level: 2,
        line: 4,
        blocks: [
          { type: "text", line: 5, end: 5, text: "Some text\nBasis: Original filing, page 1." },
          { type: "tableError", line: 5, message: "Unclosed comment at line 5", raw: "<!-- note" },
        ],
      },
    ];
    return item;
  };
  const chips = {
    "out:5": [{ source: "Original filing", excerpt: "Exact retained excerpt." }],
  } as unknown as Snapshot["chips"];

  it("draws with no duplicate React key", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
    renderEvidence([entry()], `out~${sha}-5`, emptyEvidence, chips);
    const keyWarnings = error.mock.calls.filter((call) =>
      call.some((part) => String(part).includes("same key")),
    );
    error.mockRestore();
    expect(keyWarnings).toEqual([]);
  });

  it("gives the anchor id to the first block only", () => {
    renderEvidence([entry()], `out~${sha}-5`, emptyEvidence, chips);
    expect(document.querySelectorAll(`[id="evidence-out~${sha}-5"]`)).toHaveLength(1);
  });

  it("draws the diagnostic straight after the paragraph, with no chips of its own", () => {
    renderEvidence([entry()], `out~${sha}-5`, emptyEvidence, chips);
    const note = screen.getByRole("note", { name: "Table parse diagnostic at line 5" });
    const diagnostic = note.parentElement;
    const paragraph = diagnostic?.previousElementSibling;
    expect(paragraph).toHaveAttribute("id", `evidence-out~${sha}-5`);
    expect(paragraph).toHaveTextContent("Some text");
    expect(diagnostic).not.toHaveAttribute("id");
    expect(diagnostic).not.toHaveTextContent("Exact retained excerpt.");
    expect(diagnostic?.querySelector("ul")).toBeNull();
  });
});
