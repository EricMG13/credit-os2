import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { PublishedTraceProvider } from "./PublishedTrace";
import { readMeasure } from "./forecastData";
import { CaseFigure, ForecastHeader, ForecastStats } from "./ForecastHeader";

const run = { folder: "current", issuer: "Northbridge" } as PublishedRun;

function forward(text: string): OutputEntry {
  return {
    selected: true,
    output: {
      id: "forward",
      sha256: "b".repeat(64),
      module: "CP-2G",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      { heading: "Findings", level: 2, line: 17, blocks: [] },
      {
        heading: "Bottom line",
        level: 3,
        line: 19,
        blocks: [{ type: "text", line: 21, end: 21, text }],
      },
    ],
  };
}
const view = (entries: OutputEntry[]) =>
  ({
    catalogue: undefined,
    lead: undefined,
    entries,
    modules: [{ id: "CP-2G", name: "Forward credit model", state: "Delivered", outputs: entries }],
    models: [],
  }) as unknown as ReportView;

function header(entries: OutputEntry[], onSelect = vi.fn()) {
  return render(
    <ForecastHeader
      run={run}
      view={view(entries)}
      preview={false}
      handoff={entries[0]}
      cases={[
        { name: "Base case", rawGroup: "Base case", hatched: false },
        {
          name: "Downside shock",
          rawGroup: "Downside case",
          hatched: true,
          absent: "No net leverage figure for this case.",
        },
      ]}
      current="Base case"
      onSelect={onSelect}
      basis={[{ label: "Units", value: "USD millions" }]}
      hasModel
    />,
  );
}

it("leads with the forward model's bottom line in its words, with one trace", () => {
  header([forward("Net leverage falls to 3.05x by FY2027 and cover never drops below 3.01x.")]);
  const tile = within(screen.getByRole("region", { name: "Forecast" }));
  expect(
    tile.getByText("Net leverage falls to 3.05x by FY2027 and cover never drops below 3.01x."),
  ).toBeInTheDocument();
  expect(tile.getByRole("link", { name: "Source for the forward view" })).toHaveAttribute(
    "href",
    expect.stringContaining("-21") as string,
  );
  expect(tile.getByText("USD millions")).toBeInTheDocument();
  expect(tile.getByText("Forward credit model, delivered")).toBeInTheDocument();
});

function twoParagraphs() {
  const entry = forward("Net leverage falls to 3.05x.");
  entry.sections[1]?.blocks.push({
    type: "text",
    line: 23,
    end: 23,
    text: "Cover stays above 3.01x.",
  });
  return entry;
}

it("tints the forward view's lead without tinting its continuation", () => {
  const entry = twoParagraphs();
  const snapshot: Snapshot = {
    catalogue: { real: [] },
    workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  };
  render(
    <PublishedTraceProvider
      snapshot={snapshot}
      folder={run.folder}
      entries={[entry]}
      route="forecast"
    >
      <ForecastHeader
        run={run}
        view={view([entry])}
        preview={false}
        handoff={entry}
        cases={[]}
        current={undefined}
        onSelect={vi.fn()}
        basis={[]}
        hasModel
      />
    </PublishedTraceProvider>,
  );
  const tile = within(screen.getByRole("region", { name: "Forecast" }));
  const source = tile.getByRole("button", { name: "Show sources for the forward view" });
  fireEvent.click(source);
  const owner = source.closest('[data-trace-item]:has([aria-expanded="true"])');
  expect(owner).toContainElement(tile.getByText("Net leverage falls to 3.05x."));
  expect(owner).not.toContainElement(tile.getByText("Cover stays above 3.01x."));
});

