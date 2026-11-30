import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CleanShell } from "../../../clean-sheet/CleanShell";
import { Coverage } from "../Coverage";
import type { Coverage as Data } from "../coverageData";
import { PortfolioCommandCenter } from "./PortfolioCommandCenter";
import { RvBookHub } from "./RvBookHub";

const YIELD = "cp-3d/yield-against-maturity/yield";
const LEV = "cp-1/leverage/net-debt-ebitda";
const COV = "cp-1/interest-cover/ebitda-cash-interest";
const SHA = "e".repeat(64);

function makeTextFile(name: string, content: string, type = "text/csv"): File {
  const file = new File([content], name, { type });
  Object.defineProperty(file, "text", { value: () => Promise.resolve(content) });
  return file;
}

function makeCoverage(withYield: boolean): Data {
  const issuers = [
    {
      key: "alpha",
      name: "Alpha Corp",
      sector: "Energy",
      runs: [
        {
          key: "a1",
          folder: "alpha-folder",
          asOf: "2026-10-15",
          pathway: "full",
          pathwayTitle: "Full credit assessment",
          cells: { "CP-1": { state: "assessed" as const } },
          other: [],
        },
      ],
    },
    {
      key: "beta",
      name: "Beta Holdings",
      sector: "Healthcare",
      runs: [
        {
          key: "b1",
          folder: "beta-folder",
          asOf: "2026-10-20",
          pathway: "full",
          pathwayTitle: "Full credit assessment",
          cells: { "CP-1": { state: "assessed" as const } },
          other: [],
        },
      ],
    },
  ];
  const baseFact = (
    issuer: string,
    run: string,
    field: string,
    text: string,
    at: number,
    unit: string,
  ) => ({
    field,
    issuer,
    run,
    period: "FY2025",
    row: null,
    text,
    at,
    unit,
    line: 12,
    output: `${run}/CP-1.md`,
    sha256: SHA,
  });
  return {
    columns: [{ code: "CP-1", title: "Financial foundation" }],
    issuers,
    fields: [
      {
        id: LEV,
        module: "CP-1",
        group: "Leverage",
        label: "Net debt / EBITDA",
        kind: "number",
        series: "period",
      },
      {
        id: COV,
        module: "CP-1",
        group: "Cover",
        label: "EBITDA / cash interest",
        kind: "number",
        series: "period",
      },
      {
        id: YIELD,
        module: "CP-3D",
        group: "Market",
        label: "Yield",
        kind: "number",
        series: "row",
      },
    ],
    facts: [
      baseFact("alpha", "a1", LEV, "3.8", 3.8, "x"),
      baseFact("alpha", "a1", COV, "4.5", 4.5, "x"),
      baseFact("beta", "b1", LEV, "6.2", 6.2, "x"),
      baseFact("beta", "b1", COV, "1.9", 1.9, "x"),
      ...(withYield
        ? [
            {
              field: YIELD,
              issuer: "alpha",
              run: "a1",
              period: null,
              row: "1L Term Loan B 2029",
              text: "6.75",
              at: 6.75,
              unit: "% USD",
              quoteDate: "2026-10-12",
              basis: "BBG123456789 · Dealer quote",
              line: 30,
              output: "a1/CP-3D.md",
              sha256: SHA,
            },
          ]
        : []),
    ],
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
});

