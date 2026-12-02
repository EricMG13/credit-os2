import {
  cleanup,
  configure,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";
import { HeadlineFigures } from "./HeadlineFigures";
import type { CatalogueRun, Snapshot } from "./publishedReport";

// The first render of the whole reader can pass the 1 s default on a busy machine, and a test
// that renders it and opens drawers can pass the 5 s one: the reader tests state their own limit.
configure({ asyncUtilTimeout: 5000 });
const READER = { timeout: 30000 };

const EVIDENCE = {
  sources: [],
  unused: [],
  unrecorded: [],
  noSourcesModules: [],
  handoffs: [],
  zip: null,
  downloads: [],
  record: { hashes: [], instructions: [], calls: [], cap: null },
};
const NOT_STATED = "Not supplied: the measure is not stated";
/** Delivery's own words for a tile whose figure is not quoted: they say nothing about the module. */
const NOT_SHOWN = "Not shown here";
const SHA = "e".repeat(64);
const UNORDERED = "The reported periods could not be ordered.";

const chart = (title: string, line: number, headers: string[], rows: [number, ...string[]][]) => ({
  heading: `Chart data: ${title}`,
  level: 3,
  line,
  blocks: [
    {
      type: "table",
      line: line + 2,
      headers: ["Period", ...headers, "Reporting unit", "Basis and limitation"],
      rows: rows.map(([at, ...cells]) => ({ line: at, cells })),
    },
  ],
});

/** The handoff's period table: when each period starts and ends (calendar years, or to its date). */
function periodTable(periods: [string, string]) {
  const ends = periods.map((period) => {
    const date = /(\d{4}-\d{2}-\d{2})$/.exec(period)?.[1];
    const year = /^FY(\d{4})/.exec(period)?.[1] ?? "";
    if (!date) return [period, `${year}-01-01`, `${year}-12-31`];
    const start = `${String(Number(date.slice(0, 4)) - 1)}-${date.slice(5, 7) === "09" ? "10-01" : "01-01"}`;
    return [`FY${year}`, start, date];
  });
  return {
    heading: "Period table",
    level: 3,
    line: 10,
    blocks: [
      {
        type: "table",
        line: 12,
        headers: ["Period", "Start", "End"],
        rows: ends.map((cells, at) => ({ line: 14 + at, cells })),
      },
    ],
  };
}

type Variant = {
  /** The latest cash cell of the liquidity chart. */
  cash?: string;
  /** The two Periods of the leverage, interest cover and liquidity charts (the latest second). */
  periods?: [string, string];
  /** Catalogue figures left out, as the builder leaves out one it could not quote. */
  omit?: string[];
};

/** A run whose CP-1 states the five headline figures and says Adjusted EBITDA FY2024 is not stated. */
function snapshot({ cash = "275", periods = ["FY2023", "FY2024"], omit = [] }: Variant = {}) {
  const id = "northbridge-2026/outputs/CP-1.md";
  const figure = (value: string, unit: string) => ({ value, unit, period: periods[1] });
  const metrics: CatalogueRun["metrics"] = Object.fromEntries(
    Object.entries({
      net_leverage: figure("2.25", "x"),
      leverage: figure("2.80", "x"),
      coverage: figure("4.00", "x"),
      revenue: { value: "2,250", unit: "US$m", period: "FY2024" },
      cash: figure("275", "US$m"),
    }).filter(([key]) => !omit.includes(key)),
  );
  return {
    catalogue: {
      real: [
        {
          id: "northbridge-2026",
          name: "Northbridge",
          issuer: "Northbridge",
          title: "Full credit assessment",
          date: "2025-03-31",
          sector: "Industrials",
          period: "FY2024",
          metrics,
        },
      ],
    },
    workspace: {
      runs: {
        north: {
          folder: "northbridge-2026",
          issuer: "Northbridge",
          issuerKey: "northbridge-2026",
          title: "Full credit assessment",
          period: "FY2024",
          asOf: "2025-03-31",
          pathway: "credit_snapshot",
          modules: { "CP-1": { outputs: [id], default: id } },
          changes: { first_run: true },
          evidence: EVIDENCE,
        },
      },
      outputs: {
        [id]: {
          id,
          run: "north",
          module: "CP-1",
          label: "Financial foundation",
          href: id,
          sha256: SHA,
          state: { established: true, declared: null },
        },
      },
      handoffs: {
        [SHA]: [
          periodTable(periods),
          chart(
            "leverage",
            20,
            ["Total debt / EBITDA", "Net debt / EBITDA"],
            [
              [24, periods[0], "3.75", "3.00", "x", "Synthetic."],
              [25, periods[1], "2.80", "2.25", "x", "Synthetic."],
            ],
          ),
          chart(
            "interest cover",
            30,
            ["EBITDA / cash interest"],
            [
              [34, periods[0], "3.20", "x", "Synthetic."],
              [35, periods[1], "4.00", "x", "Synthetic."],
            ],
          ),
          chart(
            "liquidity",
            40,
            ["Cash"],
            [
              [44, periods[0], "300", "US$m", "Synthetic."],
              [45, periods[1], cash, "US$m", "Synthetic."],
            ],
          ),
          chart(
            "revenue and EBITDA",
            50,
            ["Revenue", "Adjusted EBITDA"],
            [
              [54, "FY2023", "2,100", "410", "US$m", "Synthetic."],
              [55, "FY2024", "2,250", NOT_STATED, "US$m", "Synthetic."],
            ],
          ),
        ],
      },
      models: [],
    },
    chips: {},
  } as unknown as Snapshot;
}

function openOverview(variant?: Variant, hash = "overview") {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(snapshot(variant)))),
  );
  window.history.replaceState(null, "", `/report/northbridge-2026#${hash}`);
  render(<ConnectedApp path="/report/northbridge-2026" mode="synthetic" />);
}

