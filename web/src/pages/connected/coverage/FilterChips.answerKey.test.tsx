// S6 Phase B, key K3 (B3): the filter chips that replace the filter rail. Written by hand from
// phase-b-s2-plan.md section 3.7 and section 6 K3, with M5 (a chip is drawn when there are options
// OR that kind filters). The implementer does not edit, rename, skip or weaken it. The popover is
// driven the way a keyboard user reaches it: the chip is focused, then pressed. Re-keyed at T4b / L-S4b1
// (K3-1, K3-2 and the M5 Sector case use R16's run-sector 'Sector' chip, S6-Q18).
// S6-C5b (phase-c-plan.md 3.7, 6.2): K3-1, K3-2 and M5 re-keyed for the Sector chip's three groups (L1, L2,
// Run sector; the chip is offered when the group has an L1 value, not when `options.sectors` has one);
// new K3-L (the L1/L2 groups and the two saved lists) and K3-S (the "3Y spread" range, C-S4-T5b-L3).
// ASSUMED, not in the plan: the groups are `role="group"` named "L1", "L2" and "Run sector", and FilterChips
// derives the L1/L2 values from `data` and `rows` with `sectorOf` (3.7: "over the group's rows"), so
// `options` gains nothing this key passes.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { FilterChips } from "./FilterChips";
import { BUCKETS, groupOf, NO_FILTERS, rowsOf, type Filters, type Reply } from "./model";
import { filtersOf, recordOf, type ScreenRecord } from "./screens";
import { build, CASH, fact, NET, sectorEntry, UNDRAWN } from "./replyFixture";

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
  pathways: [{ id: "p", title: "Full credit assessment" }],
};
const NO_OPTIONS: Options = { ratings: BUCKETS, pathways: [] };
const one = () => build(["a"], [fact("a", NET, "6.53", "x")]);
// The desk never read: sectorOf is "not known" for every issuer, so the group offers no L1 or L2 (3.3).
const unknown = () => build(["a"], [fact("a", NET, "6.53", "x")], { rv: { readAt: null } });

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
  it("draws the twelve chips in a Filters group, no navigation, no rail, no removal", () => {
    const { container } = draw(one(), OPTIONS);
    const group = screen.getByRole("group", { name: "Filters" });
    const names = [
      "Rating",
      "Sector",
      "Tenor bucket",
      "3Y DM",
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

  it("re-keyed (C9): the Sector chip is offered by the group's L1 values, with no run-sector option", () => {
    draw(one(), NO_OPTIONS);
    // `one()` holds replyFixture's default sector entry (Communications / Telecommunications) for issuer a.
    expect(chips().map((chip) => chip.textContent)).toEqual([
      "Rating",
      "Sector",
      "Tenor bucket",
      "3Y DM",
      "3Y yield",
      "Net leverage",
      "Interest cover",
      "Liquidity",
      "Trend",
      "Report state",
      "News",
    ]);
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
  it("(pin: passes today) no sector to offer (desk not known) and no pathway option: the other ten, in order", () => {
    draw(unknown(), NO_OPTIONS);
    expect(chips().map((chip) => chip.textContent)).toEqual([
      "Rating",
      "Tenor bucket",
      "3Y DM",
      "3Y yield",
      "Net leverage",
      "Interest cover",
      "Liquidity",
      "Trend",
      "Report state",
      "News",
    ]);
  });

  it("(pin: passes today) M5: no sector to offer but a run-sector filter in force draws Sector: Aerospace with its removal", () => {
    const { seen } = draw(unknown(), NO_OPTIONS, { ...NO_FILTERS, sectors: ["Aerospace"] });
    const sector = screen.getByRole("button", { name: "Sector: Aerospace" });
    expect(sector).toHaveAttribute("aria-haspopup", "dialog");
    expect(chips()).toHaveLength(11);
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
    expect(names).toHaveLength(12);
    for (const name of names) {
      const { chip, dialog } = await open(name);
      expect(dialog.textContent).not.toMatch(NEVER);
      expect(dialog.textContent).not.toMatch(TEMPERATURE_WORD);
      await close(dialog, chip);
    }
  });
});

// ---------------------------------------------------------------------------------------------
// K3-L (S6-C5b; phase-c-plan.md 3.7, C9): the Sector chip's L1/L2 groups and the two saved lists.
// ---------------------------------------------------------------------------------------------
describe("K3-L: the Sector chip's groups", () => {
  // a: Communications / Telecommunications; b: Communications / Media; c: Energy / Oil;
  // d: Unclassified (no L2: "Unclassified is offered under L1 and not under L2").
  const grouped = () =>
    build(["a", "b", "c", "d"], [fact("a", NET, "6.53", "x")], {
      rv: {
        sectors: {
          a: sectorEntry(),
          b: sectorEntry({ l2: "Media" }),
          c: sectorEntry({ l1: "Energy", l2: "Oil" }),
          d: sectorEntry({ l1: "Unclassified", l2: null, source: "none" }),
        },
      },
    });
  const togglesOf = (group: string) =>
    within(within(screen.getByRole("dialog")).getByRole("group", { name: group }))
      .getAllByRole("button")
      .map((button) => button.textContent)
      .sort();

  it("with no run-sector filter the editor holds two groups, L1 and L2, and no Run sector group", async () => {
    draw(grouped(), OPTIONS);
    const { dialog } = await open("Sector");
    expect(within(dialog).getByRole("group", { name: "L1" })).toBeTruthy();
    expect(within(dialog).getByRole("group", { name: "L2" })).toBeTruthy();
    expect(within(dialog).queryByRole("group", { name: "Run sector" })).toBeNull();
    // OPTIONS.sectors holds "Aerospace": the run sector is offered only while it filters.
    expect(dialog.textContent).not.toContain("Aerospace");
  });

  it("L1 offers each distinct L1, Unclassified among them; L2 offers each distinct non-null L2, never Unclassified", async () => {
    draw(grouped(), OPTIONS);
    await open("Sector");
    expect(togglesOf("L1")).toEqual(["Communications", "Energy", "Unclassified"]);
    expect(togglesOf("L2")).toEqual(["Media", "Oil", "Telecommunications"]);
  });

  it("pressing an L1 and an L2 sets sectorL1 and sectorL2, names the chip, and pressing again removes it", async () => {
    const { seen } = draw(grouped(), OPTIONS);
    await open("Sector");
    const l1 = within(within(screen.getByRole("dialog")).getByRole("group", { name: "L1" }));
    const l2 = within(within(screen.getByRole("dialog")).getByRole("group", { name: "L2" }));
    fireEvent.click(l1.getByRole("button", { name: "Communications" }));
    expect(seen.filters.sectorL1).toEqual(["Communications"]);
    expect(seen.filters.sectorL2).toEqual([]);
    expect(seen.filters.sectors).toEqual([]);
    fireEvent.click(l2.getByRole("button", { name: "Media" }));
    expect(seen.filters.sectorL2).toEqual(["Media"]);
    fireEvent.click(l1.getByRole("button", { name: "Unclassified" }));
    expect(seen.filters.sectorL1).toEqual(["Communications", "Unclassified"]);
    fireEvent.click(l1.getByRole("button", { name: "Communications" }));
    expect(seen.filters.sectorL1).toEqual(["Unclassified"]);
  });

  it("a saved run-sector filter is shown in a Run sector group, pressed, and removable there", async () => {
    const { seen } = draw(grouped(), OPTIONS, { ...NO_FILTERS, sectors: ["Aerospace"] });
    expect(screen.getByRole("button", { name: "Sector: Aerospace" })).toBeTruthy();
    await open("Sector: Aerospace");
    const run = within(
      within(screen.getByRole("dialog")).getByRole("group", { name: "Run sector" }),
    );
    expect(run.getByRole("button", { name: "Aerospace" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(run.getByRole("button", { name: "Aerospace" }));
    expect(seen.filters.sectors).toEqual([]);
  });

  it("the chip's removal resets all three lists, and only them", () => {
    const start: Filters = {
      ...NO_FILTERS,
      sectors: ["Aerospace"],
      sectorL1: ["Communications"],
      sectorL2: ["Media"],
      tenors: ["3 to 5 years"],
    };
    const { seen } = draw(grouped(), OPTIONS, start);
    const chip = screen.getByRole("button", { name: /^Sector: / });
    for (const value of ["Aerospace", "Communications", "Media"]) {
      expect(chip.getAttribute("aria-label") ?? chip.textContent).toContain(value);
    }
    fireEvent.click(screen.getByRole("button", { name: "Remove filter Sector" }));
    expect(seen.filters).toEqual({ ...NO_FILTERS, tenors: ["3 to 5 years"] });
  });

  it("no hidden filter: a saved L1 the group no longer holds still has its chip and removal", () => {
    const { seen } = draw(unknown(), NO_OPTIONS, { ...NO_FILTERS, sectorL1: ["Energy"] });
    expect(screen.getByRole("button", { name: /^Sector: .*Energy/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove filter Sector" }));
    expect(seen.filters).toEqual(NO_FILTERS);
  });
});

describe("K3-L: the saved record (H2 trap 2, the page's side)", () => {
  const view = (filters: Filters) => ({
    view: "grid" as const,
    periodGroup: null,
    columns: ["issuer"],
    sort: null,
    filters,
  });

  it("NO_FILTERS holds both lists, empty (fails first only without model.ts's keys)", () => {
    expect(NO_FILTERS.sectorL1).toEqual([]);
    expect(NO_FILTERS.sectorL2).toEqual([]);
  });

  it("recordOf always writes filters.sectorL1 and filters.sectorL2, empty when unset", () => {
    expect(recordOf("x", view(NO_FILTERS)).filters).toMatchObject({ sectorL1: [], sectorL2: [] });
    const set = recordOf(
      "x",
      view({ ...NO_FILTERS, sectorL1: ["Energy"], sectorL2: ["Media", "Oil"] }),
    );
    expect(set.filters.sectorL1).toEqual(["Energy"]);
    expect(set.filters.sectorL2).toEqual(["Media", "Oil"]);
    expect(set.filters.sector).toEqual([]);
  });

  it("filtersOf reads a record that has neither key as two empty lists, and does not throw", () => {
    const old = {
      id: "1",
      owner: "u",
      name: "old",
      // Hand-written pre-change record: no sectorL1 or sectorL2 key.
      filters: {
        rating: null,
        sector: [],
        tenor: ["3 to 5 years"],
        ranges: {},
        trend: null,
        pathway: [],
        state: [],
        news7d: false,
      },
    } as unknown as ScreenRecord;
    const read = filtersOf(old, "");
    expect(read.sectorL1).toEqual([]);
    expect(read.sectorL2).toEqual([]);
    expect(read.tenors).toEqual(["3 to 5 years"]);
  });

  it("filtersOf reads the two lists back when the record has them", () => {
    const record = {
      id: "1",
      owner: "u",
      ...recordOf("new", view({ ...NO_FILTERS, sectorL1: ["Energy"], sectorL2: ["Oil"] })),
    };
    const read = filtersOf(record, "q");
    expect(read.sectorL1).toEqual(["Energy"]);
    expect(read.sectorL2).toEqual(["Oil"]);
  });
});

// ---------------------------------------------------------------------------------------------
// K3-S (S6-C5b; C-S4-T5b-L3, phase-c-plan.md 3.7, C9a): the RV book writes no spread, so the range
// is disabled with a fixed text. Items (1), (2), (3) fail first; (3b) and (4) are pins that pass today.
// ---------------------------------------------------------------------------------------------
describe("K3-S: the '3Y spread' range", () => {
  const TEXT = "The RV book has no spread; use 3Y DM.";
  /** Where the fixed text is: in the element's words or in a title, aria-label or aria-description. */
  const carries = (root: Element) =>
    (root.textContent || "").includes(TEXT) ||
    [root, ...root.querySelectorAll("*")].some((node) =>
      ["title", "aria-label", "aria-description"].some((name) =>
        (node.getAttribute(name) ?? "").includes(TEXT),
      ),
    );

  const SAVED: Filters = { ...NO_FILTERS, ranges: { spread: { min: "100", max: "200" } } };

  it("(0) E-CV-01: with no saved range the RV book supplies no spread, so no chip is drawn", () => {
    draw(one(), OPTIONS);
    expect(screen.queryByRole("button", { name: /^3Y spread/ })).toBeNull();
  });

  it("(1) a saved range's chip is in the row and its editor's two bound inputs are disabled", async () => {
    draw(one(), OPTIONS, SAVED);
    const { dialog } = await open(/^3Y spread/);
    const box = within(dialog);
    expect(box.getByLabelText(/^3Y spread.* minimum$/)).toBeDisabled();
    expect(box.getByLabelText(/^3Y spread.* maximum$/)).toBeDisabled();
  });

  it("(2) the editor holds exactly the fixed text, once", async () => {
    draw(one(), OPTIONS, SAVED);
    const { dialog } = await open(/^3Y spread/);
    expect(within(dialog).getAllByText(TEXT)).toHaveLength(1);
  });

  describe("(3) a saved spread range", () => {
    const saved: Filters = { ...NO_FILTERS, ranges: { spread: { min: "100", max: "200" } } };

    it("is drawn as set, with its summary, and carries the fixed text", () => {
      draw(one(), OPTIONS, saved);
      const chip = screen.getByRole("button", { name: /^3Y spread:/ });
      expect(chip.getAttribute("aria-label") ?? chip.textContent).toContain("100 to 200");
      expect(carries(chip.parentElement as Element)).toBe(true);
    });

    it("with no saved range the fixed text is in no chip wrapper (E-CV-01: no chip at all)", () => {
      draw(one(), OPTIONS);
      const group = screen.getByRole("group", { name: "Filters" });
      for (const wrapper of Array.from(group.children)) {
        expect(carries(wrapper)).toBe(false);
      }
    });

    it("(pin: passes today) its reset removes the range and calls onChange without it", () => {
      const { seen } = draw(one(), OPTIONS, saved);
      fireEvent.click(screen.getByRole("button", { name: "Remove filter 3Y spread" }));
      expect(seen.filters.ranges).toEqual({});
      expect(seen.filters).toEqual(NO_FILTERS);
    });
  });

  it("(4) (pin: passes today) the 3Y DM and 3Y yield editors are not disabled and do not hold the text", async () => {
    for (const name of ["3Y DM", "3Y yield"]) {
      draw(one(), OPTIONS);
      const { chip, dialog } = await open(name);
      const box = within(dialog);
      expect(box.getByLabelText(new RegExp(`^${name}.* minimum$`))).not.toBeDisabled();
      expect(box.getByLabelText(new RegExp(`^${name}.* maximum$`))).not.toBeDisabled();
      expect(dialog.textContent).not.toContain(TEXT);
      await close(dialog, chip);
      cleanup();
    }
  });
});
