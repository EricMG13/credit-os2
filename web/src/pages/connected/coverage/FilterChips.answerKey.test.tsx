// S6 Phase B, key K3 (B3): the filter chips that replace the filter rail. Written by hand from
// phase-b-s2-plan.md section 3.7 and section 6 K3, with M5 (a chip is drawn when there are options
// OR that kind filters). The implementer does not edit, rename, skip or weaken it. The popover is
// driven the way a keyboard user reaches it: the chip is focused, then pressed. Re-keyed at T4b / L-S4b1
// (K3-1, K3-2 and the M5 Sector case use R16's run-sector 'Sector' chip, S6-Q18).
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { FilterChips } from "./FilterChips";
import { BUCKETS, groupOf, NO_FILTERS, rowsOf, type Filters, type Reply } from "./model";
import { build, CASH, fact, NET, UNDRAWN } from "./replyFixture";

afterEach(cleanup);

const NEVER = /\b(score|weight|cheap|rich|attractive|improving|deteriorating|recommendation)s?\b/i;
const TEMPERATURE_WORD = /\b(warm|hot)\b/i;

type Options = Parameters<typeof FilterChips>[0]["options"];

/** State outside the component, so a test reads the filters the page would hold. */
function draw(data: Reply, options: Options, start: Filters = NO_FILTERS) {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("the fixture holds no period group");
  const rows = rowsOf(data, group);
  const seen: { filters: Filters } = { filters: start };
  function Harness() {
    const [filters, setFilters] = useState<Filters>(start);
    seen.filters = filters;
    return (
      <FilterChips
        data={data}
        rows={rows}
        filters={filters}
        onChange={setFilters}
        options={options}
      />
    );
  }
  const view = render(<Harness />);
  return { ...view, seen };
}

const OPTIONS: Options = {
  ratings: BUCKETS,
  sectors: ["Aerospace"],
  pathways: [{ id: "p", title: "Full credit assessment" }],
};
const NO_OPTIONS: Options = { ratings: BUCKETS, sectors: [], pathways: [] };
const one = () => build(["a"], [fact("a", NET, "6.53", "x")]);

const tick = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 50));
  });

const chips = () =>
  within(screen.getByRole("group", { name: "Filters" }))
    .getAllByRole("button")
    .filter((button) => button.getAttribute("aria-haspopup") === "dialog");

const removals = () => screen.queryAllByRole("button", { name: /^Remove filter/ });

/** Focus the chip, then press it: what a keyboard user does. */
async function open(name: string | RegExp) {
  const chip = screen.getByRole("button", { name });
  act(() => {
    chip.focus();
  });
  fireEvent.click(chip);
  return { chip, dialog: await screen.findByRole("dialog") };
}

async function close(dialog: HTMLElement, chip: HTMLElement) {
  fireEvent.keyDown(dialog, { key: "Escape" });
  await tick();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(document.activeElement).toBe(chip);
}

describe("K3-1: one chip per kind, in order", () => {
  it("draws the thirteen chips in a Filters group, no navigation, no rail, no removal", () => {
    const { container } = draw(one(), OPTIONS);
    const group = screen.getByRole("group", { name: "Filters" });
    const names = [
      "Rating",
      "Sector",
      "Tenor bucket",
      "3Y DM",
      "3Y spread",
      "3Y yield",
      "Net leverage",
      "Interest cover",
      "Liquidity",
      "Trend",
      "Pathway",
      "Report state",
      "News",
    ];
    const found = chips();
    expect(found).toHaveLength(names.length);
    names.forEach((name, at) => {
      expect(found[at]).toHaveAccessibleName(name);
    });
    expect(group.contains(found[0] ?? null)).toBe(true);
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(container.querySelector(".cs-cov-rail")).toBeNull();
    expect(removals()).toHaveLength(0);
  });

  it("every chip is closed and announces a dialog popup", () => {
    draw(one(), OPTIONS);
    for (const chip of chips()) {
      expect(chip).toHaveAttribute("aria-haspopup", "dialog");
      expect(chip).toHaveAttribute("aria-expanded", "false");
    }
  });
});

