// S6 Phase B, key K2 (B2a, B2b): the three side-card bodies, the readers and `figureTrace`.
// Written by hand from phase-b-s2-plan.md section 6 K2 items 7-13 and the appended rulings: H2 (one
// TraceButton per figure card), H3 (`figureTrace`), M6 (C-O4r: peers for an issuer with no net
// leverage, a trend that breaks where the period kind changes), S6-Q28 (panels write a negative with
// a dash). The implementer does not edit, rename, skip or weaken it.
// S6-C5b (phase-c-plan.md 6.2): K2-10 re-keyed for the panel's sector lines (3.7), H3 re-keyed for the
// RV book's file and reason (3.4), and K-CUR item 10 (3.10).
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { ScatterView } from "./ScatterView";
import { SidePanel } from "./SidePanel";
import { TrendView } from "./TrendView";
import { figureTrace } from "./figureTrace";
import { scatterHasFigures, trendHasFigures } from "./panelReaders";
import { groupOf, rowsOf, type Reply } from "./model";
import {
  build,
  fact,
  instrument,
  NET,
  sectorEntry,
  type Options,
  type RvSector,
} from "./replyFixture";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const NEVER = /\b(score|weight|cheap|rich|attractive|improving|deteriorating|recommendation)s?\b/i;
const TEMPERATURE_WORD = /\b(warm|hot)\b/i;
const SHA = "c".repeat(64); // replyFixture.ts:10
/** H2: the default `labelWithState` name of a trace button (TraceControl.tsx:128-131). */
const SOURCES = /^Sources · \d+ (reference|gap|limitation|note)s?$/;

const noWords = (container: HTMLElement) => {
  expect(container.textContent).not.toMatch(NEVER);
  expect(container.textContent).not.toMatch(TEMPERATURE_WORD);
};

function rowsFor(data: Reply) {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("the fixture holds no period group");
  return { group, rows: rowsOf(data, group) };
}

/** The trace buttons of a figure card, as [name, aria-description]. */
const traceButtons = () =>
  screen
    .queryAllByRole("button", { name: SOURCES })
    .map((button) => ({ button, title: button.getAttribute("aria-description") }));

// K2-7 reply: Coverage.page.test.tsx:275-276 (R2 0.81, the point 100bps below).
const SCATTER_KEYS = ["p1", "p2", "p3", "p4", "p5"];
const DM = ["100", "300", "200", "400", "500"];
const scatterData = (unitOfP5 = "x"): Reply =>
  build(
    SCATTER_KEYS,
    SCATTER_KEYS.map((key, at) => fact(key, NET, String(at + 1), key === "p5" ? unitOfP5 : "x")),
    {
      instruments: SCATTER_KEYS.map((key, at) =>
        instrument(key, at + 1, { dm: { text: DM[at] ?? "", unit: "bps" } }),
      ),
    },
  );
// S6-C1b (phase-c-plan.md 3.1, 6.1): with net, gross, secured and cover figures on the five issuers
// the figure names five measures, in 3.1's axis order (ScatterView.tsx:45-48 today holds two fact axes).
const GROSS = "cp-1/coverage-data/gross-leverage";
const SECURED = "cp-1/coverage-data/secured-leverage";
const COVER = "cp-1/coverage-data/interest-cover";
const fiveMeasures = (): Reply => {
  const field = (id: string, label: string) => ({
    id,
    module: "CP-1",
    group: "Coverage data",
    label,
    kind: "number" as const,
    series: "period" as const,
  });
  return build(
    SCATTER_KEYS,
    SCATTER_KEYS.flatMap((key, at) => [
      fact(key, NET, String(at + 1), "x"),
      fact(key, GROSS, String(at + 2), "x"),
      fact(key, SECURED, String((at + 1) / 2), "x"),
      fact(key, COVER, String(at + 3), "x"),
    ]),
    {
      instruments: SCATTER_KEYS.map((key, at) =>
        instrument(key, at + 1, { dm: { text: DM[at] ?? "", unit: "bps" } }),
      ),
      extraFields: [field(GROSS, "gross leverage"), field(SECURED, "secured leverage")],
    },
  );
};
const PARALLEL_FIVE =
  "5 issuers across 5 measures: Net lev, Total lev, Secured lev, Int cover, 3Y DM. The table view lists every figure.";
