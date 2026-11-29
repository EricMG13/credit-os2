import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { evidenceLink, type Coverage, type Fact, type Issuer } from "../coverageData";
import { NEUTRAL } from "../visuals/signal/scales";
import { Patterns, scaleWithReference } from "./Patterns";

const debt = "cp-1/leverage/total-debt-ebitda";
const cover = "cp-1/interest-cover/ebitda-cash-interest";
const field = (id: string, label: string, group: string) => ({
  id, label, group, module: "CP-1", kind: "number" as const, series: "period" as const,
});
const fields = [field(debt, "Total debt / EBITDA", "Leverage"), field(cover, "EBITDA / cash interest", "Cover")];

function fixture(): { data: Coverage; issuers: Issuer[] } {
  const issuers: Issuer[] = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon"].map((name, index) => ({
    key: `issuer-${String(index)}`, name, sector: ["Energy", "Industrials", "Transport", "Consumer", "Energy"][index] ?? null,
    runs: [{ key: `run-${String(index)}`, folder: `folder-${String(index)}`, asOf: "2025-12-31", pathway: "full", pathwayTitle: "Full", cells: {}, other: [] }],
  }));
  const debtValues = [
    ["10", "8", "7"],
    ["20", "19", "17"],
    ["30", "31", "28"],
    ["40", "38", "36"],
    ["50", null, "48"],
  ];
  const coverValues = ["2", "3", "4", "5", "6"];
  const facts: Fact[] = [];
  for (const [index, issuer] of issuers.entries()) {
    for (const [periodIndex, period] of ["FY2024", "FY2025", "FY2026"].entries()) {
      const text = debtValues[index]?.[periodIndex];
      if (text !== null && text !== undefined)
        facts.push(fact(issuer, debt, period, text, "x", facts.length + 1));
    }
    const coverText = coverValues[index];
    if (coverText === undefined) throw new Error("issuer fixture has no cash interest cover value");
    facts.push(fact(issuer, cover, "FY2026", coverText, index === 4 ? "USD millions" : "x", facts.length + 1));
  }
  return { data: { columns: [], issuers, fields, facts }, issuers };
}

function fact(
  issuer: Issuer,
  field: string,
  period: string,
  text: string,
  unit: string,
  line: number,
): Fact {
  const run = issuer.runs[0];
  if (!run) throw new Error("issuer fixture has no run");
  return {
    issuer: issuer.key,
    run: run.key,
    field,
    period,
    row: null,
    text,
    at: Number(text),
    unit,
    heading: field === debt ? "Reported debt / EBITDA" : "Reported cash interest cover",
    basis: `${period} issuer basis`,
    line,
    output: "summary.md",
    sha256: "source",
  };
}

function unorder(data: Coverage, issuer?: string): Coverage {
  return { ...data, facts: data.facts.map((item) => item.field === debt && (!issuer || item.issuer === issuer)
    ? { ...item, period: item.period === "FY2024" ? "Earlier filing" : "Later filing" } : item) };
}