it("U17-06 traces each authored Forecast paragraph at its written line", () => {
  header([twoParagraphs()]);
  const tile = within(screen.getByRole("region", { name: "Forecast" }));
  const lead = tile.getByText("Net leverage falls to 3.05x.", { exact: true });
  const continuation = tile.getByText("Cover stays above 3.01x.", { exact: true });
  expect(lead).toBeVisible();
  expect(continuation).toBeVisible();
  expect(tile.getByText("USD millions")).toBeVisible();
  expect(tile.getByRole("radio", { name: "Base case" })).toHaveAttribute("aria-checked", "true");

  const prefix = `/report/current#evidence/forward~${"b".repeat(64)}`;
  const sources = tile.getAllByRole("link");
  const leadSource = sources.find((link) => link.getAttribute("href") === `${prefix}-21`);
  expect(leadSource?.closest("[data-trace-item]")).toContainElement(lead);
  expect(leadSource?.closest("[data-trace-item]")).not.toContainElement(continuation);

  expect(sources.map((link) => link.getAttribute("href"))).toContain(`${prefix}-23`);
  const continuationSource = sources.find((link) => link.getAttribute("href") === `${prefix}-23`);
  expect(continuationSource).toBeVisible();
  expect(continuationSource).toHaveAccessibleName();
  expect(continuationSource?.closest("[data-trace-item]")).toContainElement(continuation);
  expect(continuationSource?.closest("[data-trace-item]")).not.toContainElement(lead);
});

it("switches case from the header and marks a case with no leverage path", () => {
  const onSelect = vi.fn();
  header([forward("The view.")], onSelect);
  // G-10: case chips are radios in a toolbar; a hatched case carries its reason in its name.
  const cases = within(screen.getByRole("radiogroup", { name: "Case" }));
  expect(cases.getByRole("radio", { name: "Base case" })).toHaveAttribute("aria-checked", "true");
  fireEvent.click(
    cases.getByRole("radio", { name: "Downside shock: No net leverage figure for this case." }),
  );
  expect(onSelect).toHaveBeenCalledWith("Downside shock");
  // G-10: the chip's own name carries the lead's words; the separate "Hatched:" note is gone.
  expect(screen.queryByText(/^Hatched/)).toBeNull();
});

it("draws the gap in place of the bottom line when the forward model did not run", () => {
  render(
    <ForecastHeader
      run={run}
      view={{ ...view([]), modules: [] }}
      preview={false}
      handoff={undefined}
      cases={[]}
      current={undefined}
      onSelect={vi.fn()}
      basis={[]}
      hasModel={false}
    />,
  );
  expect(screen.getByText("Forward credit model did not run in this run.")).toBeInTheDocument();
  expect(screen.queryByRole("radiogroup", { name: "Case" })).toBeNull();
});

const value = (exact: string) => ({ status: "value", exact, display: `${exact}x` });
const COLUMNS = ["FY2025E", "FY2026E", "FY2027E"].map((period) => ({
  label: period,
  group: "Base case",
}));
const modelOf = (rows: Record<string, unknown[]>) => ({
  cashflow: {
    columns: COLUMNS,
    rows: Object.entries(rows).map(([label, cells]) => ({
      label,
      band: "",
      kind: "",
      total: false,
      cells,
    })),
  },
});
const leverageOf = (model: unknown) =>
  readMeasure(model, "net leverage", /^Net leverage\b/, {
    pattern: /net debt \/ Adj EBITDA/,
    basis: "net debt over Adj EBITDA",
  });
const coverOf = (model: unknown) => readMeasure(model, "interest cover", /^Interest coverage\b/);

function stats(model: unknown, folderView = view([])) {
  render(
    <ForecastStats
      view={folderView}
      folder="current"
      leverage={leverageOf(model)}
      cover={coverOf(model)}
      group="Base case"
      caseName="Base case"
      basis="Base case · Adj EBITDA"
    />,
  );
  return within(screen.getByLabelText("Forecast figures"));
}

