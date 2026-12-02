import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { ScatterView, shownTickLabels } from "./ScatterView";
import { groupOf, rowsOf, type Reply } from "./model";
import { build, fact, instrument, NET } from "./replyFixture";

afterEach(cleanup);

const SOURCES = /^Sources · \d+ (reference|gap|limitation|note)s?$/;
const keys = ["k1", "k2", "k3", "k4"];
const dataOf = (unitOfLast = "x"): Reply =>
  build(
    keys,
    keys.map((key, at) => fact(key, NET, String(at + 2), at === 3 ? unitOfLast : "x")),
    {
      instruments: keys.map((key, at) =>
        instrument(key, 1, { dm: { text: String(150 + at * 50), unit: "bps" } }),
      ),
    },
  );
const rowsOfData = (data: Reply) => {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("no period group");
  return rowsOf(data, group);
};

describe("ScatterView layout in a narrow side card", () => {
  it("one column by default; the hint column only when its container is 640 px or wider", () => {
    const data = dataOf();
    const { container } = render(<ScatterView data={data} rows={rowsOfData(data)} />);
    const plot = container.querySelector("svg[role=img]");
    const grid = plot?.closest(".grid");
    expect(grid?.className).toContain("grid-cols-1");
    expect(grid?.className).toContain("@[640px]:grid-cols-[minmax(0,1fr)_240px]");
    // The fixed 240 px column is never unconditional (it left the plot ~40 px in a 4-of-12 card).
    expect(grid?.className.split(/\s+/u)).not.toContain("grid-cols-[minmax(0,1fr)_240px]");
    expect(grid?.closest(".\\@container")).not.toBeNull();
  });
});

describe("ScatterView x tick labels", () => {
  const labels = ["0.50x", "1.00x", "1.50x", "2.00x", "2.50x"];
  it("draws the first, middle and last when the plot is narrow (206 px svg)", () => {
    expect(shownTickLabels(labels, 206 - 64 - 24)).toEqual([true, false, true, false, true]);
  });
  it("draws all five when the plot is wide", () => {
    expect(shownTickLabels(labels, 720 - 64 - 24)).toEqual([true, true, true, true, true]);
  });
  it("renders five x labels at the default width", () => {
    const data = dataOf();
    const { container } = render(<ScatterView data={data} rows={rowsOfData(data)} />);
    const xs = [...container.querySelectorAll("svg[role=img] text.cs-cov-tick")].filter(
      (node) => node.getAttribute("text-anchor") === "middle",
    );
    expect(xs).toHaveLength(5);
  });
});

describe("ScatterView at a measured narrow plot (B7 L-1)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    delete (HTMLElement.prototype as { clientWidth?: number }).clientWidth;
  });
  it("206 px wide: three x labels (first, middle, last) and all five gridlines", () => {
    class Watch {
      constructor(private readonly callback: () => void) {}
      observe() {
        this.callback();
      }
      disconnect() {}
    }
    vi.stubGlobal("ResizeObserver", Watch);
    Object.defineProperty(HTMLElement.prototype, "clientWidth", {
      configurable: true,
      get: () => 206,
    });
    const data = dataOf();
    const { container } = render(<ScatterView data={data} rows={rowsOfData(data)} />);
    const plot = container.querySelector("svg[role=img]");
    const labels = [...(plot?.querySelectorAll("text.cs-cov-tick") ?? [])].filter(
      (node) => node.getAttribute("text-anchor") === "middle",
    );
    expect(labels).toHaveLength(3);
    const vertical = [...(plot?.querySelectorAll("line.cs-cov-grid") ?? [])].filter(
      (node) => node.getAttribute("x1") === node.getAttribute("x2"),
    );
    expect(vertical).toHaveLength(5);
  });
});

