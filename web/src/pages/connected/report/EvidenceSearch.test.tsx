import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import { ReportEvidence } from "./Evidence";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const sha = "a".repeat(64);
const entry: OutputEntry = {
  selected: true,
  output: { id: "case/CP-2.md", module: "CP-2", label: "CP-2", href: "CP-2.md", sha256: sha },
  sections: [
    {
      heading: "Key findings",
      level: 2,
      line: 3,
      blocks: [
        { type: "text", line: 4, end: 4, text: "Leverage rose to 5.1x.\nBasis: annual.pdf p.84" },
        { type: "text", line: 5, end: 5, text: "Cover is thin." },
      ],
    },
    {
      heading: "Gaps",
      level: 2,
      line: 10,
      blocks: [
        {
          type: "table",
          line: 11,
          headers: ["Gap", "Severity"],
          rows: [{ line: 12, cells: ["Leverage covenant not supplied", "High"] }],
        },
      ],
    },
  ],
};
const run = {
  folder: "case",
  evidence: {
    sources: [
      { name: "annual.pdf", type: "pdf", documentDate: null, readBy: ["CP-2"], sha256: "c0ffee" },
    ],
    unused: [],
    unrecorded: [],
    noSourcesModules: [],
    handoffs: [],
    zip: null,
    downloads: [],
    record: { hashes: [], instructions: [], calls: [], cap: null },
  },
} as unknown as PublishedRun;
const snapshot = {
  workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  chips: {},
} as unknown as Snapshot;

function show(target = "find") {
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  render(
    <ReportEvidence
      snapshot={snapshot}
      run={run}
      entries={[entry]}
      target={target}
      mode="synthetic"
    />,
  );
  return screen.queryByRole("searchbox", { name: "Search evidence" });
}
const type = (box: HTMLElement | null, value: string) => {
  if (!box) throw new Error("Expected the Find a figure search field");
  fireEvent.change(box, { target: { value } });
};

it("keeps the four tabs before the search field and starts Find a figure empty", () => {
  const box = show();
  const tabs = screen.getByRole("navigation", { name: "Evidence sections" });
  if (!box) throw new Error("Expected the Find a figure search field");
  expect(tabs.compareDocumentPosition(box) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.queryByRole("heading", { name: /^Handoff lines/ })).toBeNull();
});
it("lists matches grouped by kind with counts, each opening its trace address or row", () => {
  type(show(), "leverage");
  const lines = within(screen.getByRole("region", { name: "Handoff lines" }));
  const gaps = within(screen.getByRole("region", { name: "Gaps" }));
  expect(screen.getByRole("heading", { name: "Handoff lines (1)" })).toBeVisible();
  expect(lines.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
    `/report/case#evidence/case%2FCP-2.md~${sha}-4`,
  ]);
  expect(screen.getByRole("heading", { name: "Gaps (1)" })).toBeVisible();
  expect(
    gaps.getByRole("link", { name: "Show sources for Leverage covenant not supplied" }),
  ).toHaveAttribute("href", `/report/case#evidence/case%2FCP-2.md~${sha}-12`);
  expect(screen.queryByRole("heading", { name: /^Sources/ })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Highest gaps" })).toBeNull();
});

it("finds a source by hash prefix and opens that file's row on Sources", () => {
  type(show(), "C0FFEE");
  expect(screen.getByRole("heading", { name: "Sources (1)" })).toBeVisible();
  expect(screen.getByRole("link", { name: "annual.pdf" })).toHaveAttribute(
    "href",
    "#evidence/sources/-/file-0",
  );
});

it("announces counts and shows an empty Find a figure after clearing", () => {
  const box = show();
  type(box, "leverage");
  expect(screen.getByRole("status")).toHaveTextContent(
    "2 matches: 1 handoff line, 0 sources, 1 gap",
  );
  type(box, "zzz");
  expect(screen.getByRole("status")).toHaveTextContent("No match for “zzz”");
  type(box, "");
  expect(screen.getByRole("status")).toBeEmptyDOMElement();
  expect(screen.queryByRole("heading", { name: /^Handoff lines/ })).toBeNull();
});
it("caps a long list, says so, and keeps document order", () => {
  const many: OutputEntry = {
    ...entry,
    sections: [
      {
        heading: "Findings",
        level: 2,
        line: 1,
        blocks: Array.from({ length: 60 }, (_, i) => ({
          type: "text" as const,
          line: 100 + i,
          end: 100 + i,
          text: `Item ${String(i)} mentions leverage`,
        })),
      },
    ],
  };
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  render(
    <ReportEvidence
      snapshot={snapshot}
      run={run}
      entries={[many]}
      target="find"
      mode="synthetic"
    />,
  );
  type(screen.getByRole("searchbox", { name: "Search evidence" }), "leverage");
  expect(screen.getByRole("heading", { name: "Handoff lines (60)" })).toBeVisible();
  const links = within(screen.getByRole("region", { name: "Handoff lines" })).getAllByRole("link");
  expect(links).toHaveLength(50);
  expect(screen.getByText("Showing the first 50 of 60, in document order.")).toBeVisible();
});