it("labels its selections as selections: highest and lowest published years, ties and gaps named", () => {
  const strip = stats(
    modelOf({
      "Net leverage (net debt / Adj EBITDA)": [value("5.65"), value("5.50"), value("5.65")],
      "Interest coverage": [
        value("3.40"),
        { status: "unavailable", display: "n.a.", reason: "Interest is zero" },
        value("3.90"),
      ],
    }),
  );
  expect(
    strip.getByText("Net leverage: highest published forecast year, Base case"),
  ).toBeInTheDocument();
  expect(strip.getAllByText("5.65x")).toHaveLength(2);
  // A tie is named, not resolved silently to one year.
  expect(strip.getByText("FY2025E and FY2027E")).toBeInTheDocument();
  expect(strip.getByText("Net leverage, FY2027E")).toBeInTheDocument();
  expect(strip.getByText(/from 5.65x in FY2025E/)).toBeInTheDocument();
  expect(
    strip.getByText("Interest cover: lowest published forecast year, Base case"),
  ).toBeInTheDocument();
  expect(strip.getByText("3.40x")).toBeInTheDocument();
  // The year with no figure is named in the same cell, with the model's reason.
  expect(strip.getByText("FY2026E not calculated: Interest is zero")).toBeInTheDocument();
  expect(strip.queryByText(/peak|minimum/i)).toBeNull();
  // The strip says only that no figure was read: each module's reason is whole in What breaks.
  expect(
    strip.getByText("No figure read: the reasons are in What breaks, and when"),
  ).toBeInTheDocument();
  expect(strip.queryByText(/did not run in this run/)).toBeNull();
  expect(strip.queryByText("0")).toBeNull();
});

it("counts a case's published years and names each year with no figure", () => {
  const strip = stats(
    modelOf({
      "Net leverage (net debt / Adj EBITDA)": [
        value("2.50"),
        value("2.20"),
        { status: "unavailable", display: "n.a.", reason: "EBITDA is not positive" },
      ],
      "Interest coverage": [
        value("5.0"),
        { status: "unavailable", display: "n.a.", reason: "Interest is zero" },
        { status: "unavailable", display: "n.a." },
      ],
    }),
  );
  // Three years, one without a figure: a highest year among the two that have one.
  expect(strip.getByText("2.50x")).toBeInTheDocument();
  // Named in the highest-year cell and as the reason the last year has no figure.
  expect(strip.getAllByText("FY2027E not calculated: EBITDA is not positive")).toHaveLength(2);
  // Cover has one figure: it is not a lowest year, and the other years are named.
  expect(
    strip.getByText(
      "Only FY2025E has a figure; FY2026E not calculated: Interest is zero; FY2027E not calculated",
    ),
  ).toBeInTheDocument();
  expect(strip.queryByText("5.0x")).toBeNull();
});

it("says what the lead says when the model publishes two rows and none on the stated basis", () => {
  const strip = stats(
    modelOf({
      "Net leverage (gross)": [value("3"), value("2"), value("1")],
      "Net leverage (covenant basis)": [value("4"), value("3"), value("2")],
    }),
  );
  const words =
    "The model publishes 2 net leverage rows: Net leverage (gross) and Net leverage (covenant basis). None is on net debt over Adj EBITDA, so none is drawn.";
  expect(strip.getAllByText(words)).toHaveLength(2);
  expect(strip.queryByText(/publishes no net leverage figure/)).toBeNull();
});

it("says why a stat is empty, never zero", () => {
  const strip = stats(modelOf({ Revenue: [value("1"), value("2"), value("3")] }));
  expect(strip.getAllByText("The model publishes no net leverage figure.")).toHaveLength(2);
  expect(strip.getByText("The model publishes no interest cover figure.")).toBeInTheDocument();
  expect(strip.queryByText(/^0/)).toBeNull();
});

it("says an unreadable forward-model handoff could not be read", () => {
  const unreadable = { ...forward("x"), output: { ...forward("x").output, parseError: "bad" } };
  header([unreadable]);
  expect(
    screen.getByText("Forward credit model's output could not be read; it is in Evidence."),
  ).toBeInTheDocument();
  expect(screen.queryByText(/wrote no bottom line/)).toBeNull();
});

it("draws the selected case's cash proxy as the model displays it, never rounded", () => {
  render(
    <CaseFigure
      option={{
        name: "Base case",
        rawGroup: "Base case",
        period: "FY2027E",
        value: 1234.5,
        units: "USD millions",
        description: undefined,
      }}
      display="1,234.50"
      notice={undefined}
      shownQualifications={[]}
    />,
  );
  expect(screen.getByText("1,234.50")).toBeInTheDocument();
  expect(screen.queryByText("1,234.5")).toBeNull();
  expect(screen.queryByText(/rounded/)).toBeNull();
});