const PARALLEL = "5 issuers across 2 measures: Net lev, 3Y DM. The table view lists every figure."; // ParallelCoordinates.tsx:126-128

describe("K2-7: the scatter body, with its depth", () => {
  it("compact draws the plot and no parallel-coordinates figure", () => {
    const data = scatterData();
    render(<ScatterView data={data} rows={rowsFor(data).rows} depth="compact" />);
    expect(screen.queryByRole("img", { name: /^5 issuers across/ })).toBeNull();
    expect(screen.queryByRole("img", { name: "net leverage against 3Y DM" })).not.toBeNull();
  });

  it("detailed adds one parallel-coordinates figure named by its measures", () => {
    const data = scatterData();
    render(<ScatterView data={data} rows={rowsFor(data).rows} depth="detailed" />);
    expect(screen.getAllByRole("img", { name: /^5 issuers across/ })).toHaveLength(1);
    expect(screen.getByRole("img", { name: PARALLEL })).toBeTruthy();
    // Measures side by side is the figure's title (plan 3.4).
    expect(screen.getByRole("heading", { name: "Measures side by side" })).toBeTruthy();
  });

  it("S6-C1b: net, gross, secured and cover figures on five issuers name five measures in order", () => {
    const data = fiveMeasures();
    render(<ScatterView data={data} rows={rowsFor(data).rows} depth="detailed" />);
    expect(screen.getAllByRole("img", { name: /^5 issuers across/ })).toHaveLength(1);
    expect(screen.getByRole("img", { name: PARALLEL_FIVE })).toBeTruthy();
  });

  it.each(["compact", "detailed"] as const)(
    "%s: the fitted line is labelled computed with R2 0.81 and the point 100bps below",
    (depth) => {
      const data = scatterData();
      render(<ScatterView data={data} rows={rowsFor(data).rows} depth={depth} />);
      fireEvent.click(screen.getByRole("checkbox", { name: "Fitted line" }));
      const label = screen.getByText(/fitted line, computed/).parentElement?.textContent ?? "";
      expect(label).toContain("R² 0.81");
      expect(label).toContain("5 issuers");
      expect(screen.getByLabelText(/Issuer P3 ·.*100bps below line/)).toBeTruthy();
    },
  );

  it("is a body: no card frame of R16 and no region named Scatter", () => {
    const data = scatterData();
    const { container } = render(
      <ScatterView data={data} rows={rowsFor(data).rows} depth="detailed" />,
    );
    expect(container.querySelector(".cs-cov-card")).toBeNull();
    expect(screen.queryByRole("region", { name: "Scatter" })).toBeNull();
    noWords(container);
  });

  it("the selected issuer's line is the one drawn on top (selected = its key)", () => {
    const data = scatterData();
    const { container } = render(
      <ScatterView data={data} rows={rowsFor(data).rows} depth="detailed" selected="p2" />,
    );
    const paths = [...container.querySelectorAll("path[data-issuer]")];
    expect(paths).toHaveLength(5);
    expect(paths[paths.length - 1]?.getAttribute("data-issuer")).toBe("p2");
  });
});

describe("K2-8: a figure in another unit is not plotted on the parallel axes (R16-8)", () => {
  it("p5's net leverage in % is a dash in the figure's table; the figure still names 5 issuers", () => {
    const data = scatterData("%");
    render(<ScatterView data={data} rows={rowsFor(data).rows} depth="detailed" />);
    expect(screen.getByRole("img", { name: PARALLEL })).toBeTruthy();
    const figure = screen.getByRole("figure", { name: "Measures side by side" });
    fireEvent.click(within(figure).getByRole("button", { name: "Table" }));
    const table = within(figure).getByRole("table");
    const row = within(table)
      .getAllByRole("row")
      .find((item) => within(item).queryByRole("rowheader", { name: "Issuer P5" }) !== null);
    if (!row) throw new Error("no row for Issuer P5");
    const cells = within(row).getAllByRole("cell");
    expect(table.querySelectorAll("th[scope='col'], [role='columnheader']")[1]?.textContent).toBe(
      "Net lev",
    );
    expect(cells[0]).toHaveTextContent(/^–$/);
    // Its 3Y DM is written.
    expect(cells[1]).toHaveTextContent("500bps");
  });
});