describe("K3-2 and M5: Sector and Pathway are drawn when they have options or filter", () => {
  it("no sector and no pathway option: the other eleven, in order", () => {
    draw(one(), NO_OPTIONS);
    expect(chips().map((chip) => chip.textContent)).toEqual([
      "Rating",
      "Tenor bucket",
      "3Y DM",
      "3Y spread",
      "3Y yield",
      "Net leverage",
      "Interest cover",
      "Liquidity",
      "Trend",
      "Report state",
      "News",
    ]);
  });

  it("M5: no sector option but a sector filter in force draws Sector: Aerospace with its removal", () => {
    const { seen } = draw(one(), NO_OPTIONS, { ...NO_FILTERS, sectors: ["Aerospace"] });
    const sector = screen.getByRole("button", { name: "Sector: Aerospace" });
    expect(sector).toHaveAttribute("aria-haspopup", "dialog");
    expect(chips()).toHaveLength(12);
    expect(chips()[1]).toBe(sector);
    expect(removals().map((button) => button.getAttribute("aria-label"))).toEqual([
      "Remove filter Sector",
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Remove filter Sector" }));
    expect(seen.filters).toEqual(NO_FILTERS);
    expect(screen.queryByRole("button", { name: /^Sector/ })).toBeNull();
  });

  it("M5: no pathway option but a pathway filter in force draws the Pathway chip with its removal", () => {
    draw(one(), NO_OPTIONS, { ...NO_FILTERS, pathways: ["p"] });
    expect(screen.getByRole("button", { name: /^Pathway:/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Remove filter Pathway" })).toBeTruthy();
  });
});

describe("K3-3: a range editor keeps R16's controls and words", () => {
  it("Net leverage: two named inputs, the no-figure sentence, and 'not a number' on a bad bound", async () => {
    const { seen } = draw(one(), OPTIONS);
    const { dialog } = await open("Net leverage");
    expect(dialog).toHaveAccessibleName("Net leverage");
    const box = within(dialog);
    expect(box.getByLabelText("Net leverage (x) minimum")).toBeTruthy();
    expect(box.getByLabelText("Net leverage (x) maximum")).toBeTruthy();
    expect(dialog.textContent).toContain("An issuer with no figure is not in a range.");
    expect(box.queryByRole("alert")).toBeNull();
    fireEvent.change(box.getByLabelText("Net leverage (x) maximum"), { target: { value: "5x" } });
    expect(box.getByRole("alert")).toHaveTextContent("not a number");
    expect(seen.filters.ranges[NET]?.max).toBe("5x");
  });
});

describe("K3-4: Liquidity keeps its unit (R16-10)", () => {
  // Coverage.panel.test.tsx:501-509: a 600 US$m, b 600 JPYm, c 500 US$m, undrawn 0 in the same unit.
  const liquid = (issuer: string, cash: string, unit: string) => [
    fact(issuer, CASH, cash, unit),
    fact(issuer, UNDRAWN, "0", unit),
  ];
  const data = () =>
    build(
      ["a", "b", "c"],
      [...liquid("a", "600", "US$m"), ...liquid("b", "600", "JPYm"), ...liquid("c", "500", "US$m")],
    );

  it("types a minimum, the unit is recorded, the chip says it, and Remove resets that kind only", async () => {
    const { seen } = draw(data(), OPTIONS);
    const { chip, dialog } = await open("Liquidity");
    expect(dialog).toHaveAccessibleName("Liquidity");
    // Coverage.panel.test.tsx:510
    const input = within(dialog).getByLabelText(
      "Liquidity: cash + undrawn, computed (US$m) minimum",
    );
    fireEvent.change(input, { target: { value: "500" } });
    expect(seen.filters.ranges.liquidity).toEqual({ min: "500", max: "", unit: "US$m" });
    await close(dialog, chip);
    const named = screen.getByRole("button", { name: /^Liquidity:/ });
    expect(named.textContent).toContain("500");
    expect(named).toHaveAttribute("aria-haspopup", "dialog");
    fireEvent.click(screen.getByRole("button", { name: "Remove filter Liquidity" }));
    expect(seen.filters.ranges.liquidity).toBeUndefined();
    expect(seen.filters).toEqual(NO_FILTERS);
    expect(removals()).toHaveLength(0);
  });
});

describe("K3-5: Rating", () => {
  it("offers the basis and the five buckets; choosing BB names the chip", async () => {
    const { seen } = draw(one(), OPTIONS);
    const { chip, dialog } = await open("Rating");
    const box = within(dialog);
    expect(box.getByRole("button", { name: /Rating basis/ })).toHaveTextContent("Composite");
    for (const name of ["BBB and above", "BB", "B", "CCC and below", "NR"]) {
      expect(box.getByRole("button", { name })).toBeTruthy();
    }
    fireEvent.click(box.getByRole("button", { name: "BB" }));
    expect(seen.filters.ratings).toEqual(["BB"]);
    await close(dialog, chip);
    expect(chips()[0]).toHaveAccessibleName("Rating: BB");
    expect(screen.getByRole("button", { name: "Remove filter Rating" })).toBeTruthy();
  });
});

describe("K3-6: a news failure is drawn (R16-29)", () => {
  it("the News editor holds a disabled checkbox and the reply's own words", async () => {
    draw({ ...one(), newsError: "news unavailable" }, OPTIONS);
    const { dialog } = await open("News");
    expect(
      within(dialog).getByRole("checkbox", { name: "Stories in the last 7 days" }),
    ).toBeDisabled();
    expect(dialog.textContent).toContain("news unavailable");
  });

  it("without a failure the checkbox is live and sets news7d", async () => {
    const { seen } = draw(one(), OPTIONS);
    const { dialog } = await open("News");
    const box = within(dialog).getByRole("checkbox", { name: "Stories in the last 7 days" });
    expect(box).not.toBeDisabled();
    fireEvent.click(box);
    expect(seen.filters.news7d).toBe(true);
  });
});

describe("K3-7: no hidden filter", () => {
  it("every filter in force has a chip that says so, and a removal, in chip order", () => {
    draw(one(), OPTIONS, {
      ...NO_FILTERS,
      states: ["Partial"],
      tenors: ["3 to 5 years"],
      news7d: true,
      trend: { field: NET, span: "YoY", word: "worse" },
    });
    const names = chips().map((chip) => chip.getAttribute("aria-label") ?? chip.textContent);
    expect(names.some((name) => /^Report state: Partial/.test(name))).toBe(true);
    expect(names.some((name) => /^Tenor bucket: 3 to 5 years/.test(name))).toBe(true);
    expect(names.some((name) => /^News: /.test(name))).toBe(true);
    expect(names.some((name) => /^Trend: /.test(name))).toBe(true);
    expect(removals().map((button) => button.getAttribute("aria-label"))).toEqual([
      "Remove filter Tenor bucket",
      "Remove filter Trend",
      "Remove filter Report state",
      "Remove filter News",
    ]);
  });

  it("a removal resets its own kind only", () => {
    const start: Filters = { ...NO_FILTERS, states: ["Partial"], tenors: ["3 to 5 years"] };
    const { seen } = draw(one(), OPTIONS, start);
    fireEvent.click(screen.getByRole("button", { name: "Remove filter Report state" }));
    expect(seen.filters).toEqual({ ...start, states: [] });
  });
});

describe("K3-8: no never-drawn word, with every editor opened in turn", () => {
  it("draws none in the chips or in any editor", async () => {
    const { container } = draw({ ...one(), newsError: "news unavailable" }, OPTIONS);
    expect(container.textContent).not.toMatch(NEVER);
    expect(container.textContent).not.toMatch(TEMPERATURE_WORD);
    const names = chips().map((chip) => chip.getAttribute("aria-label") ?? chip.textContent);
    expect(names).toHaveLength(13);
    for (const name of names) {
      const { chip, dialog } = await open(name);
      expect(dialog.textContent).not.toMatch(NEVER);
      expect(dialog.textContent).not.toMatch(TEMPERATURE_WORD);
      await close(dialog, chip);
    }
  });
});
