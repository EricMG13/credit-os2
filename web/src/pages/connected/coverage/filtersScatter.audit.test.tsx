// S12.1 (E-CV-01, E-CV-09, E-CV-12): targets from SPEC-targets.md CV-020, CV-019, CV-048.
import { cleanup, render, screen } from "@testing-library/react";
import { FilterChips } from "./FilterChips";
import { ScatterView } from "./ScatterView";
import { BUCKETS, groupOf, NO_FILTERS, rowsOf, type Filters, type Reply } from "./model";
import { build, fact, instrument, NET } from "./replyFixture";

afterEach(cleanup);

const rowsOfData = (data: Reply) => {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("no period group");
  return rowsOf(data, group);
};
const keys = ["k1", "k2", "k3"];
const dataWith = (count: number): Reply =>
  build(
    keys,
    keys.map((key, at) => fact(key, NET, String(at + 2), "x")),
    {
      instruments: keys
        .slice(0, count)
        .map((key, at) => instrument(key, 1, { dm: { text: String(150 + at * 50), unit: "bps" } })),
    },
  );
const OPTIONS = { ratings: BUCKETS, pathways: [] };
const drawChips = (filters: Filters) => {
  const data = dataWith(3);
  render(
    <FilterChips
      data={data}
      rows={rowsOfData(data)}
      filters={filters}
      onChange={() => undefined}
      options={OPTIONS}
    />,
  );
};

describe("E-CV-01: no spread offered while the RV book supplies none", () => {
  it("the scatter Up select does not offer 3Y spread", () => {
    const data = dataWith(3);
    render(<ScatterView data={data} rows={rowsOfData(data)} />);
    const labels = [...screen.getByLabelText("Up").querySelectorAll("option")].map(
      (node) => node.textContent,
    );
    expect(labels).toEqual(["3Y DM", "3Y yield"]);
  });

  it("the filter row draws no 3Y spread chip", () => {
    drawChips(NO_FILTERS);
    expect(screen.queryByRole("button", { name: /^3Y spread/ })).toBeNull();
    expect(screen.getByRole("button", { name: "3Y DM" })).toBeTruthy();
  });

  it("a saved screen holding a spread range still shows the chip with the note", () => {
    drawChips({ ...NO_FILTERS, ranges: { spread: { min: "100", max: "200" } } });
    expect(screen.getByRole("button", { name: /^3Y spread: 100 to 200/ })).toBeTruthy();
    expect(screen.getByText("The RV book has no spread; use 3Y DM.")).toBeTruthy();
  });
});

describe("E-CV-09: a non-number bound is not written into the chip", () => {
  it("reads 'not a number', not the typed text", () => {
    drawChips({ ...NO_FILTERS, ranges: { dm: { min: "abc", max: "" } } });
    const chip = screen.getByRole("button", { name: /^3Y DM:/ });
    expect(chip.getAttribute("aria-label") ?? chip.textContent).toContain("3Y DM: not a number");
    expect(chip.getAttribute("aria-label") ?? chip.textContent).not.toContain("abc");
  });
});

describe("E-CV-12: the Fitted line checkbox needs three plotted points", () => {
  it.each([0, 1, 2])("is absent with %i points", (count) => {
    const data = dataWith(count);
    render(<ScatterView data={data} rows={rowsOfData(data)} />);
    expect(screen.queryByRole("checkbox", { name: "Fitted line" })).toBeNull();
  });

  it("is present with three points", () => {
    const data = dataWith(3);
    render(<ScatterView data={data} rows={rowsOfData(data)} />);
    expect(screen.getByRole("checkbox", { name: "Fitted line" })).toBeTruthy();
  });
});