describe("K2-9: the readers the page's empty rule uses", () => {
  it("scatterHasFigures needs a figure and a 3-to-5-year instrument with a market figure", () => {
    const without = build(["a", "b"], [fact("a", NET, "4.00", "x")]);
    expect(scatterHasFigures(without, rowsFor(without).rows)).toBe(false);
    expect(trendHasFigures(without, rowsFor(without).rows)).toBe(true);
    const withDm = build(["a", "b"], [fact("a", NET, "4.00", "x")], {
      instruments: [instrument("a", 1, { dm: { text: "100", unit: "bps" } })],
    });
    expect(scatterHasFigures(withDm, rowsFor(withDm).rows)).toBe(true);
  });

  it("an instrument with no figure, or none at 3 to 5 years, is not a market figure", () => {
    const noFigure = build(["a"], [fact("a", NET, "4.00", "x")], {
      instruments: [instrument("a", 1)],
    });
    expect(scatterHasFigures(noFigure, rowsFor(noFigure).rows)).toBe(false);
    const longDated = build(["a"], [fact("a", NET, "4.00", "x")], {
      instruments: [
        instrument("a", 1, { tenor: "over 5 years", dm: { text: "100", unit: "bps" } }),
      ],
    });
    expect(scatterHasFigures(longDated, rowsFor(longDated).rows)).toBe(false);
  });

  it("trendHasFigures is false with no fact", () => {
    const empty = build(["a"], []);
    expect(trendHasFigures(empty, rowsFor(empty).rows)).toBe(false);
  });

  it("trendHasFigures is false where the only fact is a gap", () => {
    const gap = { ...fact("a", NET, "–", "x"), gap: true, at: null, reason: "not disclosed" };
    const data = build(["a"], [gap]);
    expect(trendHasFigures(data, rowsFor(data).rows)).toBe(false);
  });
});

/** Each segment's x values, sorted by first x: a polyline's points, or a path's d split at every M (absolute M/L). */
function chartSegments(chart: Element): number[][] {
  const segments: number[][] = [];
  for (const line of chart.querySelectorAll("polyline")) {
    const numbers = (line.getAttribute("points") ?? "").match(/-?\d*\.?\d+/gu) ?? [];
    segments.push(numbers.map(Number).filter((_, index) => index % 2 === 0));
  }
  for (const path of chart.querySelectorAll("path")) {
    for (const part of (path.getAttribute("d") ?? "").split("M").slice(1)) {
      const numbers = part.match(/-?\d*\.?\d+/gu) ?? [];
      segments.push(numbers.map(Number).filter((_, index) => index % 2 === 0));
    }
  }
  return segments.sort((left, right) => (left[0] ?? 0) - (right[0] ?? 0));
}