it("offers no way to a forward model the run does not have", () => {
  render(
    <ForecastHeader
      run={run}
      view={{ ...view([]), modules: [] }}
      preview={false}
      handoff={undefined}
      cases={[]}
      current={undefined}
      onSelect={vi.fn()}
      basis={[]}
      hasModel={false}
    />,
  );
  expect(screen.queryByRole("link", { name: "Open module" })).toBeNull();
  // No model, no parts to go to.
  expect(screen.queryByRole("list", { name: "Parts of this page" })).toBeNull();
});

it("names the page's parts under the title and puts the keyboard inside the part asked for", () => {
  header([forward("The view.")]);
  // The grid tile as the page draws it: a region by name with its first control.
  render(
    <section aria-label="Forecast grid">
      <button type="button">Selected case</button>
    </section>,
  );
  const shown = vi.fn();
  // jsdom has no layout, so no scrollIntoView of its own.
  Element.prototype.scrollIntoView = shown;
  const index = within(screen.getByRole("list", { name: "Parts of this page" }));
  expect(index.getAllByRole("button").map((part) => part.textContent)).toEqual([
    "Grid",
    "Path",
    "What breaks",
    "Scope",
    "Assumptions",
  ]);
  fireEvent.click(index.getByRole("button", { name: "Grid" }));
  expect(shown).toHaveBeenCalledWith({ block: "start" });
  expect(screen.getByRole("button", { name: "Selected case" })).toHaveFocus();
});

it("states the bottom line under no label of its own: the sentence leads", () => {
  header([forward("Net leverage falls to 3.05x by FY2027.")]);
  const tile = within(screen.getByRole("region", { name: "Forecast" }));
  expect(tile.queryByText("Bottom line")).toBeNull();
  // The page title is one step above the tile titles under it.
  expect(tile.getByRole("heading", { level: 2, name: "Forecast" })).toHaveClass("text-h3");
});

// Verbatim from the replayed TDG handoff (CP-2G assumption register, row A02).
const REGISTER_HEADERS = [
  "assumption_id",
  "driver",
  "case",
  "period",
  "value/range",
  "unit",
  "class",
  "Source",
  "rationale",
];
const UPSIDE_ROW = [
  "A02",
  "Revenue growth",
  "Upside",
  "FY2025; FY2026; FY2027",
  "0.14; 0.10; 0.08",
  "ratio",
  "analyst_judgment",
  "TDG_2024-09-30_10-K_0001260221-24-000083_tdg-20240930.htm.jsonl, page 45",
  "Organic momentum closer to FY2024's 16.2% persists longer",
];

it("draws the module's own words for a case whose published model records no description", () => {
  const handoff: OutputEntry = {
    ...forward("x"),
    sections: [
      {
        heading: "T2H.3 Assumption register",
        level: 4,
        line: 90,
        blocks: [
          {
            type: "table",
            line: 92,
            headers: REGISTER_HEADERS,
            rows: [{ line: 94, cells: UPSIDE_ROW }],
          },
        ],
      },
    ],
  };
  render(
    <CaseFigure
      option={{
        name: "Upside",
        rawGroup: "Upside",
        period: "FY2027E",
        value: 1,
        units: "USD millions",
        description: undefined,
      }}
      display="8,630.8"
      notice={undefined}
      shownQualifications={[]}
      handoff={handoff}
    />,
  );
  expect(
    screen.getByText("Revenue growth: Organic momentum closer to FY2024's 16.2% persists longer"),
  ).toBeInTheDocument();
  expect(screen.queryByText("Case description not recorded.")).toBeNull();
});

it("still says no description is recorded when neither the model nor the handoff gives one", () => {
  render(
    <CaseFigure
      option={{
        name: "Upside",
        rawGroup: "Upside",
        period: "FY2027E",
        value: 1,
        units: "USD millions",
        description: undefined,
      }}
      display="8,630.8"
      notice={undefined}
      shownQualifications={[]}
      handoff={forward("x")}
    />,
  );
  expect(screen.getByText("Case description not recorded.")).toBeInTheDocument();
});