describe("RvBookHub (Page #4)", () => {
  it("shows truthful CleanEmptyState when no RV market rows exist and never fakes a Bloomberg refresh", async () => {
    const data = makeCoverage(false);
    const fetchMock = vi.fn((url: string) => {
      if (url.includes("/api/reference-portfolios")) {
        return Promise.resolve(new Response(JSON.stringify({ portfolios: [] }), { status: 200 }));
      }
      return Promise.resolve(
        new Response(JSON.stringify({ run: { pathway: "full" } }), { status: 200 }),
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    const { container } = render(
      <RvBookHub data={data} issuers={data.issuers} selected={null} onSelect={vi.fn()} />,
    );
    expect(screen.getByText("No RV book or market rows in this snapshot")).toBeVisible();
    expect(container.querySelectorAll("[style]")).toHaveLength(0);

    fireEvent.change(screen.getByLabelText("Formula cells count"), { target: { value: "120000" } });
    fireEvent.change(screen.getByLabelText("Bounded refresh cadence"), { target: { value: "4x" } });
    expect(screen.getByText("> 80% floor (400k+)")).toBeVisible();

    fireEvent.change(screen.getByLabelText("Formula cells count"), { target: { value: "150000" } });
    expect(screen.getByText("#N/A Daily Capacity risk")).toBeVisible();

    fireEvent.change(screen.getByLabelText("Active real-time BDP subscriptions"), {
      target: { value: "3200" },
    });
    expect(screen.getByText("> 3,000 subs warning")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Refresh Bloomberg Formulas" }));
    expect(
      await screen.findByText(
        /CREDIT_OS_SECTOR_RV_REFRESH_CMD.*is not configured.*zero market figures were modified/i,
      ),
    ).toBeVisible();
    expect(screen.getByText("No RV book or market rows in this snapshot")).toBeVisible();
  });

  it("renders RV instrument rows with FIGI/trace/links and inspects local CSV Bloomberg formulas", async () => {
    const data = makeCoverage(true);
    const { container } = render(
      <RvBookHub data={data} issuers={data.issuers} selected="alpha" onSelect={vi.fn()} />,
    );
    const table = screen.getByRole("table", {
      name: "RV book instruments and identifier reconciliation",
    });
    expect(within(table).getByText("1L Term Loan B 2029")).toBeVisible();
    expect(within(table).getByText("Not typed")).toBeVisible();
    expect(within(table).getByText("BBG123456789")).toBeVisible();
    expect(within(table).getByRole("link", { name: "Open report" })).toHaveAttribute(
      "href",
      "/report/alpha-folder",
    );
    expect(within(table).getByRole("link", { name: "Library" })).toHaveAttribute(
      "href",
      "/?q=Alpha%20Corp",
    );
    expect(container.querySelectorAll("[style]")).toHaveLength(0);

    const csvFile = makeTextFile(
      "rv-book.csv",
      'Issuer,Formula,Error\nAlpha,"=BDP(""BBG123456789 Corp"",""PX_LAST"")",#N/A Limit: Real-time',
    );
    fireEvent.change(screen.getByLabelText("Inspect local RV book file"), {
      target: { files: [csvFile] },
    });
    expect(await screen.findByText(/Formulas: 1 \(1 BDP\), unique pairs: 1/)).toBeVisible();
    expect(screen.getByText(/Detected errors: #N\/A Limit: Real-time/)).toBeVisible();

    const twoFormulaCsv = makeTextFile(
      "rv-two.csv",
      'Issuer,F1,F2\nAlpha,"=BDP(""BBG123456789 Corp"",""PX_LAST"")","=BDP(""BBG123456789 Corp"",""YAS_BOND_YLD"")"',
    );
    fireEvent.change(screen.getByLabelText("Inspect local RV book file"), {
      target: { files: [twoFormulaCsv] },
    });
    expect(await screen.findByText(/Formulas: 2 \(2 BDP\), unique pairs: 2/)).toBeVisible();
    expect(
      screen.getByLabelText<HTMLInputElement>("Active real-time BDP subscriptions").value,
    ).toBe("2");

    // A 0-BDP BDH snapshot must reset real-time BDP subs to 0 and ignore mid-cell note text.
    const bdhOnlyCsv = makeTextFile(
      "rv-bdh.csv",
      'Issuer,F1,Note\n"Alpha\nCorp","=BDH(""BBG123456789 Corp"",""PX_LAST"",""20260101"")","Note: =BDP(""ignored"",""PX_LAST"")"',
    );
    fireEvent.change(screen.getByLabelText("Inspect local RV book file"), {
      target: { files: [bdhOnlyCsv] },
    });
    expect(await screen.findByText(/Formulas: 1 \(0 BDP\), unique pairs: 1/)).toBeVisible();
    expect(
      screen.getByLabelText<HTMLInputElement>("Active real-time BDP subscriptions").value,
    ).toBe("0");
  });

  it("counts literal pairs across functions and leaves dynamic pairs unknown", async () => {
    const data = makeCoverage(false);
    render(<RvBookHub data={data} issuers={data.issuers} selected={null} onSelect={vi.fn()} />);
    const input = screen.getByLabelText("Inspect local RV book file");
    const csv = (formulas: string[]) => makeTextFile("book.csv",
      ["Formula", ...formulas.map((f) => `"${f.replaceAll('"', '""')}"`)].join("\n"));
    fireEvent.change(input, { target: { files: [csv([
      '=BDP("ABC Corp","PX_LAST")',
      '=BDH( "abc  corp" , " px_last " , "20260101")',
    ])] } });
    expect(await screen.findByText(/Formulas: 2 \(1 BDP\), unique pairs: 1/)).toBeVisible();
    fireEvent.change(input, { target: { files: [csv(['=BDP(A2,"PX_LAST")'])] } });
    expect(await screen.findByText(/Formulas: 1 \(1 BDP\), unique pairs: unknown/)).toBeVisible();
    expect(screen.getByLabelText("Monthly unique ID pairs")).toHaveValue(null);
  });

  it("extracts USD from % US$, bps US$, US$, and US$m yield units", () => {
    const base = makeCoverage(false);
    const data: Data = {
      ...base,
      facts: [
        ...base.facts,
        {
          field: YIELD,
          issuer: "alpha",
          run: "a1",
          period: null,
          row: "1L Term Loan A",
          text: "6.50",
          at: 6.5,
          unit: "% US$",
          line: 31,
          output: "a1/CP-3D.md",
          sha256: SHA,
        },
        {
          field: YIELD,
          issuer: "beta",
          run: "b1",
          period: null,
          row: "2L Notes",
          text: "425",
          at: 425,
          unit: "bps US$",
          line: 32,
          output: "b1/CP-3D.md",
          sha256: SHA,
        },
      ],
    };
    render(<RvBookHub data={data} issuers={data.issuers} selected={null} onSelect={vi.fn()} />);
    const table = screen.getByRole("table", {
      name: "RV book instruments and identifier reconciliation",
    });
    expect(within(table).getAllByText("USD")).toHaveLength(2);
  });

  it("withholds CP-3D reader-summary calls and sanitizes %/bps currency and missing dates", () => {
    const base = makeCoverage(false);
    const data: Data = {
      ...base,
      facts: [
        ...base.facts,
        {
          field: "cp-3d/reader-summary/bottomline",
          issuer: "alpha",
          run: "a1",
          period: null,
          row: null,
          text: "WITHHELD CP3D BOTTOMLINE",
          at: null,
          line: 5,
          output: "a1/CP-3D.md",
          sha256: SHA,
        },
        {
          field: "cp-3d/reader-summary/finding",
          issuer: "alpha",
          run: "a1",
          period: null,
          row: null,
          text: "WITHHELD CP3D FINDING",
          at: null,
          line: 8,
          output: "a1/CP-3D.md",
          sha256: SHA,
        },
        {
          field: YIELD,
          issuer: "beta",
          run: "b1",
          period: null,
          row: "Notes issued 2022 due 2031",
          text: "7.25",
          at: 7.25,
          unit: "%",
          line: 20,
          output: "b1/CP-3D.md",
          sha256: SHA,
        },
      ],
    };

    const { container } = render(
      <RvBookHub data={data} issuers={data.issuers} selected={null} onSelect={vi.fn()} />,
    );
    expect(screen.queryByText(/WITHHELD CP3D BOTTOMLINE/)).toBeNull();
    expect(screen.queryByText(/WITHHELD CP3D FINDING/)).toBeNull();
    const table = screen.getByRole("table", {
      name: "RV book instruments and identifier reconciliation",
    });
    expect(within(table).getByText("2031 (from row label)")).toBeVisible();
    expect(within(table).getByText("Unspecified")).toBeVisible();
    expect(within(table).getByText("Date not recorded")).toBeVisible();
    expect(container.querySelector('time[dateTime="Date not recorded"]')).toBeNull();
  });
});

describe("PortfolioCommandCenter (Page #5) & Coverage shell integration", () => {
  it("keeps a newer holdings upload when an older file finishes reading", async () => {
    const data = makeCoverage(false);
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify({ portfolios: [] })))));
    render(<PortfolioCommandCenter data={data} issuers={data.issuers} selected={null} onSelect={vi.fn()} />);
    let release: (value: string) => void = () => undefined;
    const pending = new Promise<string>((resolve) => { release = resolve; });
    const earlier = new File([], "earlier.csv");
    Object.defineProperty(earlier, "text", { value: () => pending });
    const input = screen.getByLabelText("Upload holdings CSV or JSON");
    fireEvent.change(input, { target: { files: [earlier] } });
    const later = makeTextFile("later.csv", "issuer,weightPct\nbeta,9");
    fireEvent.change(input, { target: { files: [later] } });
    expect(await screen.findByText("Uploaded file: later.csv")).toBeVisible();
    await act(async () => {
      release("issuer,weightPct\nalpha,5");
      await pending;
    });
    expect(screen.getByText("Uploaded file: later.csv")).toBeVisible();
    expect(screen.queryByText("Uploaded file: earlier.csv")).toBeNull();
  });

  it("loads synthetic exploration portfolio, displays computed health/alerts/walls, and runs What-If simulation", async () => {
    const data = makeCoverage(true);
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              portfolios: [
                {
                  key: "clo",
                  name: "CLO portfolio",
                  as_of: "2026-10-10",
                  positions: 42,
                  failure: null,
                  error: null,
                  fetchable: false,
                },
              ],
            }),
            { status: 200 },
          ),
        ),
      ),
    );
    const { container } = render(
      <PortfolioCommandCenter
        data={data}
        issuers={data.issuers}
        selected={null}
        onSelect={vi.fn()}
      />,
    );
    expect(await screen.findByText(/CLO portfolio: 42 pos/)).toBeVisible();
    expect(screen.getByText("No portfolio holdings loaded")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Load Synthetic Example Portfolio" }));
    expect(screen.getByText("Synthetic Example Portfolio (Exploration Only)")).toBeVisible();
    expect(screen.getAllByText("computed").length).toBeGreaterThanOrEqual(4);
    expect(screen.getByText("computed · what-if")).toBeVisible();
    expect(
      screen.getByRole("region", { name: "Portfolio single-currency maturity walls" }),
    ).toHaveTextContent("USD book");
    expect(
      screen.getByRole("region", { name: "Portfolio single-currency maturity walls" }),
    ).toHaveTextContent("EUR book");

    const usdChart = screen.getByRole("img", { name: "USD maturity wall by year" });
    const usdCols = [...usdChart.querySelectorAll("[data-maturity-year]")];
    expect(usdCols.length).toBeGreaterThanOrEqual(1);
    const usdYears = usdCols.map((g) => Number(g.getAttribute("data-maturity-year")));
    expect(usdYears).toEqual([...usdYears].sort((a, b) => a - b));
    const usdRects = usdCols.map((g) => g.querySelector("rect"));
    for (let i = 1; i < usdRects.length; i += 1) {
      expect(Number(usdRects[i]?.getAttribute("x"))).toBeGreaterThan(
        Number(usdRects[i - 1]?.getAttribute("x")),
      );
      const basePrev =
        Number(usdRects[i - 1]?.getAttribute("y")) + Number(usdRects[i - 1]?.getAttribute("height"));
      const baseCurr =
        Number(usdRects[i]?.getAttribute("y")) + Number(usdRects[i]?.getAttribute("height"));
      expect(baseCurr).toBeCloseTo(basePrev, 6);
    }

    fireEvent.change(screen.getByLabelText("What-If trade weight percent"), {
      target: { value: "5" },
    });
    const simTable = screen.getByRole("table", { name: "What-If before and after impact" });
    expect(within(simTable).getByText("Portfolio-Weighted Net Leverage")).toBeVisible();
    expect(container.querySelectorAll("[style]")).toHaveLength(0);
  });

  it("preserves cap on empty input, shows 100% breach bars at 0% cap, deduplicates selects, and notes clamped trades", async () => {
    const data = makeCoverage(true);
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(new Response(JSON.stringify({ portfolios: [] }), { status: 200 })),
      ),
    );
    render(
      <PortfolioCommandCenter
        data={data}
        issuers={data.issuers}
        selected={null}
        onSelect={vi.fn()}
      />,
    );
    const csv = makeTextFile(
      "holdings.csv",
      "issuer,weightPct,rating,seniority,currency\nAlpha Corp,3,BB-,1L,USD\nalpha corp,3,BB-,2L,USD\nBeta Holdings,4,B+,1L,EUR",
    );
    fireEvent.change(screen.getByLabelText("Upload holdings CSV or JSON"), {
      target: { files: [csv] },
    });
    expect(await screen.findByText("Uploaded file: holdings.csv")).toBeVisible();

    expect(screen.getByTitle(/leverageCoveredWeightPct/)).toBeInTheDocument();
    expect(screen.getByTitle(/coverCoveredWeightPct/)).toBeInTheDocument();
    expect(screen.getByTitle(/status = covered/)).toBeInTheDocument();

    const trimSelect = screen.getByLabelText<HTMLSelectElement>("Trim issuer");
    expect(trimSelect.options).toHaveLength(2);
    expect(trimSelect.options[0]?.text).toContain("Alpha Corp (6.0%)");
    const addSelect = screen.getByLabelText<HTMLSelectElement>("Add issuer");
    expect(addSelect.options).toHaveLength(1);

    // Uploading a key-form holding ("alpha") must still exclude "Alpha Corp" from Add issuer.
    const keyCsv = makeTextFile(
      "key-holdings.csv",
      "issuer,weightPct,rating,seniority,currency\nalpha,5,BB-,1L,USD\nBeta Holdings,5,B+,1L,EUR",
    );
    fireEvent.change(screen.getByLabelText("Upload holdings CSV or JSON"), {
      target: { files: [keyCsv] },
    });
    await waitFor(() => {
      expect(screen.getByText("Uploaded file: key-holdings.csv")).toBeVisible();
    });
    expect(
      Array.from(screen.getByLabelText<HTMLSelectElement>("Add issuer").options).map(
        (opt) => opt.value,
      ),
    ).toEqual(["beta"]);

    // Restore original holdings for the cap and clamping assertions below.
    fireEvent.change(screen.getByLabelText("Upload holdings CSV or JSON"), {
      target: { files: [csv] },
    });
    await waitFor(() => {
      expect(screen.getByText("Uploaded file: holdings.csv")).toBeVisible();
    });

    const obligorCap = screen.getByLabelText<HTMLInputElement>("Single-Obligor cap %");
    fireEvent.change(obligorCap, { target: { value: "" } });
    expect(obligorCap.value).toBe("5");
    fireEvent.change(obligorCap, { target: { value: "0" } });
    const bar = screen.getByRole("img", { name: "Single-Obligor Alpha Corp 6.0%" });
    expect(bar.querySelector("rect")).toHaveAttribute("width", "100");

    fireEvent.change(screen.getByLabelText("What-If trade weight percent"), {
      target: { value: "10" },
    });
    expect(screen.getByText(/simulation clamped to 6\.0%/i)).toBeVisible();
  });

  it("renders single-currency maturity walls with ascending X-axis years, vertical bars, issuer titles, and unscheduled notes", async () => {
    const data = makeCoverage(true);
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(new Response(JSON.stringify({ portfolios: [] }), { status: 200 })),
      ),
    );
    const { container } = render(
      <PortfolioCommandCenter
        data={data}
        issuers={data.issuers}
        selected={null}
        onSelect={vi.fn()}
      />,
    );
    const csv = makeTextFile(
      "maturity-wall.csv",
      [
        "issuer,weightPct,rating,seniority,currency,maturityYear",
        "Alpha Corp,6,BB-,1L,USD,2030",
        "Gamma Co,3,B+,1L,USD,2027",
        "Delta Co,1.5,B,2L,USD,",
        "Beta Holdings,4,B+,1L,EUR,2028",
      ].join("\n"),
    );
    fireEvent.change(screen.getByLabelText("Upload holdings CSV or JSON"), {
      target: { files: [csv] },
    });
    expect(await screen.findByText("Uploaded file: maturity-wall.csv")).toBeVisible();

    const wallsRegion = screen.getByRole("region", {
      name: "Portfolio single-currency maturity walls",
    });
    expect(wallsRegion).toHaveTextContent("Unscheduled maturity: 1.5%");
    expect(wallsRegion).toHaveTextContent("Gamma Co");
    expect(wallsRegion).toHaveTextContent("Alpha Corp");

    const usdSvg = within(wallsRegion).getByRole("img", { name: "USD maturity wall by year" });
    const yearLabels = [...usdSvg.querySelectorAll('[data-part="year"]')].map(
      (el) => el.textContent,
    );
    expect(yearLabels).toEqual(["2027", "2030"]);
    const rect2027 = usdSvg.querySelector('[data-maturity-year="2027"] rect');
    const rect2030 = usdSvg.querySelector('[data-maturity-year="2030"] rect');
    expect(Number(rect2030?.getAttribute("x"))).toBeGreaterThan(
      Number(rect2027?.getAttribute("x")),
    );
    expect(
      Number(rect2030?.getAttribute("height")) / Number(rect2027?.getAttribute("height")),
    ).toBeCloseTo(6 / 3, 6);
    expect(rect2027?.querySelector("title")?.textContent).toBe("USD 2027: 3.0% (Gamma Co)");
    expect(rect2030?.querySelector("title")?.textContent).toBe("USD 2030: 6.0% (Alpha Corp)");
    expect(container.querySelectorAll("[style]")).toHaveLength(0);
  });

  it("enables a keyboard-focusable horizontal scroll region when maturity walls span many years", async () => {
    const data = makeCoverage(true);
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(new Response(JSON.stringify({ portfolios: [] }), { status: 200 })),
      ),
    );
    render(
      <PortfolioCommandCenter
        data={data}
        issuers={data.issuers}
        selected={null}
        onSelect={vi.fn()}
      />,
    );
    const rows = Array.from({ length: 12 }, (_, idx) => `Issuer ${String(idx)},1.0,B,1L,USD,${String(2025 + idx)}`);
    const csv = makeTextFile(
      "many-years.csv",
      ["issuer,weightPct,rating,seniority,currency,maturityYear", ...rows].join("\n"),
    );
    fireEvent.change(screen.getByLabelText("Upload holdings CSV or JSON"), {
      target: { files: [csv] },
    });
    expect(await screen.findByText("Uploaded file: many-years.csv")).toBeVisible();
    const scrollBox = screen.getByRole("region", { name: "USD maturity wall, scrolls sideways" });
    expect(scrollBox).toHaveAttribute("tabindex", "0");
    expect(scrollBox.className).toContain("overflow-x-auto");
  });

  it("wires RV Book and Portfolio tabs inside CleanShell and registers Coverage views in CommandPalette", async () => {
    const data = makeCoverage(true);
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.includes("/connected/coverage")) {
          return Promise.resolve(new Response(JSON.stringify(data), { status: 200 }));
        }
        return Promise.resolve(new Response(JSON.stringify({ portfolios: [] }), { status: 200 }));
      }),
    );
    render(
      <CleanShell current="coverage">
        <Coverage />
      </CleanShell>,
    );
    const viewBar = await screen.findByRole("group", { name: "View" });
    expect(within(viewBar).getByRole("button", { name: "RV Book" })).toBeVisible();
    expect(within(viewBar).getByRole("button", { name: "Portfolio" })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Quick jump, open command palette" }));
    expect(screen.getByRole("option", { name: /RV Book/ })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /Portfolio/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close command palette" }));

    fireEvent.click(within(viewBar).getByRole("button", { name: "RV Book" }));
    expect(await screen.findByRole("heading", { name: "RV Book & Market Data Hub" })).toBeVisible();

    fireEvent.click(within(viewBar).getByRole("button", { name: "Portfolio" }));
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: "Portfolio Holdings & Mandate Command Center" }),
      ).toBeVisible();
    });
    const file = makeTextFile("retained.csv", "issuer,weightPct\nalpha,7.5");
    fireEvent.change(screen.getByLabelText("Upload holdings CSV or JSON"), { target: { files: [file] } });
    expect(await screen.findByText("Uploaded file: retained.csv")).toBeVisible();
    fireEvent.click(within(viewBar).getByRole("button", { name: "Market" }));
    fireEvent.click(within(viewBar).getByRole("button", { name: "Portfolio" }));
    expect(screen.getByText("Uploaded file: retained.csv")).toBeVisible();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Beta Holdings" } });
    const ranking = screen.getByRole("table", { name: "Portfolio vulnerability ranking" });
    expect(within(ranking).queryByRole("button", { name: "Alpha Corp" })).toBeNull();
    expect(screen.getByText(/0 matching holdings/)).toBeVisible();
  });
});