describe("K2-10: Quartiles and peers", () => {
  const one = () => build(["a"], [fact("a", NET, "2.25", "x")]);
  const panel = (data: Reply, depth: "compact" | "detailed", onClose = vi.fn()) => {
    const { group, rows } = rowsFor(data);
    const row = rows[0];
    if (!row) throw new Error("no row");
    return render(
      <SidePanel data={data} group={group} rows={rows} row={row} onClose={onClose} depth={depth} />,
    );
  };

  it("compact: heading, the fewer-than-three words, the two sections, the report link and Close", () => {
    const { container } = panel(one(), "compact");
    const heading = screen.getByRole("heading", { level: 3, name: "Issuer A" });
    expect(within(heading).getByRole("link")).toHaveAttribute("href", "/report/a-folder");
    expect(container.textContent).toContain(
      "Fewer than three issuers have a figure; no quartiles.",
    );
    expect(container.querySelector(".cs-cov-quartile")).toBeNull();
    expect(screen.getByRole("region", { name: "Figures against the group" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Nearest peers" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open report" })).toHaveAttribute(
      "href",
      "/report/a-folder",
    );
    expect(screen.getByRole("button", { name: "Close panel" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Ratings" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Latest stories" })).toBeNull();
    noWords(container);
  });

  it("detailed: Ratings and Latest stories as well", () => {
    panel(one(), "detailed");
    expect(screen.getByRole("region", { name: "Ratings" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Latest stories" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Figures against the group" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Nearest peers" })).toBeTruthy();
  });

  it("S6-Q28: the panel writes a negative figure with a dash, not in parentheses", () => {
    panel(build(["a"], [fact("a", NET, "-0.40", "x")]), "compact");
    const section = screen.getByRole("region", { name: "Figures against the group" });
    expect(section.textContent).toContain("–0.40x");
    expect(section.textContent).not.toContain("(0.40x)");
  });

  it("M6 (C-O4r): peers are listed for an issuer with no net leverage, and its own value reads not written", () => {
    const peers: NonNullable<Options["peers"]> = {
      "FY/2024-Q3": {
        a: {
          computed: true,
          fewer: false,
          netLeverage: null,
          peers: [
            { issuer: "b", name: "Issuer B", named: false, netLeverage: null },
            { issuer: "c", name: "Issuer C", named: false, netLeverage: null },
          ],
        },
      },
    };
    panel(build(["a", "b", "c"], [], { peers }), "compact");
    const section = screen.getByRole("region", { name: "Nearest peers" });
    const items = within(section).getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([
      expect.stringContaining("Issuer B"),
      expect.stringContaining("Issuer C"),
    ]);
    expect(section.textContent).toMatch(/\bnot written\b/);
    expect(section.textContent).not.toContain("no net leverage stated");
    expect(section.textContent).not.toContain("No peers to name");
  });
});

describe("K2-10 (re-keyed, C5b): the panel's sector lines (phase-c-plan.md 3.7, 3.3 sectorOf)", () => {
  // The heading's own words: the period group is `FY · Q3-24` (the label of replyFixture's group without
  // its count; SidePanel.tsx:205-207 draws it after the sector today).
  const GROUP = "FY · Q3-24";
  const draw = (data: Reply, key = "a") => {
    const { group, rows } = rowsFor(data);
    const row = rows.find((item) => item.issuer.key === key);
    if (!row) throw new Error(`no row ${key}`);
    return render(
      <SidePanel
        data={data}
        group={group}
        rows={rows}
        row={row}
        onClose={vi.fn()}
        depth="compact"
      />,
    );
  };
  /** The paragraphs of the panel's header, in order: the sector line, then the optional L3 line. */
  const lines = (container: HTMLElement) =>
    [...(container.querySelector("header")?.querySelectorAll("p") ?? [])].map(
      (item) => item.textContent,
    );
  const withEntry = (entry: RvSector | null, over: Options = {}) =>
    build(["a"], [fact("a", NET, "2.25", "x")], {
      ...over,
      rv: {
        sectors: entry ? { a: entry } : {},
        matched: over.rv?.matched ?? ["a"],
        ...(over.rv ?? {}),
      },
    });

  it("known: 'L1 · L2 · <group>', then 'L3: <sub-sector>' where the book gives one", () => {
    const { container } = draw(withEntry(sectorEntry({ l3: "Cable", subGroup: "Broadband" })));
    expect(lines(container)).toEqual([
      `Communications · Telecommunications · ${GROUP}`,
      "L3: Cable",
    ]);
  });

  it("known with no L3: the one line only", () => {
    const { container } = draw(withEntry(sectorEntry({ source: "bics", l2: "Media" })));
    expect(lines(container)).toEqual([`Communications · Media · ${GROUP}`]);
  });

  const UNCLASSIFIED = { l1: "Unclassified", l2: null, source: "none" as const };

  it("unclassified and held: 'Unclassified · <group>' and the book's sub-sector as L3", () => {
    const { container } = draw(withEntry(sectorEntry({ ...UNCLASSIFIED, l3: "Cable" })));
    expect(lines(container)).toEqual([`Unclassified · ${GROUP}`, "L3: Cable"]);
  });

  it("unclassified, held, sectors differ (l3 null): the one line only", () => {
    const { container } = draw(
      withEntry(sectorEntry({ ...UNCLASSIFIED, reason: "sectors differ", tab: null })),
    );
    expect(lines(container)).toEqual([`Unclassified · ${GROUP}`]);
  });

  it("unclassified and not held (not in matched): 'Run sector: <sector>' (O-22)", () => {
    const { container } = draw(
      withEntry(sectorEntry({ ...UNCLASSIFIED, reason: "no RV book row", tab: null }), {
        rv: { matched: [] },
      }),
    );
    expect(lines(container)).toEqual([`Unclassified · ${GROUP}`, "Run sector: Aerospace"]);
  });

  it("unclassified, not held, the run states no sector: the one line only", () => {
    const { container } = draw(
      withEntry(sectorEntry({ ...UNCLASSIFIED, reason: "no RV book row", tab: null }), {
        rv: { matched: [] },
        sectors: { a: null },
      }),
    );
    expect(lines(container)).toEqual([`Unclassified · ${GROUP}`]);
  });

  it("no entry for the issuer while the desk is read: 'Sector not known · <group>', no second line", () => {
    const { container } = draw(withEntry(null));
    expect(lines(container)).toEqual([`Sector not known · ${GROUP}`]);
  });

  it("the desk not known (never read): 'Sector not known · <group>'", () => {
    const { container } = draw(withEntry(sectorEntry(), { rv: { readAt: null } }));
    expect(lines(container)).toEqual([`Sector not known · ${GROUP}`]);
  });
});

describe("K-CUR item 10: the panel's market-group sentence (phase-c-plan.md 3.10 point 3)", () => {
  const NO_CURRENCY =
    "The RV book states no currency for this instrument, so it joins no market group.";
  const keys = ["a", "b", "c", "d"];
  const dmValues = ["400", "410", "430", "500"]; // hand-worked in the plan: median of a, b, c is 410
  const data = () =>
    build(keys, [], {
      instruments: keys.map((key, at) =>
        instrument(key, 1, {
          currency: key === "d" ? null : "USD",
          dm: { text: dmValues[at] ?? "", unit: "bps" },
        }),
      ),
    });
  const dmItem = (key: string) => {
    const { group, rows } = rowsFor(data());
    const row = rows.find((item) => item.issuer.key === key);
    if (!row) throw new Error(`no row ${key}`);
    render(
      <SidePanel
        data={data()}
        group={group}
        rows={rows}
        row={row}
        onClose={vi.fn()}
        depth="compact"
      />,
    );
    const section = screen.getByRole("region", { name: "Figures against the group" });
    const item = within(section).getByText("3Y DM").closest("li");
    if (!item) throw new Error("no 3Y DM item");
    return item;
  };

  it("(fails first) d, no stated currency: its own 500bps, the reason sentence, and no 'vs median' sentence", () => {
    const item = dmItem("d");
    expect(item.querySelectorAll("span")[1]?.textContent).toBe("500bps");
    expect(item.querySelector("p")?.textContent).toBe(NO_CURRENCY);
    expect(item.textContent).not.toContain("vs median");
  });

  it("(pin: passes today) c, three USD instruments: the 'vs median of 3' sentence (N counts d out)", () => {
    const item = dmItem("c");
    expect(item.querySelectorAll("span")[1]?.textContent).toBe("430bps");
    expect(item.querySelector("p")?.textContent).toBe(
      "+20bps vs median of 3 (1L · 3–5y · B), computed",
    );
  });
});

describe("K2-11: no drawer at any width (G-24)", () => {
  const stubWidth = (narrow: boolean) => {
    // The query the retired drawer used (R16, SidePanel.tsx: "(max-width: 1439px)").
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: narrow && query.includes("1439"),
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
  };

  function Page({ onClose }: { onClose: () => void }) {
    const data = build(["a"], [fact("a", NET, "2.25", "x")]);
    const { group, rows } = rowsFor(data);
    const [open, setOpen] = useState(true);
    const row = rows[0];
    if (!row) throw new Error("no row");
    return (
      <>
        <button type="button" data-open-panel="a">
          opener
        </button>
        {open && (
          <SidePanel
            data={data}
            group={group}
            rows={rows}
            row={row}
            depth="compact"
            onClose={() => {
              onClose();
              setOpen(false);
            }}
          />
        )}
      </>
    );
  }

  describe.each([
    ["below 1440", true],
    ["at 1440 and above", false],
  ])("%s", (_name, narrow) => {
    it("has no dialog, no backdrop and nothing inert; Escape closes nothing", () => {
      stubWidth(narrow);
      const onClose = vi.fn();
      const { container } = render(<Page onClose={onClose} />);
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(document.querySelector(".cs-cov-backdrop")).toBeNull();
      expect(document.querySelector("[inert]")).toBeNull();
      expect(document.querySelector("[aria-modal]")).toBeNull();
      fireEvent.keyDown(document, { key: "Escape" });
      fireEvent.keyDown(document.body, { key: "Escape" });
      expect(onClose).not.toHaveBeenCalled();
      expect(screen.getByRole("heading", { level: 3, name: "Issuer A" })).toBeTruthy();
      noWords(container);
    });

    it("focus is on the heading on mount; Close calls onClose once and returns focus to the opener", () => {
      stubWidth(narrow);
      const onClose = vi.fn();
      render(<Page onClose={onClose} />);
      expect(document.activeElement).toBe(
        screen.getByRole("heading", { level: 3, name: "Issuer A" }),
      );
      act(() => {
        fireEvent.click(screen.getByRole("button", { name: "Close panel" }));
      });
      expect(onClose).toHaveBeenCalledTimes(1);
      expect(screen.queryByRole("heading", { name: "Issuer A" })).toBeNull();
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "opener" }));
    });
  });
});