describe("Patterns", () => {
  it("draws exact level/difference and the two-measure intersection", () => {
    const { data, issuers } = fixture();
    const onSelect = vi.fn();
    render(<Patterns data={data} issuers={issuers} selected="issuer-0" onSelect={onSelect} />);
    const scale = scaleWithReference(["7", "17", "28", "36"], "28");
    expect(scale.points[2]).toBe(scale.reference);
    expect(scale.reference).toBe(72.4137931);
    expect(scaleWithReference(["7", "17", "28", "36"], "48")).toMatchObject({
      bounds: ["7", "48"], reference: 100,
    });

    expect(screen.getByLabelText("Measure")).toHaveValue(debt);
    expect(screen.getByLabelText("Period")).toHaveValue("FY2026");
    const plot = screen.getByRole("img", { name: "Level against difference scatter chart" });
    expect(plot.querySelector("p")?.textContent).toBe("Difference from prior (x)");
    const level = screen.getByRole("table", { name: "Level versus difference data" });
    const medianRow = within(level).getByRole("row", { name: /Median \(computed\)/ });
    expect(
      within(level).getByRole("columnheader", { name: "Reported debt / EBITDA (x)" }),
    ).toBeInTheDocument();
    const alphaRow = within(level)
      .getAllByRole("row", { name: /Alpha.*FY2026/ })
      .find((row) => row.querySelector("button")?.textContent === "Alpha");
    if (!alphaRow) throw new Error("Alpha issuer row is missing");
    expect(alphaRow).toHaveTextContent(/7x.*−1x/);
    expect(medianRow).toHaveTextContent(/28x.*−2x.*Current cohort: 5; paired: 4/);
    expect(
      within(level)
        .getByRole("row", { name: /Median \(computed\)/ })
        .querySelectorAll("td"),
    ).toHaveLength(6);
    const evidence = within(medianRow).getByText("Open run evidence");
    expect(evidence.closest("details")).not.toHaveAttribute("open");
    fireEvent.click(evidence);
    const epsilon = issuers.find((issuer) => issuer.key === "issuer-4");
    const epsilonFact = data.facts.find((fact) => fact.issuer === "issuer-4" && fact.field === debt && fact.period === "FY2026");
    const epsilonRun = epsilon?.runs[0];
    if (!epsilon || !epsilonFact || !epsilonRun) throw new Error("Epsilon current median fixture is incomplete");
    expect(within(medianRow).getByText(/Current median input FY2026: 48x; basis FY2026 issuer basis/)).toBeInTheDocument();
    expect(within(medianRow).getByRole("link", { name: "Open run for Epsilon" })).toHaveAttribute("href", evidenceLink(epsilonRun, epsilonFact));
    expect(
      screen.getByRole("region", { name: "Issuers not plotted in level versus difference" }),
    ).toHaveTextContent("Epsilon: Total debt / EBITDA: other period");

    const two = screen.getByRole("table", { name: "Two measures data" });
    expect(within(two).getAllByRole("row")).toHaveLength(5);
    expect(within(two).getByRole("row", { name: /Alpha/ })).toHaveTextContent("7x");
    expect(within(two).getByRole("columnheader", { name: "Reported debt / EBITDA (x)" })).toBeInTheDocument();
    expect(within(two).getByRole("columnheader", { name: "Reported cash interest cover (x)" })).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: "Issuers left out of two measures" }),
    ).toHaveTextContent("Epsilon: EBITDA / cash interest: other unit");

    const selectedRow = within(two).getByRole("row", { name: /Alpha/ });
    expect(selectedRow).toHaveAttribute("aria-selected", "true");
    expect(within(two).getAllByRole("link", { name: /Open run/ })).toHaveLength(4);
    expect(within(selectedRow).getByRole("link", { name: /Open run/ })).toHaveAccessibleName(
      /X FY2026: 7x; basis FY2026 issuer basis; Y FY2026: 2x; basis FY2026 issuer basis/i,
    );
    expect(within(alphaRow).getByRole("link", { name: /Open run/ })).toHaveAccessibleName(
      /current FY2026: 7x; basis FY2026 issuer basis; prior FY2025: 8x; basis FY2025 issuer basis/i,
    );
    expect(
      within(level).getAllByRole("link", { name: /Open run/ }).filter((link) => !medianRow.contains(link)),
    ).toHaveLength(4);
    expect(within(medianRow).getAllByRole("link", { name: /Open run/ })).toHaveLength(9);
    expect(screen.queryByRole("img", { name: /fitted line/i })).toBeNull();

    const band = screen.getByRole("table", { name: "Cohort band data" });
    const fy25 = within(band).getByRole("row", { name: /FY2025/ });
    expect(fy25).toHaveTextContent(/13\.5x.*25x.*34\.5x/);
    expect(fy25).toHaveTextContent("other period; no figure for FY2025");
    expect(fy25).toHaveTextContent("FY2025 issuer basis");
    fireEvent.click(within(fy25).getByText("Sources (6)"));
    expect(within(fy25).getAllByRole("link", { name: "Evidence" })).toHaveLength(6);
    const bandChart = screen.getByRole("img", { name: "Cohort band over time chart" });
    expect(bandChart.querySelectorAll(".recharts-line-curve")).toHaveLength(
      within(band).getAllByRole("button").length + 1,
    );
    fireEvent.click(within(band).getByRole("button", { name: "Gamma" }));
    expect(onSelect).toHaveBeenCalledWith("issuer-2");

    const heat = screen.getByRole("table", { name: "Difference heat grid" });
    const alphaHeat = within(heat).getByRole("row", { name: /Alpha/ });
    expect(alphaHeat).toHaveTextContent("−2x");
    expect(within(alphaHeat).getAllByRole("cell")[0]).toHaveAttribute(
      "aria-label",
      "−2x: Prior 10x (FY2024 issuer basis); Current 8x (FY2025 issuer basis)",
    );
    expect(within(heat).getByRole("row", { name: /Gamma/ })).toHaveTextContent("1x");
    expect(within(heat).getByRole("row", { name: /Epsilon/ })).toHaveTextContent(
      "FY2025: other period; no figure for FY2025",
    );
    expect(within(heat).getAllByRole("link", { name: "Open run" })).toHaveLength(5);
    expect(within(alphaHeat).getAllByRole("link")).toHaveLength(1);
    expect(within(alphaHeat).getByRole("link", { name: "Open run" })).toHaveAttribute(
      "href",
      expect.stringContaining("/report/folder-0#evidence/"),
    );
  });

  it("does not draw time series when the selected field periods cannot be ordered", () => {
    const { data, issuers } = fixture();
    const unordered = unorder(data);
    const { rerender } = render(
      <Patterns data={unordered} issuers={issuers} selected={null} onSelect={vi.fn()} />,
    );
    expect(screen.getAllByText(/periods cannot be put in time order/i).length).toBeGreaterThan(0);
    for (const regionName of [
      "Issuers left out of cohort band ordering",
      "Issuers left out of difference heat grid",
    ]) {
      const region = screen.getByRole("region", { name: regionName });
      const alpha = within(region)
        .getByText(/Alpha: periods cannot be ordered/, { exact: false })
        .closest("li");
      expect(alpha).not.toBeNull();
      if (!alpha) throw new Error("unorderable issuer row is missing");
      const periodEvidence = within(alpha).getByText("Period evidence (3)");
      expect(periodEvidence).toBeVisible();
      expect(periodEvidence.closest("details")).not.toHaveAttribute("open");
      const traceLinks = within(alpha).getAllByRole("link", { hidden: true });
      expect(traceLinks).toHaveLength(4);
      for (const link of traceLinks) expect(link).not.toBeVisible();
      expect(within(alpha).getByRole("link", { name: "Open run", hidden: true })).toHaveAttribute(
        "href",
        expect.stringContaining("/report/folder-0"),
      );
      expect(
        within(alpha).getAllByRole("link", { name: "Evidence", hidden: true }),
      ).toHaveLength(3);
    }
    expect(screen.getByRole("table", { name: "Two measures data" })).toBeInTheDocument();
    const onePeriod = {
      ...data,
      facts: data.facts.filter((item) => item.period === "FY2026"),
    };
    rerender(<Patterns data={onePeriod} issuers={issuers} selected={null} onSelect={vi.fn()} />);
    const onePeriodTable = screen.getByRole("table", { name: "Level versus difference data" });
    const alpha = within(onePeriodTable)
      .getAllByRole("row", { name: /Alpha.*FY2026/ })
      .find((row) => row.querySelector("button")?.textContent === "Alpha");
    if (!alpha) throw new Error("Alpha issuer row is missing");
    expect(alpha).toHaveTextContent("7x");
    expect(alpha).toHaveTextContent("No adjacent prior period");
    expect(within(alpha).getByRole("link", { name: /Open run/ })).toHaveAccessibleName(/FY2026: 7x.*basis FY2026 issuer basis/i);
  });

  it("keeps the recognized axis chronological when one issuer has an unplaceable period", () => {
    const { data, issuers } = fixture();
    const selectedIssuers = issuers.slice(0, 4);
    const [alpha, beta, gamma, delta] = selectedIssuers;
    if (!alpha || !beta || !gamma || !delta) throw new Error("fixture cohort is incomplete");
    const debtFacts = [
      fact(alpha, debt, "FY2025", "12", "x", 1),
      fact(alpha, debt, "FY2024", "10", "x", 2),
      fact(beta, debt, "FY2025", "22", "x", 3),
      fact(beta, debt, "FY2024", "20", "x", 4),
      fact(gamma, debt, "FY2025", "32", "x", 5),
      fact(gamma, debt, "FY2024", "30", "x", 6),
      fact(delta, debt, "Unspecified", "44", "x", 7),
    ];
    const coverFacts = selectedIssuers
      .slice(0, 3)
      .map((issuer, index) => fact(issuer, cover, "FY2025", String(index + 2), "x", index + 8));
    const orderedFixture = {
      ...data,
      facts: [...data.facts.filter((item) => item.field !== debt), ...debtFacts, ...coverFacts],
    };
    render(
      <Patterns
        data={orderedFixture}
        issuers={selectedIssuers}
        selected={null}
        onSelect={vi.fn()}
      />,
    );

    expect(screen.getByLabelText("Period")).toHaveValue("FY2025");
    expect(screen.getByText("FY2025 versus FY2024")).toBeInTheDocument();
    const level = screen.getByRole("table", { name: "Level versus difference data" });
    const alphaRow = within(level)
      .getAllByRole("row", { name: /Alpha.*FY2025/ })
      .filter((row) => row.querySelector("button")?.textContent === "Alpha")[0];
    expect(alphaRow).toHaveTextContent(/12x.*\+2x/);
    const excluded = screen.getByRole("region", {
      name: "Issuers not plotted in level versus difference",
    });
    expect(excluded).toHaveTextContent(
      "Delta: Total debt / EBITDA: other period; Total debt / EBITDA: periods cannot be ordered",
    );
    const band = screen.getByRole("table", { name: "Cohort band data" });
    expect(
      within(band)
        .getAllByRole("row")
        .slice(1)
        .map((row) => row.textContent),
    ).toEqual(
      expect.arrayContaining([
        expect.stringContaining("FY2024"),
        expect.stringContaining("FY2025"),
      ]),
    );
    expect(within(band).getAllByRole("row").slice(1)[0]).toHaveTextContent("FY2024");
    const heat = screen.getByRole("table", { name: "Difference heat grid" });
    expect(
      within(heat).getByRole("columnheader", { name: "FY2024 to FY2025" }),
    ).toBeInTheDocument();
    const two = screen.getByRole("table", { name: "Two measures data" });
    expect(within(two).getByRole("row", { name: /Alpha/ })).toHaveTextContent("12x");
  });

  it("keeps sparse table facts and states a gap without empty plots or zero medians", () => {
    const { data, issuers } = fixture();
    const sparse = issuers.slice(0, 2);
    const { rerender } = render(
      <Patterns data={data} issuers={sparse} selected={null} onSelect={vi.fn()} />,
    );
    expect(screen.queryByRole("img", { name: "Level against difference scatter chart" })).toBeNull();
    expect(screen.queryByRole("img", { name: "Two measures scatter chart" })).toBeNull();
    expect(screen.getByRole("table", { name: "Level versus difference data" })).toHaveTextContent(
      "Alpha",
    );
    expect(screen.getByRole("table", { name: "Two measures data" })).toHaveTextContent("7x");
    expect(within(screen.getByRole("table", { name: "Level versus difference data" })).queryByRole("row", { name: /Median/ })).toBeNull();
    expect(screen.getAllByText(/fewer than three qualifying issuers/i)).toHaveLength(2);
    expect(screen.queryByText(/paired 0|Current 0/i)).toBeNull();

    rerender(<Patterns data={data} issuers={issuers.slice(0, 3)} selected={null} onSelect={vi.fn()} />);
    expect(screen.getAllByRole("img")).toHaveLength(3);
    expect(within(screen.getByRole("table", { name: "Level versus difference data" })).getByRole("row", { name: /Median/ })).toHaveTextContent("Current cohort: 3; paired: 3");

    rerender(<Patterns data={data} issuers={[]} selected={null} onSelect={vi.fn()} />);
    expect(screen.queryByRole("img", { name: "Level against difference scatter chart" })).toBeNull();
    expect(screen.queryByRole("img", { name: "Two measures scatter chart" })).toBeNull();
    expect(screen.queryByText(/0(?:x|; paired)/i)).toBeNull();
    expect(screen.getAllByText(/no qualifying figures|no issuers qualify on both measures/i)).toHaveLength(2);
  });

  it("keeps the period control selection when changing the measure", () => {
    const { data, issuers } = fixture();
    render(<Patterns data={data} issuers={issuers} selected={null} onSelect={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Period"), { target: { value: "FY2025" } });
    fireEvent.change(screen.getByLabelText("Measure"), { target: { value: cover } });
    expect(screen.getByLabelText("Period")).toHaveValue("FY2025");
  });

  it("lists an unorderable issuer in a mixed cohort beside its exact other-period reason", () => {
    const { data, issuers } = fixture();
    const mixed = unorder(data, "issuer-2");
    render(<Patterns data={mixed} issuers={issuers} selected={null} onSelect={vi.fn()} />);
    const leftOut = screen.getByRole("region", {
      name: "Issuers not plotted in level versus difference",
    });
    expect(leftOut).toHaveTextContent(
      "Gamma: Total debt / EBITDA: other period; Total debt / EBITDA: periods cannot be ordered",
    );
    expect(leftOut).toHaveTextContent("Epsilon: Total debt / EBITDA: other period");
  });

  it("omits cohort periods with fewer than three qualified issuers and preserves the chart gap", () => {
    const { data, issuers } = fixture();
    const sparse = {
      ...data,
      facts: data.facts.filter(
        (item) => item.period !== "FY2025" || item.issuer === "issuer-0" || item.issuer === "issuer-1",
      ),
    };
    render(<Patterns data={sparse} issuers={issuers} selected={null} onSelect={vi.fn()} />);
    const band = screen.getByRole("table", { name: "Cohort band data" });
    expect(within(band).queryByRole("row", { name: /FY2025/ })).toBeNull();
    const leftOut = screen.getByRole("region", { name: "Periods left out of cohort band" });
    expect(leftOut).toHaveTextContent("FY2025: 2 of 5 qualify; fewer than three");
    expect(leftOut).toHaveTextContent("Gamma: other period");
    const lines = screen
      .getByRole("img", { name: "Cohort band over time chart" })
      .querySelectorAll(".recharts-line-curve");
    expect(lines).toHaveLength(6);
    expect(lines.item(1).getAttribute("d")?.match(/M/g)).toHaveLength(2);
  });

  it("keeps cash differences neutral", () => {
    const { data, issuers } = fixture();
    const cash = "cp-1/liquidity/cash";
    const cashData = {
      ...data,
      fields: data.fields.map((item) => (item.id === debt ? { ...item, id: cash, label: "Cash" } : item)),
      facts: data.facts.map((item) => (item.field === debt ? { ...item, field: cash } : item)),
    };
    render(<Patterns data={cashData} issuers={issuers} selected={null} onSelect={vi.fn()} />);
    const heat = screen.getByRole("table", { name: "Difference heat grid" });
    const alpha = within(heat).getByRole("row", { name: /Alpha/ });
    expect(within(alpha).getAllByRole("cell")[0]).toHaveStyle({ backgroundColor: NEUTRAL[1] });
    expect(screen.getByText(/Neutral: no ruled Better or Worse direction/)).toBeInTheDocument();
  });

  it("leaves duplicate and differently unitized period cells empty", () => {
    const { data, issuers } = fixture();
    const alpha = issuers.find((issuer) => issuer.name === "Alpha");
    const beta = issuers.find((issuer) => issuer.name === "Beta");
    if (!alpha || !beta) throw new Error("fixture issuers are incomplete");
    const facts = data.facts.filter(
      (item) => !(item.issuer === beta.key && item.field === debt && item.period === "FY2025"),
    );
    facts.push(fact(alpha, debt, "FY2025", "8.5", "x", facts.length + 1));
    facts.push(fact(beta, debt, "FY2025", "19", "USD millions", facts.length + 1));
    render(<Patterns data={{ ...data, facts }} issuers={issuers} selected={null} onSelect={vi.fn()} />);
    const heat = screen.getByRole("table", { name: "Difference heat grid" });
    expect(within(heat).getByRole("row", { name: /Alpha/ })).toHaveTextContent(
      "FY2025: more than one figure",
    );
    expect(within(heat).getByRole("row", { name: /Beta/ })).toHaveTextContent(
      "FY2025: other unit (USD millions)",
    );
  });

  it("derives Y-axis Better/Worse labels from endpoint sign, suppresses zero, and hides labels when lower-is-better has negative multiples", () => {
    const { data, issuers } = fixture();
    const baseFacts = data.facts.filter((item) => item.field !== debt);
    const withDebtPairs = (pairs: [string, string][]): Coverage => ({
      ...data,
      facts: [
        ...baseFacts,
        ...pairs.flatMap(([fy25, fy26], i) => [
          fact(issuers[i] as Issuer, debt, "FY2025", fy25, "x", i * 2 + 1),
          fact(issuers[i] as Issuer, debt, "FY2026", fy26, "x", i * 2 + 2),
        ]),
      ],
    });
    const three = issuers.slice(0, 3);
    const { rerender } = render(
      <Patterns
        data={withDebtPairs([
          ["4.0", "4.5"],
          ["5.0", "6.0"],
          ["6.0", "8.0"],
        ])}
        issuers={three}
        selected={null}
        onSelect={vi.fn()}
      />,
    );
    const plot = () => screen.getByRole("img", { name: "Level against difference scatter chart" });
    const yTicks = () =>
      [
        ...plot().querySelectorAll(".recharts-yAxis-tick-labels .recharts-cartesian-axis-tick-value"),
      ].map((node) => node.textContent);
    expect(yTicks()).toEqual(["Worse +0.5x", "Worse +2x"]);

    // Endpoint at 0 has no Better/Worse word.
    rerender(
      <Patterns
        data={withDebtPairs([
          ["4.0", "4.0"],
          ["5.0", "6.0"],
          ["6.0", "8.0"],
        ])}
        issuers={three}
        selected={null}
        onSelect={vi.fn()}
      />,
    );
    expect(yTicks()).toEqual(["0x", "Worse +2x"]);

    // Negative leverage multiple suppresses Better/Worse completely on Y-axis.
    rerender(
      <Patterns
        data={withDebtPairs([
          ["-1.0", "-2.0"],
          ["5.0", "6.0"],
          ["6.0", "8.0"],
        ])}
        issuers={three}
        selected={null}
        onSelect={vi.fn()}
      />,
    );
    expect(yTicks()).toEqual(["−1x", "+2x"]);
  });

  it("renders level median when >= 3 current members exist with < 3 paired diffs, traces prior operands when differenceMedian exists, and omits computed from Two measures", () => {
    const { data, issuers } = fixture();
    // Two measures heading must not say "computed".
    const { rerender } = render(
      <Patterns data={data} issuers={issuers} selected={null} onSelect={vi.fn()} />,
    );
    const twoSection = screen.getByRole("region", { name: "Two measures" });
    expect(
      within(twoSection).getByRole("heading", { level: 3, name: /^Two measures/ }),
    ).toHaveTextContent(/^Two measures$/);

    // Median trace with differenceMedian present includes BOTH current and prior operands.
    const levelTable = screen.getByRole("table", { name: "Level versus difference data" });
    const medianRow = within(levelTable).getByRole("row", { name: /Median \(computed\)/ });
    fireEvent.click(within(medianRow).getByText("Open run evidence"));
    expect(
      within(medianRow).getByText(/Prior difference input FY2025: 8x; basis FY2025 issuer basis/),
    ).toBeInTheDocument();
    expect(within(medianRow).getAllByRole("link", { name: /Open run/ })).toHaveLength(9);

    // 3 current members at FY2026, only 2 with FY2025 prior facts (< 3 paired diffs).
    const fewerPaired: Coverage = {
      ...data,
      facts: data.facts.filter(
        (item) => !(item.field === debt && item.period === "FY2025" && item.issuer === "issuer-2"),
      ),
    };
    rerender(
      <Patterns data={fewerPaired} issuers={issuers.slice(0, 3)} selected={null} onSelect={vi.fn()} />,
    );
    const sparseMedianRow = within(
      screen.getByRole("table", { name: "Level versus difference data" }),
    ).getByRole("row", { name: /Median \(computed\)/ });
    expect(sparseMedianRow).toHaveTextContent("17x");
    expect(sparseMedianRow).toHaveTextContent("No median (fewer than three paired issuers)");
  });
});