describe("ScatterView depth and figures", () => {
  it("compact holds one trace button and no parallel figure", () => {
    const data = dataOf();
    render(<ScatterView data={data} rows={rowsOfData(data)} />);
    expect(screen.getAllByRole("button", { name: SOURCES })).toHaveLength(1);
    expect(screen.queryByRole("figure", { name: "Measures side by side" })).toBeNull();
  });

  it("detailed draws the parallel figure beside its own trace button", () => {
    const data = dataOf();
    render(<ScatterView data={data} rows={rowsOfData(data)} depth="detailed" />);
    const figure = screen.getByRole("figure", { name: "Measures side by side" });
    expect(
      within(figure).getByRole("img", { name: /^4 issuers across 2 measures: Net lev, 3Y DM/ }),
    ).toBeTruthy();
    expect(within(figure).getByRole("button", { name: "Sources · 8 references" })).toHaveAttribute(
      "aria-description",
      "Measures side by side",
    );
  });

  it("a figure in another unit is cited by neither figure nor trace", () => {
    const data = dataOf("%");
    render(<ScatterView data={data} rows={rowsOfData(data)} depth="detailed" />);
    // Three net-leverage figures plotted, plus four market points on the parallel axes.
    const buttons = screen.getAllByRole("button", { name: SOURCES });
    expect(buttons.map((button) => button.getAttribute("aria-label"))).toEqual([
      "Sources · 6 references",
      "Sources · 7 references",
    ]);
  });

  it("fewer than three issuers draw a table with its trace, not the figure", () => {
    const data = build(["a", "b"], [fact("a", NET, "4.00", "x"), fact("b", NET, "3.00", "x")], {
      instruments: [
        instrument("a", 1, { dm: { text: "100", unit: "bps" } }),
        instrument("b", 1, { dm: { text: "200", unit: "bps" } }),
      ],
    });
    render(<ScatterView data={data} rows={rowsOfData(data)} depth="detailed" />);
    expect(screen.queryByRole("img", { name: /issuers across/ })).toBeNull();
    expect(screen.getAllByRole("button", { name: SOURCES })).toHaveLength(2);
  });

  it("the fitted line stays labelled computed", () => {
    const five = ["a", "b", "c", "d", "e"];
    const data = build(
      five,
      five.map((key, at) => fact(key, NET, String(at + 1), "x")),
      {
        instruments: five.map((key, at) =>
          instrument(key, 1, { dm: { text: String([100, 300, 200, 400, 500][at]), unit: "bps" } }),
        ),
      },
    );
    render(<ScatterView data={data} rows={rowsOfData(data)} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Fitted line" }));
    expect(screen.getByText(/fitted line, computed/)).toBeTruthy();
  });
});

describe("the figure caption under a stale file (C3-Q6)", () => {
  const CAPTION = "RV book · last good read";
  const staleData = (stale: boolean) => ({
    ...dataOf(),
    market: { ...dataOf().market, stale } as NonNullable<Reply["market"]>,
  });

  it("is drawn once when the file is stale, with no mark beside a value", () => {
    const data = staleData(true);
    const { container } = render(<ScatterView data={data} rows={rowsOfData(data)} />);
    expect(screen.getAllByText(CAPTION)).toHaveLength(1);
    expect(container.querySelectorAll('[title="Last good read of the RV book"]')).toHaveLength(0);
  });

  it("is not drawn when the file is fresh", () => {
    const data = staleData(false);
    render(<ScatterView data={data} rows={rowsOfData(data)} />);
    expect(screen.queryByText(CAPTION)).toBeNull();
  });

  it("the parallel figure draws no caption when it draws no RV value", () => {
    // Yields but no DM: the scatter (measure: yield) has points; the parallel figure (two fact axes) draws no RV value.
    const GROSS = "cp-1/coverage-data/gross-leverage";
    const data = build(
      keys,
      keys.flatMap((key, at) => [
        fact(key, NET, String(at + 2), "x"),
        fact(key, GROSS, String(at + 3), "x"),
      ]),
      {
        rv: { stale: true },
        instruments: keys.map((key, at) =>
          instrument(key, 1, { yield: { text: `${String(5 + at)}%`, unit: "%" } }),
        ),
        extraFields: [
          {
            id: GROSS,
            module: "CP-1",
            group: "Coverage data",
            label: "gross leverage",
            kind: "number" as const,
            series: "period" as const,
          },
        ],
      },
    );
    render(<ScatterView data={data} rows={rowsOfData(data)} depth="detailed" />);
    expect(screen.getByRole("figure", { name: "Measures side by side" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Up"), { target: { value: "yield" } });
    expect(screen.getAllByText(CAPTION)).toHaveLength(1);
  });

  it("the detailed figure adds a second caption for the parallel-coordinates figure", () => {
    const data = staleData(true);
    render(<ScatterView data={data} rows={rowsOfData(data)} depth="detailed" />);
    expect(screen.getAllByText(CAPTION)).toHaveLength(2);
  });
});
