import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { FilterChips } from "./FilterChips";
import { filterRows, groupOf, NO_FILTERS, REPORT_STATES, rowsOf, type Filters } from "./model";
import { build, fact, NET } from "./replyFixture";

afterEach(cleanup);

// S16 (D194): the Report state words are the Library's: Delivered, Partial, Unverified, Test preview.
const data = build(["a", "b"], [fact("a", NET, "6.53", "x"), fact("b", NET, "4.1", "x")]);
const first = data.issuers[0];
const second = data.issuers[1];
if (!first?.runs[0] || !second?.runs[0]) throw new Error("fixture has no runs");
first.runs[0].state = "Delivered";
second.runs[0].state = "Unverified";

it("the Report state chip lists Unverified after Partial, before Test preview", () => {
  expect(REPORT_STATES).toEqual(["Delivered", "Partial", "Unverified", "Test preview"]);
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("no group");
  const rows = rowsOf(data, group);
  function Harness() {
    const [filters, setFilters] = useState<Filters>(NO_FILTERS);
    return (
      <FilterChips
        data={data}
        rows={rows}
        filters={filters}
        onChange={setFilters}
        options={{ ratings: [], pathways: [] }}
      />
    );
  }
  render(<Harness />);
  const chip = screen.getByRole("button", { name: "Report state" });
  act(() => {
    chip.focus();
  });
  fireEvent.click(chip);
  expect(
    within(screen.getByRole("dialog")).getByRole("button", { name: "Unverified" }),
  ).toBeTruthy();
});

it("Delivered excludes an unverified issuer and Unverified keeps only it", () => {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("no group");
  const rows = rowsOf(data, group);
  const keys = (states: string[]) =>
    filterRows(data, rows, { ...NO_FILTERS, states }).map(({ issuer }) => issuer.key);
  expect(keys(["Delivered"])).toEqual(["a"]);
  expect(keys(["Unverified"])).toEqual(["b"]);
});