describe("K2-12: the trend body", () => {
  const series = () =>
    build(
      ["a"],
      [
        fact("a", NET, "5.00", "x", "FY2022", null),
        fact("a", NET, "4.50", "x", "FY2023", null),
        fact("a", NET, "4.00", "x"),
      ],
    );

  it("compact holds the Trend table inside a Table view disclosure", () => {
    const data = series();
    const { container } = render(
      <TrendView data={data} rows={rowsFor(data).rows} depth="compact" />,
    );
    const region = screen.getByRole("region", { name: "Trend table", hidden: true });
    const details = region.closest("details");
    expect(details).not.toBeNull();
    expect(details?.querySelector("summary")?.textContent).toBe("Table view");
    expect(container.querySelector(".cs-cov-card")).toBeNull();
    noWords(container);
  });

  it("detailed holds the Trend table open, in no disclosure", () => {
    const data = series();
    render(<TrendView data={data} rows={rowsFor(data).rows} depth="detailed" />);
    const region = screen.getByRole("region", { name: "Trend table" });
    expect(region.closest("details")).toBeNull();
  });

  it("M6 (C-O4r): a line breaks where the period kind changes and never joins kinds", () => {
    // Two fiscal years, then two last-twelve-month periods: kinds FY then LTM (periodKinds.ts).
    const data = build(
      ["a"],
      [
        fact("a", NET, "5.00", "x", "FY2022", null),
        fact("a", NET, "4.50", "x", "FY2023", null),
        fact("a", NET, "4.20", "x", "LTM Sep-24", null),
        fact("a", NET, "4.00", "x", "LTM Dec-24"),
      ],
    );
    const { container } = render(
      <TrendView data={data} rows={rowsFor(data).rows} depth="compact" />,
    );
    const [chart] = container.querySelectorAll('svg[role="img"]');
    if (!chart) throw new Error("no chart");
    expect(chart.querySelectorAll("circle")).toHaveLength(4);
    const segments = chartSegments(chart);
    // One line over the two fiscal years and one over the two LTM periods; none across the change of kind.
    expect(segments).toHaveLength(2);
    const [first, second] = segments;
    expect(first).toHaveLength(2);
    expect(second).toHaveLength(2);
    expect(first?.at(-1) ?? Infinity).toBeLessThan(second?.[0] ?? -Infinity);
  });

  it("one kind keeps one line", () => {
    const data = series();
    const { container } = render(
      <TrendView data={data} rows={rowsFor(data).rows} depth="compact" />,
    );
    const [chart] = container.querySelectorAll('svg[role="img"]');
    if (!chart) throw new Error("no chart");
    const segments = chartSegments(chart);
    expect(segments).toHaveLength(1);
    expect(segments[0]).toHaveLength(3);
  });
});

