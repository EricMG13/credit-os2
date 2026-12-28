import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import type { Trace } from "@/pages/library/slice";
import type { OutputEntry, Snapshot } from "../publishedReport";
import { evidenceHref, evidenceToken } from "../publishedReport";
import { PublishedSource, PublishedTraceProvider } from "./PublishedTrace";

afterEach(cleanup);

const entry: OutputEntry = {
  selected: true,
  output: {
    id: "case/CP-2.md",
    module: "CP-2",
    label: "CP-2",
    href: "CP-2.md",
    sha256: "a".repeat(64),
  },
  sections: [
    {
      heading: "Key findings",
      level: 2,
      line: 3,
      blocks: [
        { type: "text", line: 4, end: 4, text: "Cover is thin." },
        { type: "text", line: 5, end: 5, text: "No chip here." },
        { type: "text", line: 6, end: 6, text: "CP-1 prints two annual periods only." },
      ],
    },
  ],
};
const chip = (label: string, excerpt: string | null) => ({
  label,
  quote: null,
  excerpt,
  file: `${label}.pdf`,
  source: null,
  sha256: "c".repeat(64),
  reason: excerpt === null ? "page not in source text" : null,
});
const snapshot = {
  workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  chips: {
    "case/CP-2.md:4": [chip("one", "Quote one"), chip("two", null), chip("three", "Quote three")],
  },
} as unknown as Snapshot;

function drawer(line: number) {
  const trace: Trace = {
    title: "Sources for Findings",
    heading: "Findings",
    subtitle: "x",
    statement: "Cover is thin.",
    derivation: { label: "e", value: "", note: null, children: [] },
    excerpt: { quote: "first only", source: "one.pdf" },
    qualification: null,
    evidenceItem: evidenceToken(entry, line),
  };
  render(
    <PublishedTraceProvider snapshot={snapshot} folder="case" entries={[entry]} route="overview">
      <TraceDrawer trace={trace} evidenceHref="#e" isOpen onClose={() => {}} />
    </PublishedTraceProvider>,
  );
}

it("gives a drawer on any report page every citation of its line", () => {
  drawer(4);
  expect(screen.getByText("Quote one")).toBeVisible();
  expect(screen.getByText("Quote three")).toBeVisible();
  expect(screen.getByText("page not in source text")).toBeVisible();
  expect(screen.queryByText("first only")).toBeNull();
});

it("says no passage was recorded, as Evidence does, for a line with no chip", () => {
  drawer(5);
  expect(screen.getByText("No source passage was recorded for this item.")).toBeVisible();
});

it("draws the source control of an address it cannot resolve as the same trace chip, 32 px and 44 px on a phone", () => {
  render(
    <PublishedTraceProvider snapshot={snapshot} folder="case" entries={[entry]} route="overview">
      <PublishedSource href="/report/case#evidence/missing~1" name="cover">
        Open cover in Evidence
      </PublishedSource>
    </PublishedTraceProvider>,
  );
  const link = screen.getByRole("link", { name: "Open cover in Evidence" });
  expect(link).toHaveAttribute("href", "/report/case#evidence/missing~1");
  expect(link).toHaveClass("size-8", "max-[480px]:size-11");
});