it("renders a Lead: line in headline typography and the multi-sentence body in text-body", () => {
  const lead = "Net leverage peaks at 2.78x in FY26E before easing to 2.68x by FY28E.";
  const body =
    "Revenue grows steadily across the forecast. EBITDA margin expands modestly. Cash generation covers capex and interest. Liquidity remains adequate throughout.";
  header([forward(`Lead: ${lead}\n${body}`)]);
  const tile = within(screen.getByRole("region", { name: "Forecast" }));
  const headline = tile.getByText(lead);
  const prose = tile.getByText(body);
  expect(headline).toHaveClass("lg:text-h1");
  expect(prose).toHaveClass("text-body");
  expect(prose).toHaveClass("max-w-[68ch]");
  expect(prose).not.toHaveClass("lg:text-h1");
});

it("formats a unit-bearing funding gap on the KPI strip through displayNumber", () => {
  const cp2d: OutputEntry = {
    selected: true,
    output: {
      id: "cp2d",
      sha256: "c".repeat(64),
      module: "CP-2D",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "T2E.5 Funding gap",
        level: 3,
        line: 3,
        blocks: [
          {
            type: "table",
            line: 5,
            headers: ["Line", "Value", "Unit"],
            rows: [{ line: 7, cells: ["Funding gap", "0", "USD millions"] }],
          },
        ],
      },
    ],
  };
  render(
    <ForecastStats
      view={view([cp2d])}
      folder="current"
      leverage={leverageOf(modelOf({}))}
      cover={coverOf(modelOf({}))}
      group="Base case"
      caseName="Base case"
      basis="Base case · Adj EBITDA"
    />,
  );
  expect(within(screen.getByLabelText("Forecast figures")).getByText("$0m")).toBeInTheDocument();
});

it("avoids duplicate #modules/CP-2G links in ForecastHeader and draws funding gap markers as gap text", () => {
  const cp2dDash: OutputEntry = {
    selected: true,
    output: {
      id: "cp2d",
      sha256: "c".repeat(64),
      module: "CP-2D",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "T2E.5 Funding gap",
        level: 3,
        line: 3,
        blocks: [
          {
            type: "table",
            line: 5,
            headers: ["Line", "Value", "Unit"],
            rows: [{ line: 7, cells: ["Funding gap", "—", "USD millions"] }],
          },
        ],
      },
    ],
  };
  const { unmount } = render(
    <ForecastStats
      view={view([cp2dDash])}
      folder="current"
      leverage={leverageOf(modelOf({}))}
      cover={coverOf(modelOf({}))}
      group="Base case"
      caseName="Base case"
      basis="Base case · Adj EBITDA"
    />,
  );
  const gapCell = within(screen.getByLabelText("Forecast figures")).getByText("—");
  expect(gapCell).toHaveClass("text-gap-text");
  expect(gapCell).not.toHaveClass("text-h3");
  unmount();

  header([forward("Net leverage stays manageable.")]);
  const moduleLinks = screen
    .getAllByRole("link")
    .filter((link) => link.getAttribute("href") === "#modules/CP-2G");
  expect(moduleLinks).toHaveLength(1);
});

it("U17-07 keeps a written sentence out of the Funding gap statistic cell", () => {
  const prose = "The funding need is described only as the revolver covering the shortfall";
  const cp2d: OutputEntry = {
    selected: true,
    output: {
      id: "cp2d",
      sha256: "c".repeat(64),
      module: "CP-2D",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "T2E.5 Funding gap",
        level: 3,
        line: 3,
        blocks: [
          {
            type: "table",
            line: 5,
            headers: ["Line", "Value", "Unit"],
            rows: [{ line: 7, cells: ["Funding gap", prose, "USD millions"] }],
          },
        ],
      },
    ],
  };
  render(
    <ForecastStats
      view={view([cp2d])}
      folder="current"
      leverage={leverageOf(modelOf({}))}
      cover={coverOf(modelOf({}))}
      group="Base case"
      caseName="Base case"
      basis="Base case · Adj EBITDA"
    />,
  );
  const strip = within(screen.getByLabelText("Forecast figures"));
  const shown = strip.queryByText(prose);
  // The sentence may sit as small supporting text beside its source, never as the figure itself.
  expect(shown?.className ?? "").not.toMatch(/text-h2|font-mono/u);
});