describe("H2: one trace button per figure card, named by its state and described by the figure's title", () => {
  // The titles are the cards' own (layoutModel.ts:6, :10) and the figure's (plan 3.4).
  it("the scatter card holds one for the scatter; detailed also one for the parallel figure", () => {
    const data = scatterData();
    const { rerender } = render(
      <ScatterView data={data} rows={rowsFor(data).rows} depth="compact" />,
    );
    expect(traceButtons().map((item) => item.title)).toEqual(["Scatter against DM"]);
    rerender(<ScatterView data={data} rows={rowsFor(data).rows} depth="detailed" />);
    expect(traceButtons().map((item) => item.title)).toEqual([
      "Scatter against DM",
      "Measures side by side",
    ]);
    for (const { button } of traceButtons()) {
      // Every plotted issuer's figure and its market figure: at least one reference per issuer.
      expect(button).toHaveAccessibleName("Sources · 10 references");
      expect(button).toHaveAttribute("data-trace-state", "source");
    }
  });

  it("the trend card holds one, with a reference per plotted figure", () => {
    const data = build(
      ["a"],
      [
        fact("a", NET, "5.00", "x", "FY2022", null),
        fact("a", NET, "4.50", "x", "FY2023", null),
        fact("a", NET, "4.00", "x"),
      ],
    );
    render(<TrendView data={data} rows={rowsFor(data).rows} depth="compact" />);
    const [only, ...rest] = traceButtons();
    expect(rest).toHaveLength(0);
    expect(only?.title).toBe("Trend");
    expect(only?.button).toHaveAccessibleName("Sources · 3 references");
  });

  it("pressing it opens the trace drawer", async () => {
    const data = build(
      ["a"],
      [fact("a", NET, "5.00", "x", "FY2022", null), fact("a", NET, "4.00", "x")],
    );
    render(<TrendView data={data} rows={rowsFor(data).rows} depth="compact" />);
    const [only] = traceButtons();
    if (!only) throw new Error("no trace button");
    fireEvent.click(only.button);
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });
});

