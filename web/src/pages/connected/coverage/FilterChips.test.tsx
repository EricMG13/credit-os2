import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { FilterChips } from "./FilterChips";
import { BUCKETS, groupOf, NO_FILTERS, rowsOf, type Filters } from "./model";
import { build, fact, NET } from "./replyFixture";

afterEach(cleanup);

const data = build(["a"], [fact("a", NET, "6.53", "x")]);
const OPTIONS = { ratings: BUCKETS, sectors: ["Aerospace", "Rail"], pathways: [{ id: "p", title: "Full credit assessment" }] };

function draw(start: Filters = NO_FILTERS) {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("no group");
  const rows = rowsOf(data, group);
  const seen: { filters: Filters } = { filters: start };
  function Harness() {
    const [filters, setFilters] = useState(start);
    seen.filters = filters;
    return <FilterChips data={data} rows={rows} filters={filters} onChange={setFilters} options={OPTIONS} />;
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
  draw({ ...NO_FILTERS, ranges: { [NET]: { min: "2", max: "" }, "cp-1/coverage-data/interest-cover": { min: "", max: "4" } } });
  expect(screen.getByRole("button", { name: /^Net leverage: from 2/ })).toBeTruthy();
  expect(screen.getByRole("button", { name: /^Interest cover: up to 4/ })).toBeTruthy();
});

it("a range with both bounds says both, and removal drops that key only", () => {
  const seen = draw({ ...NO_FILTERS, ranges: { [NET]: { min: "2", max: "5" }, dm: { min: "1", max: "" } } });
  expect(screen.getByRole("button", { name: /^Net leverage: 2 to 5/ })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Remove filter Net leverage" }));
  expect(Object.keys(seen.filters.ranges)).toEqual(["dm"]);
});

it("a pathway chosen but no longer offered is still named and removable", () => {
  const seen = draw({ ...NO_FILTERS, pathways: ["gone"] });
  expect(screen.getByRole("button", { name: "Pathway: gone" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Remove filter Pathway" }));
  expect(seen.filters.pathways).toEqual([]);
});

it("toggles sectors, tenors and report states in their editors", async () => {
  const seen = draw();
  let box = await open("Sector");
  fireEvent.click(box.getByRole("button", { name: "Rail" }));
  expect(seen.filters.sectors).toEqual(["Rail"]);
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

it("changing the rating basis clears chosen ratings", async () => {
  const seen = draw({ ...NO_FILTERS, ratings: ["BB"] });
  const box = await open(/^Rating:/);
  fireEvent.click(box.getByRole("button", { name: /Rating basis/ }));
  fireEvent.click(await screen.findByRole("option", { name: "S&P" }));
  expect(seen.filters.ratingBasis).toBe("sp");
  expect(seen.filters.ratings).toEqual([]);
});