/** One tile of the catalogue's headline figures (the Library's), by its term. */
const catalogueTile = (name: string) => {
  const term = screen.getByText(name, { selector: "dt" });
  if (!term.parentElement) throw new Error(`${name} has no tile`);
  return term.parentElement;
};

async function opened(variant?: Variant) {
  openOverview(variant);
  await screen.findByRole("region", { name: "Overview" }, READER);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("the credit gauges on Overview", () => {
  function gauge(name: string) {
    const strip = within(screen.getByRole("region", { name: "Credit gauges" }));
    // G-3: a kit MetricTile writes its label in a span inside a header row, not a dt; the tile is that row's parent.
    const parent = strip.getByText(name).parentElement?.parentElement;
    if (!parent) throw new Error(`No gauge for ${name}`);
    return within(parent);
  }

  async function openGauge(name: string) {
    fireEvent.click(gauge(name).getByRole("button"));
    return screen.findByRole("dialog");
  }

  it(
    "keeps one source control for each displayed gauge and opens its own handoff row",
    READER,
    async () => {
      await opened();
      for (const [name, line] of [
        ["Gross leverage", 25],
        ["Interest cover", 35],
        ["Liquidity", 45],
      ] as const) {
        const drawer = await openGauge(name);
        expect(drawer).toHaveTextContent(`Source table row ${String(line)}`);
        fireEvent.click(within(drawer).getAllByRole("button", { name: "Close" })[0] as HTMLElement);
        await waitFor(() => {
          expect(screen.queryByRole("dialog")).toBeNull();
        });
      }
    },
  );

  it(
    "draws compact fiscal periods and retains the exact comparison periods in the drawer",
    READER,
    async () => {
      await opened({ periods: ["FY2023 / 2023-09-30", "FY2024 / 2024-09-30"] });
      expect(gauge("Gross leverage").getByText("2.80x")).toBeVisible();
      // G-3: period and basis sit on one line and the change is a badge.
      // S2 report open item (net beside gross: frozen MetricTile has no second figure; sent for ruling)
      expect(gauge("Gross leverage").getByText("FY24")).toBeVisible();
      expect(gauge("Net leverage").getByText("2.25x")).toBeVisible();
      expect(gauge("Gross leverage").getByText("–0.95x YoY")).toBeVisible();
      const drawer = await openGauge("Gross leverage");
      expect(drawer).toHaveTextContent("FY2023 / 2023-09-30");
      expect(drawer).toHaveTextContent("FY2024 / 2024-09-30");
      expect(drawer).toHaveTextContent("Source table row 25");
    },
  );

  it(
    "holds unreadable periods in the source table without using a catalogue value as the current reading",
    READER,
    async () => {
      await opened({ periods: ["First half", "Second half"] });
      // G-5: a gauge with no figure is not drawn (no "–" tile); its gap is on the module's source icon.
      const strip = within(screen.getByRole("region", { name: "Credit gauges" }));
      expect(strip.queryByText("Gross leverage")).toBeNull();
      expect(strip.queryByText("2.80x")).toBeNull();
      // G-5: the reason, exactly as the reader computes it, is in Evidence > What's missing, under the module.
      cleanup();
      openOverview({ periods: ["First half", "Second half"] }, "evidence/missing");
      const missing = await screen.findByRole("region", { name: "Figures not drawn" }, READER);
      // G-5: labelled as the module page's tile
      expect(within(missing).getByText(`Total leverage: ${UNORDERED}`)).toBeVisible();
    },
  );

  it(
    "lists the written liquidity gap, its file name and its row, in What's missing",
    READER,
    async () => {
      const gap = "Not supplied: not stated in northbridge-filing.txt page 4 [E3]";
      await opened({ cash: gap });
      // G-5: a gauge with no figure is not drawn; nothing of the gap is drawn as a figure on the strip.
      const strip = within(screen.getByRole("region", { name: "Credit gauges" }));
      expect(strip.queryByText("Liquidity")).toBeNull();
      expect(strip.queryByText(/northbridge-filing|\$0m/)).toBeNull();
      // G-5: the written gap is in Evidence > What's missing, exactly.
      cleanup();
      openOverview({ cash: gap }, "evidence/missing");
      const missing = await screen.findByRole("region", { name: "Figures not drawn" }, READER);
      // G-5: labelled as the module page's tile
      expect(within(missing).getByText(`Cash: ${gap}`)).toBeVisible();
      fireEvent.click(within(missing).getByRole("button", { name: "Show sources for Cash" }));
      expect(screen.getByRole("dialog")).toHaveTextContent("Source table row 45");
    },
  );
});

describe("a headline figure the catalogue does not carry", () => {
  const run = (metrics: CatalogueRun["metrics"]): CatalogueRun => ({
    id: "r",
    name: "r",
    issuer: "A",
    title: "",
    date: "2025-01-01",
    sector: "",
    period: "",
    metrics,
  });
  const FIGURES = { value: "2.25", unit: "x", period: "FY2024" };

  it("is drawn as n.a. in the owner's order, claiming nothing of the module, with no trace of its own", () => {
    render(<HeadlineFigures catalogue={run({ net_leverage: FIGURES })} />);
    expect(screen.getAllByRole("term").map((el) => el.textContent)).toEqual([
      "Net leverage",
      "Gross leverage",
      "Interest coverage",
      "Revenue",
      "Adjusted EBITDA",
      "Cash",
    ]);
    const gap = catalogueTile("Adjusted EBITDA");
    expect(gap).toHaveTextContent("n.a.");
    expect(gap).toHaveTextContent(NOT_SHOWN);
    expect(gap).not.toHaveTextContent("Not supplied");
    expect(within(gap).queryByRole("button")).toBeNull();
    expect(within(gap).queryByRole("link")).toBeNull();
    expect(screen.queryByText("Undrawn facilities")).toBeNull();
  });

  it("is a gap when its value is an empty string, and a zero stays a figure", () => {
    render(
      <HeadlineFigures
        catalogue={run({
          net_leverage: FIGURES,
          revenue: { value: "", unit: "USD millions", period: "FY2024" },
          cash: { value: "0", unit: "USD millions", period: "FY2024" },
        })}
      />,
    );
    const revenue = catalogueTile("Revenue");
    expect(revenue).toHaveTextContent("n.a.");
    expect(revenue).toHaveTextContent(NOT_SHOWN);
    expect(revenue).not.toHaveTextContent("$m");
    const cash = catalogueTile("Cash");
    expect(cash).toHaveTextContent("$0m");
    expect(cash).not.toHaveTextContent(NOT_SHOWN);
  });

  it("lets a long reason wrap inside its tile", () => {
    const reason =
      "Not supplied: adjusted_EBITDA_is_not_separately_disclosed_in_consolidated_statements";
    render(
      <HeadlineFigures
        catalogue={run({ net_leverage: FIGURES })}
        sources={{
          adjusted_ebitda: { href: "/report/run#evidence/x-5", period: "FY2024", reason },
        }}
      />,
    );
    expect(screen.getByText(reason)).toHaveClass("wrap-anywhere");
  });

  it("draws nothing when the catalogue carries none of the six", () => {
    const { container } = render(<HeadlineFigures catalogue={run({})} />);
    expect(container).toBeEmptyDOMElement();
  });
});