describe("H3: figureTrace cites what a figure plots, nothing more, nothing invented", () => {
  const written = fact("p1", NET, "3.20", "x"); // output "o", sha "c" x 64, line 1 (replyFixture.ts:21-22)
  const gap = {
    ...fact("p2", NET, "–", "x", "FY2023"),
    gap: true,
    at: null,
    reason: "not disclosed",
  };
  const dm = instrument("p1", 1, { dm: { text: "100", unit: "bps" } });

  it("cites a written figure with its file, quote and hash as written", () => {
    const trace = figureTrace("Scatter against DM", [written], []);
    expect(trace.citations).toEqual([
      {
        label: expect.stringMatching(/p1.*FY2024|FY2024.*p1/) as string,
        file: "o",
        pages: null,
        quote: "3.20",
        reason: null,
        sha256: SHA,
      },
    ]);
    expect(JSON.stringify([trace.title, trace.heading])).toContain("Scatter against DM");
    expect(trace.evidenceItem).toBe("");
    expect(trace.sourceLinks ?? []).toEqual([]);
  });

  it("a gap cites its stated reason, and no figure", () => {
    const trace = figureTrace("Trend", [gap], []);
    expect(trace.citations).toHaveLength(1);
    expect(trace.citations?.[0]).toMatchObject({ file: "o", reason: "not disclosed", sha256: SHA });
    expect(trace.citations?.[0]?.label).toMatch(/p2/);
    expect(trace.citations?.[0]?.label).toContain("FY2023");
  });

  // Re-keyed at C5b (phase-c-plan.md 3.4: "the trace's file reads 'RV book' and its reason 'RV book read <time>'").
  it("a market point cites the instrument, the value as written, and the RV book with no hash", () => {
    const trace = figureTrace("Scatter against DM", [], [dm], { readAt: "12:00 UTC" });
    expect(trace.citations).toHaveLength(1);
    const [citation] = trace.citations ?? [];
    expect(citation).toMatchObject({
      file: "RV book",
      pages: null,
      quote: "100",
      sha256: null,
      reason: "RV book read 12:00 UTC",
    });
    expect(citation?.label).toContain("p1 1");
  });

  it("with no read time given the reason still names the RV book's read, and the file is never 'market data'", () => {
    const [citation] = figureTrace("Scatter against DM", [], [dm]).citations ?? [];
    expect(citation?.file).toBe("RV book");
    expect(citation?.reason).toMatch(/^RV book read/);
  });

  it("one citation per figure and per market point, in the order given", () => {
    const trace = figureTrace("Scatter against DM", [written, gap], [dm]);
    expect(trace.citations).toHaveLength(3);
    expect(trace.citations?.map((item) => item.file)).toEqual(["o", "o", "RV book"]);
  });

  it("with nothing plotted it cites nothing (missing stays missing)", () => {
    expect(figureTrace("Trend", [], []).citations).toEqual([]);
  });
});