it("names a module in the drawer and never shows its code", () => {
  render(
    <PublishedTraceProvider snapshot={snapshot} folder="case" entries={[entry]} route="overview">
      <PublishedSource href={evidenceHref("case", evidenceToken(entry, 6))} name="the limitation">
        Limitation
      </PublishedSource>
    </PublishedTraceProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Show sources for the limitation" }));
  const drawn = within(screen.getByRole("dialog"));
  expect(drawn.getByText("Financial foundation prints two annual periods only.")).toBeVisible();
  expect(screen.getByRole("dialog")).not.toHaveTextContent(/\bCP-\d/);
  expect(screen.getByRole("dialog")).toHaveTextContent("Handoff line 6");
  expect(document.documentElement.dataset.csDrawer).toBeUndefined();
});

it("tracks the latest opener of a published source and clears it on dismissal", async () => {
  const href = evidenceHref("case", evidenceToken(entry, 4));
  render(
    <PublishedTraceProvider snapshot={snapshot} folder="case" entries={[entry]} route="overview">
      <PublishedSource href={href} name="cover">
        Cover
      </PublishedSource>
      <PublishedSource href={href} name="the repeated cover">
        Repeated cover
      </PublishedSource>
    </PublishedTraceProvider>,
  );
  const first = screen.getByRole("button", { name: "Show sources for cover" });
  const second = screen.getByRole("button", { name: "Show sources for the repeated cover" });
  expect(first).toHaveAttribute("aria-expanded", "false");
  act(() => {
    first.focus();
  });
  fireEvent.click(first);
  expect(first).toHaveAttribute("aria-expanded", "true");
  expect(second).toHaveAttribute("aria-expanded", "false");

  const pane = screen.getByRole("dialog");
  await waitFor(() => {
    expect(pane.contains(document.activeElement)).toBe(true);
  });
  fireEvent.keyDown(document.activeElement ?? pane, { key: "Escape" });
  await waitFor(() => expect(first).toHaveAttribute("aria-expanded", "false"));
  await waitFor(() => expect(first).toHaveFocus());

  act(() => {
    second.focus();
  });
  fireEvent.click(second);
  expect(first).toHaveAttribute("aria-expanded", "false");
  expect(second).toHaveAttribute("aria-expanded", "true");
  const overlay = screen.getByRole("dialog").closest(".fixed.inset-0");
  assert(overlay);
  fireEvent.pointerDown(overlay, { pointerType: "mouse", button: 0 });
  fireEvent.click(overlay, { button: 0 });
  await waitFor(() => expect(second).toHaveAttribute("aria-expanded", "false"));
  await waitFor(() => expect(second).toHaveFocus());

  fireEvent.click(second);
  const close = within(screen.getByRole("dialog")).getByRole("button", { name: "Close" });
  fireEvent.click(close);
  await waitFor(() => expect(second).toHaveAttribute("aria-expanded", "false"));
  await waitFor(() => expect(second).toHaveFocus());
});

it("scrubs handoff jargon and sets data-cs-drawer only when hosted inside .cs-root", () => {
  const tableEntry: OutputEntry = {
    ...entry,
    output: { ...entry.output, id: "case/CP-2G.md", module: "CP-2G" },
    sections: [
      {
        heading: "Forecast inputs (machine-readable)",
        level: 2,
        line: 8,
        blocks: [
          {
            type: "table",
            line: 9,
            headers: ["Input", "Value"],
            rows: [{ line: 10, cells: ["Revenue growth", "4%"] }],
          },
        ],
      },
    ],
  };

  // Unrelated .cs-root elsewhere on the page must not affect a legacy non-.cs-root caller.
  const legacy = render(
    <div>
      <div className="cs-root" />
      <PublishedTraceProvider
        snapshot={snapshot}
        folder="case"
        entries={[tableEntry]}
        route="overview"
      >
        <PublishedSource href={evidenceHref("case", evidenceToken(tableEntry, 10))} name="inputs">
          Inputs
        </PublishedSource>
      </PublishedTraceProvider>
    </div>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Show sources for inputs" }));
  expect(screen.getByRole("dialog")).toHaveTextContent("Handoff line 10");
  expect(screen.getByRole("dialog")).toHaveTextContent("in this handoff");
  expect(document.documentElement.dataset.csDrawer).toBeUndefined();
  legacy.unmount();

  const cleanSheet = render(
    <div className="cs-root">
      <PublishedTraceProvider
        snapshot={snapshot}
        folder="case"
        entries={[entry, tableEntry]}
        route="overview"
      >
        <PublishedSource href={evidenceHref("case", evidenceToken(tableEntry, 10))} name="inputs">
          Inputs
        </PublishedSource>
        <PublishedSource href={evidenceHref("case", evidenceToken(entry, 6))} name="prose">
          Prose
        </PublishedSource>
      </PublishedTraceProvider>
    </div>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Show sources for inputs" }));
  const drawer = screen.getByRole("dialog");
  expect(drawer).toHaveTextContent("Source table row 10");
  expect(drawer).toHaveTextContent("in this source record");
  expect(drawer.textContent).not.toMatch(/\bhandoff\b/i);
  expect(document.documentElement.dataset.csDrawer).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  fireEvent.click(screen.getByRole("button", { name: "Show sources for prose" }));
  expect(screen.getByRole("dialog")).toHaveTextContent("Source line 6");
  expect(screen.getByRole("dialog").textContent).not.toMatch(/\bhandoff\b/i);
  cleanSheet.unmount();
  expect(document.documentElement.dataset.csDrawer).toBeUndefined();
});

it("wires cleanSheet into traceForLine and TraceDrawer inside .cs-root for Chart data rows", () => {
  const chartEntry: OutputEntry = {
    ...entry,
    output: { ...entry.output, id: "case/CP-1.md", module: "CP-1" },
    sections: [
      {
        heading: "Chart data: leverage",
        level: 3,
        line: 20,
        blocks: [
          {
            type: "table",
            line: 22,
            headers: ["Period", "Net debt / EBITDA", "Basis and limitation"],
            rows: [{ line: 24, cells: ["FY2025", "3.25x", "Original filing page 4"] }],
          },
        ],
      },
    ],
  };

  render(
    <div className="cs-root">
      <PublishedTraceProvider
        snapshot={snapshot}
        folder="case"
        entries={[chartEntry]}
        route="overview"
      >
        <PublishedSource href={evidenceHref("case", evidenceToken(chartEntry, 24))} name="leverage">
          Leverage
        </PublishedSource>
      </PublishedTraceProvider>
    </div>,
  );

  const source = screen.getByRole("button", { name: "Show sources for leverage" });
  expect(source).toHaveAttribute("data-trace-state", "note");
  fireEvent.click(source);
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).getByRole("heading", { level: 2, name: "Leverage" })).toBeVisible();
  expect(dialog).not.toHaveTextContent(/Chart data:/i);
  const claim = within(dialog).getByRole("region", { name: "Findings" });
  expect(within(claim).getByText("FY2025")).toBeVisible();
  expect(within(claim).getByText("3.25x")).toBeVisible();
  expect(claim).not.toHaveTextContent("Basis and limitation");
  expect(within(dialog).getByText("Original filing page 4")).toBeVisible();
  expect(dialog.querySelector(".cs-limitation")).not.toBeNull();
  expect(dialog.querySelector(".gap-hatch")).toBeNull();
});

it("does not mark Revenue as missing when only Adj. EBITDA is missing on the same row", () => {
  const chart: OutputEntry = {
    ...entry,
    sections: [
      {
        heading: "Chart data: revenue and EBITDA",
        level: 3,
        line: 20,
        blocks: [
          {
            type: "table",
            line: 21,
            headers: [
              "Period",
              "Revenue",
              "Adjusted EBITDA",
              "Reporting unit",
              "Basis and limitation",
            ],
            rows: [
              {
                line: 23,
                cells: [
                  "FY2024 / 2024-09-30",
                  "0",
                  "Not supplied: no EBITDA reconciliation",
                  "USD millions",
                  "Reported sales.",
                ],
              },
            ],
          },
        ],
      },
    ],
  };
  render(
    <PublishedTraceProvider snapshot={snapshot} folder="case" entries={[chart]} route="overview">
      <PublishedSource href={evidenceHref("case", evidenceToken(chart, 23))} name="Revenue">
        Revenue
      </PublishedSource>
      <PublishedSource href={evidenceHref("case", evidenceToken(chart, 23))} name="Adjusted EBITDA">
        Adjusted EBITDA
      </PublishedSource>
    </PublishedTraceProvider>,
  );
  const revenue = screen.getByRole("button", { name: "Show sources for Revenue" });
  const ebitda = screen.getByRole("button", { name: "Show sources for Adjusted EBITDA" });
  expect(revenue).toHaveAttribute("data-trace-state", "note");
  expect(ebitda).toHaveAttribute("data-trace-state", "gap");
  fireEvent.click(revenue);
  const pane = within(screen.getByRole("dialog"));
  expect(pane.getByRole("region", { name: "Findings" }).querySelector("dl")?.textContent).toBe(
    "Revenue0PeriodFY2024 / 2024-09-30Reporting unitUSD millions",
  );
  expect(pane.queryByText("Not supplied: no EBITDA reconciliation")).toBeNull();
});
