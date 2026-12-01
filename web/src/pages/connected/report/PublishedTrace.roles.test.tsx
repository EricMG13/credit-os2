import { fireEvent, render, screen, within } from "@testing-library/react";
import { evidencePath, type Block, type OutputEntry, type Snapshot } from "../publishedReport";
import { PublishedSource, PublishedTraceProvider } from "./PublishedTrace";

const table = (headers: string[], cells: string[][]): Block => ({
  type: "table",
  line: 5,
  headers,
  rows: cells.map((row, index) => ({ line: index + 7, cells: row })),
});

function paneFor(
  block: Block,
  subject: string,
  line = 5,
  heading = "Chart data: leverage",
  extra: OutputEntry["sections"] = [],
  repeats: string[] = [],
) {
  const entry: OutputEntry = {
    selected: true,
    output: {
      id: "case/CP-1.md",
      module: "CP-1",
      label: "Financial foundation",
      href: "CP-1.md",
      sha256: "a".repeat(64),
    },
    sections: [{ heading, level: 3, line: 3, blocks: [block] }, ...extra],
  };
  const snapshot = { chips: {} } as Snapshot;
  render(
    <PublishedTraceProvider snapshot={snapshot} folder="case" entries={[entry]} route="overview">
      <PublishedSource
        href={evidencePath("case", entry, line)}
        name={subject}
        context={
          repeats.length
            ? { heading: subject, statement: "", details: [], notes: { gaps: repeats } }
            : undefined
        }
      >
        View source
      </PublishedSource>
    </PublishedTraceProvider>,
  );
  const source = screen.getByRole("button", {
    name: repeats.length ? /^Sources ·/u : `Show sources for ${subject}`,
  });
  fireEvent.click(source);
  return { source, pane: within(screen.getByRole("dialog")) };
}

it("keeps each chart row's written amounts, periods and units when the icon points to the chart", () => {
  const { pane } = paneFor(
    table(
      ["Period", "Gross leverage", "Net leverage", "Unit"],
      [
        ["FY2024 / 2024-09-30", "6.53", "4.88", "x"],
        ["FY2023 / 2023-09-30", "6.27", "5.17", "x"],
      ],
    ),
    "leverage",
  );
  const figures = within(pane.getByRole("region", { name: "Findings" }));
  figures.getByText("Written figures · 2 rows").click();
  for (const phrase of [
    "FY2024 / 2024-09-30",
    "6.53",
    "4.88",
    "FY2023 / 2023-09-30",
    "6.27",
    "5.17",
  ])
    expect(figures.getByText(phrase)).toBeVisible();
  expect(figures.getAllByText("x")).toHaveLength(2);
});

it("keeps the whole derivation on opening even when the calculation lives in another section", () => {
  const { pane } = paneFor(
    { type: "text", line: 5, end: 6, text: "Free cash flow was 7.\nBasis: calculation C19." },
    "free cash flow",
    5,
    "Findings",
    [
      {
        heading: "Calculations",
        line: 8,
        level: 2,
        blocks: [
          {
            type: "table",
            line: 10,
            headers: ["ID", "Calculation", "Operation", "Result", "Source"],
            rows: [{ line: 12, cells: ["C19", "Free cash flow", "8 − 1", "7", "Annual.pdf"] }],
          },
        ],
      },
    ],
  );
  expect(pane.getByText(/C19 · Operation: 8 − 1/)).toBeVisible();
});

it("counts two identical stated reasons on different chart periods, without merging them", () => {
  const { source, pane } = paneFor(
    table(
      ["Period", "Interest income", "Unit"],
      [
        ["FY2024", "Not supplied: no split", "US$m"],
        ["FY2023", "Not supplied: no split", "US$m"],
      ],
    ),
    "interest income",
  );
  expect(source).toHaveAccessibleDescription("Sources · 2 gaps");
  const gaps = within(pane.getByRole("region", { name: "Limitations" }));
  expect(gaps.getAllByText("Not supplied: no split")).toHaveLength(2);
  expect(gaps.getByText("FY2024", { exact: false })).toBeVisible();
  expect(gaps.getByText("FY2023", { exact: false })).toBeVisible();
});

it("counts a chart gap once when its mark repeats the period and written reason", () => {
  const { source, pane } = paneFor(
    table(
      ["Period", "Amount", "Unit"],
      [["FY2027", "Not supplied: the schedule stops here", "US$m"]],
    ),
    "debt maturities",
    5,
    "Chart data: debt maturities",
    [],
    ["FY2027: Not supplied: the schedule stops here"],
  );
  expect(source).toHaveAccessibleName("Sources · 1 gap");
  const gaps = within(pane.getByRole("region", { name: "Limitations" }));
  expect(gaps.getAllByRole("listitem")).toHaveLength(1);
  expect(gaps.getByText("Not supplied: the schedule stops here")).toBeVisible();
});

it("keeps an unqualified chart gap separate from the same reason on a written row", () => {
  const { source, pane } = paneFor(
    table(["Period", "Amount", "Unit"], [["FY2027", "Not supplied: no schedule", "US$m"]]),
    "debt maturities",
    5,
    "Chart data: debt maturities",
    [],
    ["Not supplied: no schedule"],
  );
  expect(source).toHaveAccessibleName("Sources · 2 gaps");
  const gaps = within(pane.getByRole("region", { name: "Limitations" }));
  expect(gaps.getAllByText("Not supplied: no schedule")).toHaveLength(2);
});

it("preserves limitations on a figure-specific row, including prose in Source / Limitation", () => {
  const { source, pane } = paneFor(
    table(
      ["Period", "Net leverage", "Limitations", "Source / Limitation"],
      [["FY2024", "4.88", "Not available: the agreement was not read.", "Not the ratio tested."]],
    ),
    "Net leverage",
    7,
  );
  expect(source).toHaveAttribute("data-trace-state", "limitation");
  const sections = within(pane.getByRole("region", { name: "Limitations" }));
  expect(sections.getByText("Not available: the agreement was not read.")).toBeVisible();
  expect(sections.getByText("Not the ratio tested.")).toBeVisible();
});

it.each([
  ["The test was not run.", "note", "Basis was not recorded for this item", "Basis"],
  [
    "The test was not run.\nBasis: Annual.pdf, page 71",
    "source",
    "Annual.pdf, page 71",
    "Source references",
  ],
])("uses the same pane evidence to classify §1.3 state %s", (text, state, written, region) => {
  const { source, pane } = paneFor(
    { type: "text", line: 5, end: 6, text },
    "the test",
    5,
    "Findings",
  );
  expect(source).toHaveAttribute("data-trace-state", state);
  expect(within(pane.getByRole("region", { name: region })).getByText(written)).toBeVisible();
});
