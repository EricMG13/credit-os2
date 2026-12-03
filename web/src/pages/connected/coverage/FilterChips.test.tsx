import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { FilterChips } from "./FilterChips";
import { BUCKETS, groupOf, NO_FILTERS, rowsOf, type Filters } from "./model";
import { build, fact, NET, REVENUE } from "./replyFixture";

afterEach(cleanup);

const data = build(["a"], [fact("a", NET, "6.53", "x")]);
const OPTIONS = {
  ratings: BUCKETS,
  pathways: [{ id: "p", title: "Full credit assessment" }],
};

function draw(start: Filters = NO_FILTERS) {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("no group");
  const rows = rowsOf(data, group);
  const seen: { filters: Filters } = { filters: start };
  function Harness() {
    const [filters, setFilters] = useState(start);
    seen.filters = filters;
    return (
      <FilterChips
        data={data}
        rows={rows}
        filters={filters}
        onChange={setFilters}
        options={OPTIONS}
      />
    );
  }
  render(<Harness />);
  return seen;
}

async function open(name: string | RegExp) {
  const chip = screen.getByRole("button", { name });
  act(() => {
    chip.focus();
  });
  fireEvent.click(chip);
  return within(await screen.findByRole("dialog"));
}

it("summarises a range by which bounds are set", () => {
  draw({
    ...NO_FILTERS,
    ranges: {
      [NET]: { min: "2", max: "" },
      "cp-1/coverage-data/interest-cover": { min: "", max: "4" },
    },
  });
  expect(screen.getByRole("button", { name: /^Net leverage: from 2/ })).toBeTruthy();
  expect(screen.getByRole("button", { name: /^Interest cover: up to 4/ })).toBeTruthy();
});

it("a range with both bounds says both, and removal drops that key only", () => {
  const seen = draw({
    ...NO_FILTERS,
    ranges: { [NET]: { min: "2", max: "5" }, dm: { min: "1", max: "" } },
  });
  expect(screen.getByRole("button", { name: /^Net leverage: 2 to 5/ })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Remove filter Net leverage" }));
  expect(Object.keys(seen.filters.ranges)).toEqual(["dm"]);
});

it("a pathway chosen but no longer offered is shown as not in this data, never by its id, and is removable", () => {
  const seen = draw({ ...NO_FILTERS, pathways: ["gone"] });
  expect(screen.getByRole("button", { name: "Pathway: not in this data" })).toBeTruthy();
  expect(screen.queryByText(/gone/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Remove filter Pathway" }));
  expect(seen.filters.pathways).toEqual([]);
});

it("S6-C9: the editor says a sector not known is in no L1 or L2 filter", async () => {
  draw();
  const box = await open("Sector");
  expect(
    box.getByText("An issuer whose sector is not known is in no L1 or L2 filter."),
  ).toBeTruthy();
});

it("S6-C9: a run sector in force is a removable Run sector toggle, and L1 toggles set sectorL1", async () => {
  const seen = draw({ ...NO_FILTERS, sectors: ["Rail"] });
  const box = await open(/^Sector:/);
  fireEvent.click(box.getByRole("button", { name: "Communications" }));
  expect(seen.filters.sectorL1).toEqual(["Communications"]);
  fireEvent.click(box.getByRole("button", { name: "Rail" }));
  expect(seen.filters.sectors).toEqual([]);
});

it("toggles tenors and report states in their editors", async () => {
  const seen = draw();
  let box = await open("Tenor bucket");
  fireEvent.click(box.getByRole("button", { name: "over 5 years" }));
  expect(seen.filters.tenors).toEqual(["over 5 years"]);
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 50));
  });
  box = await open("Report state");
  fireEvent.click(box.getByRole("button", { name: "Partial" }));
  expect(seen.filters.states).toEqual(["Partial"]);
});

it("the Trend editor picks a measure, a span and a word, and removal clears it", async () => {
  const seen = draw({ ...NO_FILTERS, trend: { field: NET, span: "YoY", word: "worse" } });
  const box = await open(/^Trend:/);
  fireEvent.click(box.getByRole("button", { name: "QoQ" }));
  expect(seen.filters.trend?.span).toBe("QoQ");
  fireEvent.click(box.getByRole("button", { name: "better" }));
  expect(seen.filters.trend?.word).toBe("better");
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 50));
  });
  fireEvent.click(screen.getByRole("button", { name: "Remove filter Trend" }));
  expect(seen.filters.trend).toBeNull();
});