it("echoes at most 80 characters of a long query", () => {
  const box = show();
  type(box, "z".repeat(5000));
  const text = screen.getByRole("status").textContent;
  expect(text.length).toBeLessThan(120);
  expect(text).toContain("…");
});

it("drops the query and shows the address when the address changes, as after a click on a result", () => {
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  const props = { snapshot, run, entries: [entry], mode: "synthetic" as const };
  const view = render(<ReportEvidence {...props} target="find" />);
  type(screen.getByRole("searchbox", { name: "Search evidence" }), "leverage");
  expect(screen.getByRole("heading", { name: "Handoff lines (1)" })).toBeVisible();
  view.rerender(<ReportEvidence {...props} target={`case%2FCP-2.md~${sha}-4`} />);
  expect(screen.getByRole("searchbox", { name: "Search evidence" })).toHaveValue("");
  expect(screen.queryByRole("heading", { name: /^Handoff lines/ })).toBeNull();
  expect(screen.getByRole("region", { name: "Fundamental credit handoff" })).toBeVisible();
  type(screen.getByRole("searchbox", { name: "Search evidence" }), "annual");
  view.rerender(<ReportEvidence {...props} target="sources" />);
  expect(screen.queryByRole("searchbox", { name: "Search evidence" })).toBeNull();
  expect(screen.getByRole("heading", { name: /^Used by a module/ })).toBeVisible();
});

it("shows possible terms in the search field", () => {
  expect(show()).toHaveAttribute("placeholder", "A figure, a phrase, a file name or a hash");
});

it("keeps the four tabs while searching and marks the typed words", () => {
  const box = show();
  const tabs = screen.getByRole("navigation", { name: "Evidence sections" });
  type(box, "leverage rose");
  expect(tabs).toBeVisible();
  const first = within(screen.getByRole("region", { name: "Handoff lines" })).getAllByRole(
    "listitem",
  )[0];
  expect([...(first?.querySelectorAll("mark") ?? [])].map((mark) => mark.textContent)).toEqual([
    "Leverage",
    "rose",
  ]);
  type(box, "");
  expect(tabs).toBeVisible();
});

it("lands on the file's row when a source result is followed", async () => {
  show("sources/-/file-0");
  const row = screen.getByRole("row", { name: /annual\.pdf/ });
  expect(row).toHaveAttribute("id", "evidence-source-0");
  expect(row).toHaveAttribute("aria-current", "true");
  await waitFor(() => {
    expect(row).toHaveFocus();
  });
  // No module is chosen by that address.
  expect(screen.getByRole("combobox", { name: "Module" })).toHaveValue("");
});

it("lands on the trace when a result or a trace control opens a handoff line", async () => {
  show(`case%2FCP-2.md~${sha}-4`);
  // The trace is still headed for a screen reader; focus goes to the claim tile itself.
  expect(
    screen.getByRole("heading", { name: "Trace: Fundamental credit, handoff line 4" }),
  ).toBeInTheDocument();
  const landing = screen.getByRole("region", { name: "The claim" });
  await waitFor(() => {
    expect(landing).toHaveFocus();
  });
});

it("draws a handoff's own words on Evidence with modules named, not coded", () => {
  const coded: OutputEntry = {
    ...entry,
    sections: [
      {
        heading: "Limitations (CP-2)",
        level: 2,
        line: 3,
        blocks: [
          { type: "text", line: 4, end: 4, text: "CP-1 prints two annual periods; see CP-1.md." },
        ],
      },
    ],
  };
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  render(
    <ReportEvidence
      snapshot={snapshot}
      run={run}
      entries={[coded]}
      target={`case%2FCP-2.md~${sha}`}
      mode="synthetic"
    />,
  );
  const handoff = screen.getByRole("region", { name: "Fundamental credit handoff" });
  // A code inside a stored file name is a file name, and stays.
  expect(
    within(handoff).getByText("Financial foundation prints two annual periods; see CP-1.md."),
  ).toBeVisible();
  expect(within(handoff).getByRole("heading", { name: /^Limitations/ })).not.toHaveTextContent(
    "CP-2",
  );
});

it("keeps search input value in sync while updating and clearing deferred results", async () => {
  const box = show();
  type(box, "leverage");
  expect(box).toHaveValue("leverage");
  await waitFor(() => {
    expect(screen.getByRole("status")).toHaveTextContent(
      "2 matches: 1 handoff line, 0 sources, 1 gap",
    );
    expect(screen.getByRole("heading", { name: "Handoff lines (1)" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "Gaps (1)" })).toBeVisible();
  });
  type(box, "");
  expect(box).toHaveValue("");
  await waitFor(() => {
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    expect(screen.queryByRole("heading", { name: /^Handoff lines/ })).toBeNull();
    expect(screen.queryByRole("heading", { name: /^Gaps/ })).toBeNull();
  });
});