it("B3-L3: choosing a Trend measure sets the field and keeps the default span and word", async () => {
  const seen = draw();
  const box = await open(/^Trend/);
  fireEvent.click(box.getByRole("button", { name: /Trend measure/ }));
  fireEvent.click(await screen.findByRole("option", { name: "net leverage" }));
  expect(seen.filters.trend).toEqual({ field: NET, span: "YoY", word: "worse" });
});

it("changing the rating basis clears chosen ratings", async () => {
  const seen = draw({ ...NO_FILTERS, ratings: ["BB"] });
  const box = await open(/^Rating:/);
  fireEvent.click(box.getByRole("button", { name: /Rating basis/ }));
  fireEvent.click(await screen.findByRole("option", { name: "S&P" }));
  expect(seen.filters.ratingBasis).toBe("sp");
  expect(seen.filters.ratings).toEqual([]);
});

it("S-L1: a range key outside the six kinds still has a chip named by its field, and removal drops only that key", () => {
  const seen = draw({
    ...NO_FILTERS,
    ranges: { [REVENUE]: { min: "1", max: "" }, dm: { min: "1", max: "" } },
  });
  expect(screen.getByRole("button", { name: /^revenue: from 1/ })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Remove filter revenue" }));
  expect(Object.keys(seen.filters.ranges)).toEqual(["dm"]);
});

it("S-L2: a rating filter on an agency basis names the basis; composite does not", () => {
  draw({ ...NO_FILTERS, ratings: ["BB"], ratingBasis: "moodys" });
  expect(screen.getByRole("button", { name: "Rating: BB (Moody's)" })).toBeTruthy();
  cleanup();
  draw({ ...NO_FILTERS, ratings: ["BB"] });
  expect(screen.getByRole("button", { name: "Rating: BB" })).toBeTruthy();
});

it("Q-L1a: a trend on a field this data lacks shows no raw id", () => {
  draw({ ...NO_FILTERS, trend: { field: "zz/unknown-field", span: "YoY", word: "worse" } });
  expect(screen.getByRole("button", { name: /^Trend: / }).textContent).not.toContain(
    "zz/unknown-field",
  );
});

it("Q-L1b: a saved trend field outside the numeric options is an option and shows as chosen", async () => {
  const text = {
    id: "cp-1/coverage-data/covenant-notes",
    module: "CP-1",
    group: "Coverage data",
    label: "covenant notes",
    kind: "text" as const,
    series: "period" as const,
  };
  const withText = build(["a"], [fact("a", NET, "6.53", "x")], { extraFields: [text] });
  const group = groupOf(withText.periodGroups, null);
  if (!group) throw new Error("no group");
  const filters: Filters = { ...NO_FILTERS, trend: { field: text.id, span: "YoY", word: "worse" } };
  render(
    <FilterChips
      data={withText}
      rows={rowsOf(withText, group)}
      filters={filters}
      onChange={() => undefined}
      options={OPTIONS}
    />,
  );
  const box = await open(/^Trend:/);
  expect(box.getByRole("button", { name: /Trend measure/ }).textContent).toContain(
    "covenant notes",
  );
});

it("Q-L2: a symbol unit sits against its figure; a word unit has a space", () => {
  draw({
    ...NO_FILTERS,
    ranges: {
      [NET]: { min: "2", max: "5" },
      [REVENUE]: { min: "5", max: "", unit: "%" },
      dm: { min: "1", max: "9" },
    },
  });
  expect(screen.getByRole("button", { name: "Net leverage: 2 to 5x" })).toBeTruthy();
  expect(screen.getByRole("button", { name: /^revenue: from 5%$/ })).toBeTruthy();
  expect(screen.getByRole("button", { name: "3Y DM: 1 to 9 bps" })).toBeTruthy();
});

it("S6-C9a: a saved spread range keeps its bounds read-only, described by the RV book note", async () => {
  draw({ ...NO_FILTERS, ranges: { spread: { min: "100", max: "200" } } });
  const note = "The RV book has no spread; use 3Y DM.";
  const dialog = await open(/^3Y spread/);
  const min = dialog.getByLabelText(/minimum/);
  const max = dialog.getByLabelText(/maximum/);
  expect(min).toHaveValue("100");
  expect(max).toHaveValue("200");
  expect(min).toBeDisabled();
  expect(max).toBeDisabled();
  expect(dialog.queryByText("An issuer with no figure is not in a range.")).toBeNull();
  expect(min).toHaveAccessibleDescription(expect.stringContaining(note));
  expect(max).toHaveAccessibleDescription(expect.stringContaining(note));
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  fireEvent.click(screen.getByRole("button", { name: "Remove filter 3Y spread" }));
  expect(screen.getByRole("group", { name: "Filters" }).textContent).not.toContain(note);
});
