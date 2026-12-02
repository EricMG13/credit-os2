// S6 Phase B, key K4 (B4b): the Coverage page as a bento terminal, in jsdom. Written by hand from
// phase-b-s2-plan.md section 6 K4 and the appended rulings (G-24, S6-Q2, O-32, C-D5-1 lead rulings).
// The implementer does not edit, rename, skip or weaken it. Layout in pixels is K4-B's, in a browser.
// Re-keyed at T4b / L-S4b1: item 3's "Market data as of" line (until the RV book line) and item 9's
// nine default column ids (until the catalogue is re-keyed). Re-keyed at T4b / L-S4b1 (items 1, 6, 10, 13:
// Sector averages and Index statistics not drawn yet; K4-3 'Market data as of').
// S6-C5b (phase-c-plan.md 6.2): K4-1, K4-3, K4-6, K4-9, K4-10 and K4-13 re-keyed for the two RV cards, the
// RV book's read line and the fifteen defaults ("re-keyed at C11 / C6"); new K4-14 (desk states 3.4, with
// C3-Q4 and C3-Q6), K4-15 (the RV cards' trace buttons and default block).
import {
  act,
  cleanup,
  configure,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { Coverage } from "./Coverage";
import type { Coverage as Data } from "./coverageData";
import {
  build,
  fact,
  instrument,
  NET,
  sectorEntry,
  TELECOMS_AVERAGE_BLOCK,
  type Options,
  type RvAverageBlock,
  type RvSector,
  type RvTab,
  RV_HEADERS,
  READ_AT,
} from "./coverage/replyFixture";

configure({ asyncUtilTimeout: 4000 });

// replyFixture.ts:5 (not exported)
const COVER = "cp-1/coverage-data/interest-cover";
const GROSS = "cp-1/coverage-data/gross-leverage"; // plan §3.1
const SECURED = "cp-1/coverage-data/secured-leverage"; // plan §3.1

const NEVER = /\b(score|weight|cheap|rich|attractive|improving|deteriorating|recommendation)s?\b/i;
const TEMPERATURE_WORD = /\b(warm|hot)\b/i;
const STRIP = "Screens and filters";
const ISSUERS = "Issuers";
const SCATTER = "Scatter against DM";
const TREND = "Trend";
const QUARTILES = "Quartiles and peers";
const SECTOR_AVERAGES = "Sector averages";
const INDEX_STATISTICS = "Index statistics";
// Re-keyed at C11 (phase-c-plan.md 6.2, layoutModel.ts:4-10 order): the strip, the grid, then the side cards.
const REST = [STRIP, ISSUERS, SCATTER, SECTOR_AVERAGES, INDEX_STATISTICS, TREND];
// 6.9 / K2-7
const PARALLEL = "5 issuers across 2 measures: Net lev, 3Y DM. The table view lists every figure.";

type Posted = { url: string; body: unknown };

function serve(body: Data, screens: unknown = null): Posted[] {
  const posts: Posted[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((address: string, init?: RequestInit) => {
      if (address.includes("/connected/screens")) {
        if (init?.method === "POST") {
          const saved = { id: "s1", owner: "u", ...(JSON.parse(init.body as string) as object) };
          posts.push({ url: address, body: saved });
          return Promise.resolve(new Response(JSON.stringify(saved), { status: 200 }));
        }
        return Promise.resolve(
          screens === null
            ? new Response("{}", { status: 404 })
            : new Response(JSON.stringify({ screens }), { status: 200 }),
        );
      }
      return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
    }),
  );
  return posts;
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
});

const KEYS = ["p1", "p2", "p3", "p4", "p5"];
const DM = ["100", "300", "200", "400", "500"];
// K4a-7: y has no period; z two periods; k another reason.
const LEFT_OUT = [
  { issuer: "y", name: "Issuer Y", period: null, reason: "end date not stated" },
  { issuer: "z", name: "Issuer Z", period: "FY2024", reason: "end date not stated" },
  { issuer: "z", name: "Issuer Z", period: "FY2023", reason: "end date not stated" },
  { issuer: "k", name: "Issuer K", period: "FY2024", reason: "period kind not recognised" },
];

/** Reply FB: the scatter fixture of K2-7 with the left-out entries. */
function reply(leftOut: readonly (typeof LEFT_OUT)[number][] = LEFT_OUT): Data {
  const base = build(
    KEYS,
    KEYS.map((key, at) => fact(key, NET, String(at + 1), "x")),
    {
      instruments: KEYS.map((key, at) =>
        instrument(key, at + 1, { dm: { text: DM[at] ?? "", unit: "bps" } }),
      ),
    },
  );
  if (!base.periodGroups) throw new Error("the fixture holds no period groups");
  return { ...base, periodGroups: { ...base.periodGroups, leftOut } };
}

async function page(body: Data = reply(), screens: unknown = null) {
  const posts = serve(body, screens);
  render(<Coverage />);
  const region = await screen.findByRole("region", { name: "Coverage" });
  await screen.findByRole("region", { name: "Coverage grid" });
  return { region, posts };
}

/** The aria-label of each card: the `section`s that are direct children of the region, in DOM order. */
const cards = () =>
  [...screen.getByRole("region", { name: "Coverage" }).children]
    .filter((node) => node.tagName === "SECTION")
    .map((node) => node.getAttribute("aria-label"));

const card = (name: string) => within(screen.getByRole("region", { name }));
const press = (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const radio = (group: string, name: string) =>
  within(screen.getByRole("radiogroup", { name: group })).getByRole("radio", { name });
const tick = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 50));
  });

describe("K4-1: the cards", () => {
  // Re-keyed at C11 (phase-c-plan.md 6.2): Sector averages and Index statistics are drawn.
  it("are the strip, the issuers, the scatter, sector averages, index statistics and the trend", async () => {
    await page();
    expect(cards()).toEqual([
      "Screens and filters",
      "Issuers",
      "Scatter against DM",
      "Sector averages",
      "Index statistics",
      "Trend",
    ]);
    expect(screen.queryByRole("region", { name: QUARTILES })).toBeNull();
  });
});

describe("K4-2: G-24, no views and no rail", () => {
  it("draws no View group, no view button, no filter navigation and none of R16's classes", async () => {
    await page();
    expect(screen.queryByRole("group", { name: "View" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Grid" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Scatter" })).toBeNull();
    // "Trend" is also the name of the Trend filter chip (K3-1): that one opens a dialog. A view switch does not.
    for (const button of screen.queryAllByRole("button", { name: "Trend" })) {
      expect(button).toHaveAttribute("aria-haspopup", "dialog");
    }
    expect(screen.queryByRole("navigation", { name: "Filters" })).toBeNull();
    for (const gone of [".cs-cov-rail", ".cs-cov-body", ".cs-cov-backdrop"]) {
      expect(document.querySelector(gone)).toBeNull();
    }
  });
});

describe("K4-3: the strip", () => {
  beforeEach(() => {
    // Only Date is faked, so timers and fetch run: 3 hours after the read, the same UTC day.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-01T15:00:00Z"));
  });
  it("holds the saved screens, the save form, the RV book's read line, the period group, the search, the filters and the O-32 button", async () => {
    await page();
    const strip = card(STRIP);
    const screens = strip.getByRole("group", { name: "Saved screens" });
    expect(screens).toHaveTextContent("No saved screens");
    expect(strip.getByRole("textbox", { name: "Name for this screen" })).toBeTruthy();
    expect(strip.getByRole("button", { name: "Save screen" })).toBeTruthy();
    // Re-keyed at C11 (phase-c-plan.md 3.4, 6.2): "RV book · read <readTimeText>"; replyFixture's readAt
    // 2026-12-01T12:00:00+00:00 is 12:00 UTC on the read's own UTC day, and the clock is fixed on that day.
    expect(strip.getByText("RV book · read 12:00 UTC")).toBeTruthy();
    expect(strip.queryByText(/Market data/)).toBeNull();
    expect(strip.getByRole("button", { name: /Period group/ })).toHaveTextContent(
      "FY · Q3-24 (5 issuers)",
    );
    expect(strip.getByRole("searchbox", { name: "Search issuers" })).toBeTruthy();
    expect(strip.getByRole("group", { name: "Filters" })).toBeTruthy();
    expect(strip.getByRole("button", { name: "2 with no end date" })).toBeTruthy();
  });
});

describe("K4-4: O-32, who has no end date", () => {
  it("names the issuers only on request, and never the one left out for another reason", async () => {
    await page();
    expect(document.body.textContent).not.toContain("Issuer Y");
    expect(document.body.textContent).not.toContain("Issuer Z");
    expect(document.body.textContent).not.toContain("Issuer K");
    const button = screen.getByRole("button", { name: "2 with no end date" });
    act(() => {
      button.focus();
    });
    fireEvent.click(button);
    const dialog = await screen.findByRole("dialog", { name: "Issuers with no end date" });
    expect(
      within(dialog)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["Issuer Y", "Issuer Z"]);
    expect(document.body.textContent).not.toContain("Issuer K");
    expect(document.body.textContent).not.toMatch(/left out/i);
    fireEvent.keyDown(dialog, { key: "Escape" });
    await tick();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(button);
    expect(document.body.textContent).not.toMatch(/left out/i);
  });

  it("counts issuers: one entry gives '1 with no end date'; none gives no button", async () => {
    const [first] = LEFT_OUT;
    if (!first) throw new Error("no entry");
    await page(reply([first]));
    expect(screen.getByRole("button", { name: "1 with no end date" })).toBeTruthy();
    cleanup();
    await page(reply([]));
    expect(screen.queryByRole("button", { name: /with no end date/ })).toBeNull();
  });
});

describe("K4-5: the issuers card", () => {
  it("holds the count, the column chooser and the grid", async () => {
    await page();
    const issuers = card(ISSUERS);
    expect(issuers.getByText("5 of 5 issuers")).toBeTruthy();
    expect(issuers.getByText("Columns")).toBeTruthy();
    expect(issuers.getByRole("region", { name: "Coverage grid" })).toBeTruthy();
  });
});

describe("K4-6: expanding a card (S6-Q2)", () => {
  it("moves it under the strip, takes focus to its heading, and gives it back on Collapse", async () => {
    await page();
    press(`Expand ${TREND}`);
    // Re-keyed at C11: the two RV cards keep their usual place beneath (layoutModel.ts:76-80).
    expect(cards()).toEqual([STRIP, TREND, ISSUERS, SCATTER, SECTOR_AVERAGES, INDEX_STATISTICS]);
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 2, name: TREND }));
    press(`Expand ${SCATTER}`);
    expect(cards()).toEqual([STRIP, SCATTER, ISSUERS, SECTOR_AVERAGES, INDEX_STATISTICS, TREND]);
    expect(screen.queryByRole("button", { name: `Collapse ${TREND}` })).toBeNull();
    press(`Collapse ${SCATTER}`);
    expect(cards()).toEqual(REST);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: `Expand ${SCATTER}` }));
  });
});

describe("K4-7: depth", () => {
  it("Detailed on the scatter draws its parallel figure and leaves the trend Compact", async () => {
    await page();
    expect(screen.queryByRole("img", { name: PARALLEL })).toBeNull();
    fireEvent.click(radio(`${SCATTER} depth`, "Detailed"));
    expect(screen.getByRole("img", { name: PARALLEL })).toBeTruthy();
    expect(radio(`${TREND} depth`, "Compact")).toBeChecked();
  });
});

describe("K4-8: a saved screen changes neither the layout nor the depth (brief)", () => {
  // Shape of Coverage.page.test.tsx:398-419 with the name, view and columns of the plan.
  const stressed = {
    id: "1",
    name: "Stressed",
    owner: "u",
    shared: false,
    deskDefault: false,
    view: "trend",
    periodGroup: null,
    columns: ["rating", "mkt:dm"],
    sort: null,
    filters: {
      rating: null,
      sector: [],
      tenor: [],
      ranges: {},
      trend: null,
      pathway: [],
      state: [],
      news7d: false,
    },
    notify: { membership: false, levels: [], news: false },
  };
  // Heading label with every [hidden] descendant (the help span) excluded.
  const headingName = (head: Element): string => {
    const copy = head.cloneNode(true) as Element;
    copy.querySelectorAll("[hidden]").forEach((node) => {
      node.remove();
    });
    return copy.textContent;
  };
  // names, not textContent: L-S2b puts help text in the heading (B1h-1)
  const headings = () =>
    within(screen.getByRole("region", { name: "Coverage grid" }))
      .getAllByRole("columnheader")
      .map((head) => headingName(head));
  const stressedChip = () => screen.findByRole("button", { name: "Stressed" });

  it("(a) pressing it leaves every card where it was, Compact, with the columns and the chip pressed", async () => {
    await page(reply(), [stressed]);
    fireEvent.click(await stressedChip());
    expect(cards()).toEqual(REST);
    expect(screen.queryAllByRole("button", { name: /^Collapse/ })).toHaveLength(0);
    for (const group of screen.getAllByRole("radiogroup", { name: / depth$/ })) {
      expect(within(group).getByRole("radio", { name: "Compact" })).toBeChecked();
    }
    expect(headings()).toEqual(["Issuer", "Composite rating", "3Y DM"]);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Stressed" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
    });
  });

  it("(b) with the scatter expanded and the trend Detailed, pressing it changes neither", async () => {
    await page(reply(), [stressed]);
    press(`Expand ${SCATTER}`);
    fireEvent.click(radio(`${TREND} depth`, "Detailed"));
    fireEvent.click(await stressedChip());
    expect(cards()[1]).toBe(SCATTER);
    expect(radio(`${TREND} depth`, "Detailed")).toBeChecked();
    expect(screen.getByRole("button", { name: `Collapse ${SCATTER}` })).toBeTruthy();
  });
});

describe("K4-9: saving writes the view the service still requires (S6-Q19)", () => {
  it("posts view grid, the group and the fifteen default columns (plan §3.5, re-keyed at C6)", async () => {
    const { posts } = await page();
    fireEvent.change(screen.getByRole("textbox", { name: "Name for this screen" }), {
      target: { value: "Mine" },
    });
    press("Save screen");
    await waitFor(() => {
      expect(posts).toHaveLength(1);
    });
    const saved = posts[0]?.body as { view: string; periodGroup: string | null; columns: string[] };
    expect(saved.view).toBe("grid");
    expect(saved.periodGroup).toBe("FY/2024-Q3");
    // plan §3.5 "Defaults, in order": issuer, rv:bics, rating, mkt:dm, rv:delta-1m, mkt:yield, then the
    // eight credit ids of §3.1, then news (re-keyed at C6; was thirteen with `sector`).
    expect(saved.columns).toEqual([
      "issuer",
      "rv:bics",
      "rating",
      "mkt:dm",
      "rv:delta-1m",
      "mkt:yield",
      `fact:${NET}`,
      `delta:${NET}`,
      `fact:${GROSS}`,
      `delta:${GROSS}`,
      `fact:${SECURED}`,
      `delta:${SECURED}`,
      `fact:${COVER}`,
      `delta:${COVER}`,
      "news",
    ]);
  });
});

describe("K4-10: ?issuer=", () => {
  it("opens that issuer's card in the side stack, under the scatter, with a level-3 heading", async () => {
    window.history.replaceState(null, "", "/coverage?issuer=p3");
    await page();
    // Re-keyed at C11: the side stack is scatter, sector averages, index statistics, the issuer's card, trend.
    expect(cards()).toEqual([
      STRIP,
      ISSUERS,
      SCATTER,
      SECTOR_AVERAGES,
      INDEX_STATISTICS,
      QUARTILES,
      TREND,
    ]);
    expect(
      within(screen.getByRole("region", { name: QUARTILES })).getByRole("heading", {
        level: 3,
        name: "Issuer P3",
      }),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open Issuer P3 panel" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("an unknown issuer opens nothing", async () => {
    window.history.replaceState(null, "", "/coverage?issuer=nobody");
    await page();
    expect(cards()).toEqual(REST);
  });
});

describe("K4-11: a group nobody matches is a page-level state", () => {
  it("says so in a status and draws only the strip", async () => {
    await page();
    fireEvent.change(screen.getByRole("searchbox", { name: "Search issuers" }), {
      target: { value: "zzz" },
    });
    expect(
      screen
        .getAllByRole("status")
        .some((node) => node.textContent === "No issuer in this group matches these filters."),
    ).toBe(true);
    expect(cards()).toEqual([STRIP]);
  });
});

describe("K4-12: the words", () => {
  it("draws no never-drawn word and no temperature word, at rest and with each card expanded and Detailed", async () => {
    window.history.replaceState(null, "", "/coverage?issuer=p3");
    await page();
    const words = () => {
      expect(document.body.textContent).not.toMatch(NEVER);
      expect(document.body.textContent).not.toMatch(TEMPERATURE_WORD);
    };
    words();
    for (const title of [SCATTER, QUARTILES, TREND]) {
      press(`Expand ${title}`);
      fireEvent.click(radio(`${title} depth`, "Detailed"));
      words();
      press(`Collapse ${title}`);
    }
  });
});

describe("K4-13: every card is given its rows", () => {
  it("each card of the grid carries an inline grid-row of span n", async () => {
    window.history.replaceState(null, "", "/coverage?issuer=p3");
    await page();
    const found = [...screen.getByRole("region", { name: "Coverage" }).children].filter(
      (node) => node.tagName === "SECTION",
    );
    // Re-keyed at C11: strip, issuers, scatter, sector averages, index statistics, quartiles, trend.
    expect(found).toHaveLength(7);
    for (const node of found) {
      expect(node.getAttribute("style")).toMatch(/grid-row:\s*span \d+;/);
    }
  });
});

// ---------------------------------------------------------------------------------------------
// K4-14 (S6-C5b; phase-c-plan.md 3.4, 3.6, 3.7, 6.2, C3-Q4, C3-Q6): one case per desk state.
// Hand-written reply fragments in 3.2's shapes; the marks are `StaleMark`s (title below, 3.8 rule 2).
// ---------------------------------------------------------------------------------------------
const STALE_TITLE = "Last good read of the RV book";
const marksIn = (root: Element) => root.querySelectorAll(`[title="${STALE_TITLE}"]`).length;
/** The card section by name (a DataTable inside it may carry the same region name). */
const cardOf = (name: string): HTMLElement => {
  const found = screen.getAllByRole("region", { name }).find((node) => node.tagName === "SECTION");
  if (!found) throw new Error(`no card ${name}`);
  return found;
};
const gridRegion = () => screen.getByRole("region", { name: "Coverage grid" });
const rowIn = (name: string) =>
  within(gridRegion()).getByRole("link", { name }).closest("tr") as HTMLElement;
const notKnownNotices = () =>
  screen.queryAllByRole("status").filter((node) => /are not known/.test(node.textContent));

/** Reply FB with the RV book's part given; instruments keep tab "book" unless `tabs` says otherwise. */
function withRv(rv: Options["rv"], tabFor: (key: string) => string = () => "book"): Data {
  return build(
    KEYS,
    KEYS.map((key, at) => fact(key, NET, String(at + 1), "x")),
    {
      instruments: KEYS.map((key, at) =>
        instrument(key, at + 1, { dm: { text: DM[at] ?? "", unit: "bps" }, tab: tabFor(key) }),
      ),
      rv,
    },
  );
}

describe("K4-14: the desk states of 3.4", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-01T15:00:00Z"));
  });

  it("read, fresh: the read line, no mark, no notice, both RV cards, the sector in the grid", async () => {
    await page(withRv({}));
    expect(card(STRIP).getByText("RV book · read 12:00 UTC")).toBeTruthy();
    expect(marksIn(document.body)).toBe(0);
    expect(notKnownNotices()).toHaveLength(0);
    expect(cards()).toContain(SECTOR_AVERAGES);
    expect(cards()).toContain(INDEX_STATISTICS);
    // sectorEntry()'s default (replyFixture.ts): Communications / Telecommunications, for every issuer
    expect(
      within(rowIn("Issuer P1")).getByText("Communications · Telecommunications"),
    ).toBeTruthy();
  });

  describe("last good read: market.stale true, lastError set (PC-Q22: it keeps every value)", () => {
    const stale = () => withRv({ stale: true, lastError: "the workbook could not be read" });

    it("one mark on the strip and one on each card that draws an RV value; no mark beside a grid value", async () => {
      await page(stale());
      expect(card(STRIP).getByText("RV book · read 12:00 UTC")).toBeTruthy();
      expect(marksIn(cardOf(STRIP))).toBe(1);
      expect(marksIn(cardOf(ISSUERS))).toBe(1);
      expect(marksIn(cardOf(SECTOR_AVERAGES))).toBe(1);
      expect(marksIn(cardOf(INDEX_STATISTICS))).toBe(1);
      // none beside a value: the grid's rows hold none, the cards' tables hold none
      expect(marksIn(gridRegion())).toBe(0);
      for (const name of [SECTOR_AVERAGES, INDEX_STATISTICS]) {
        for (const table of within(cardOf(name)).queryAllByRole("grid")) {
          expect(marksIn(table)).toBe(0);
        }
      }
      // the trend plots no RV value: no mark
      expect(marksIn(cardOf(TREND))).toBe(0);
      expect(marksIn(document.body)).toBe(4);
    });

    it("one caption per figure on the scatter card, none on the trend; the values are never withdrawn", async () => {
      await page(stale());
      const scatter = within(cardOf(SCATTER));
      expect(scatter.getAllByText("RV book · last good read")).toHaveLength(1);
      expect(marksIn(cardOf(SCATTER))).toBe(0);
      expect(within(cardOf(TREND)).queryByText("RV book · last good read")).toBeNull();
      // every RV value is still drawn, and nothing is "not known"
      expect(notKnownNotices()).toHaveLength(0);
      expect(
        within(rowIn("Issuer P1")).getByText("Communications · Telecommunications"),
      ).toBeTruthy();
      expect(within(rowIn("Issuer P5")).getByText(/500bps/)).toBeTruthy();
      // the reason of the failure is the admin's: never drawn (3.2 `lastError` row, 3.8 rule 2)
      expect(document.body.textContent).not.toContain("could not be read");
    });

    it("the side panel's card carries its own one mark, and the detailed scatter one caption per figure", async () => {
      window.history.replaceState(null, "", "/coverage?issuer=p3");
      await page(stale());
      expect(marksIn(cardOf(QUARTILES))).toBe(1);
      expect(marksIn(document.body)).toBe(5);
      fireEvent.click(radio(`${SCATTER} depth`, "Detailed"));
      // the scatter and the parallel-coordinates figure: one caption each
      expect(within(cardOf(SCATTER)).getAllByText("RV book · last good read")).toHaveLength(2);
    });
  });

  describe("a kept tab: market.stale false, one tab stale (C3-Q6)", () => {
    const TABS: readonly RvTab[] = [
      {
        tab: "book",
        readAt: READ_AT,
        stale: false,
        headers: RV_HEADERS,
        sector: { l1: "Communications", l2: "Telecommunications" },
      },
      {
        tab: "kept",
        readAt: "2026-11-30T09:00:00+00:00",
        stale: true,
        headers: RV_HEADERS,
        sector: { l1: "Communications", l2: "Telecommunications" },
      },
    ];
    const onKept = (key: string) => (key === "p1" || key === "p2" ? "kept" : "book");
    const kept = () =>
      withRv(
        {
          tabs: TABS,
          sectors: Object.fromEntries(
            KEYS.map((key): [string, RvSector] => [key, sectorEntry({ tab: onKept(key) })]),
          ),
        },
        onKept,
      );

    it("the strip reads as fresh with no mark; each affected row carries one mark; the RV cards none", async () => {
      await page(kept());
      expect(card(STRIP).getByText("RV book · read 12:00 UTC")).toBeTruthy();
      expect(marksIn(cardOf(STRIP))).toBe(0);
      expect(marksIn(rowIn("Issuer P1"))).toBe(1);
      expect(marksIn(rowIn("Issuer P2"))).toBe(1);
      for (const name of ["Issuer P3", "Issuer P4", "Issuer P5"]) {
        expect(marksIn(rowIn(name))).toBe(0);
      }
      expect(marksIn(cardOf(SECTOR_AVERAGES))).toBe(0);
      expect(marksIn(cardOf(INDEX_STATISTICS))).toBe(0);
      expect(marksIn(document.body)).toBe(2);
      expect(notKnownNotices()).toHaveLength(0);
    });

    it("the side panel's card is marked when its issuer is on the kept tab, and not otherwise", async () => {
      window.history.replaceState(null, "", "/coverage?issuer=p1");
      await page(kept());
      expect(marksIn(cardOf(QUARTILES))).toBe(1);
      expect(marksIn(document.body)).toBe(3);
      cleanup();
      window.history.replaceState(null, "", "/coverage?issuer=p3");
      await page(kept());
      expect(marksIn(cardOf(QUARTILES))).toBe(0);
      expect(marksIn(document.body)).toBe(2);
    });
  });

  describe.each([
    [
      "the RV book is not set up (market null, no error)",
      (): Data => ({ ...withRv({}), market: null }),
      "Sector, DM and YTM are not known: the RV book is not set up.",
    ],
    [
      "the RV book has not been read (readAt null)",
      (): Data => withRv({ readAt: null }),
      "Sector, DM and YTM are not known: the RV book has not been read.",
    ],
    [
      // C3-Q4 (controller ruling): an unreadable store is "not known"; market is null, no last good value.
      "the store could not be read (market null, marketError set)",
      (): Data => ({ ...withRv({}), market: null, marketError: "market data unavailable" }),
      "Sector, DM and YTM are not known: market data unavailable.",
    ],
  ])("not known: %s", (_cause, body, notice) => {
    it("every sector reads 'Sector not known', and there is exactly one status notice with that cause's words", async () => {
      await page(body());
      const grid = within(gridRegion());
      expect(grid.getAllByText("Sector not known")).toHaveLength(5);
      const notices = notKnownNotices();
      expect(notices).toHaveLength(1);
      expect(notices[0]?.textContent).toBe(notice);
      expect(notices[0] && cardOf(STRIP).contains(notices[0])).toBe(true);
    });

    it("the strip draws no read line and no mark, and no RV card is drawn (G-5)", async () => {
      await page(body());
      expect(screen.queryByText(/RV book · read/)).toBeNull();
      expect(marksIn(document.body)).toBe(0);
      expect(cards()).toEqual([STRIP, ISSUERS, SCATTER, TREND]);
      expect(screen.queryByRole("region", { name: SECTOR_AVERAGES })).toBeNull();
      expect(screen.queryByRole("region", { name: INDEX_STATISTICS })).toBeNull();
    });
  });

  describe("the side panel's sector lines on the page (3.4: held, not held)", () => {
    const UNCLASSIFIED = { l1: "Unclassified", l2: null, source: "none" as const };
    const lines = () =>
      [...(cardOf(QUARTILES).querySelector("header")?.querySelectorAll("p") ?? [])].map(
        (node) => node.textContent,
      );

    it("held, no mapped sector: 'Unclassified' and the book's sub-sector as L3", async () => {
      window.history.replaceState(null, "", "/coverage?issuer=p1");
      await page(
        withRv({ sectors: { p1: sectorEntry({ ...UNCLASSIFIED, l3: "Cable" }) }, matched: ["p1"] }),
      );
      expect(lines()).toEqual(["Unclassified · FY · Q3-24", "L3: Cable"]);
    });

    it("not held (O-22): 'Unclassified' and 'Run sector: <sector>'", async () => {
      window.history.replaceState(null, "", "/coverage?issuer=p1");
      await page(
        withRv({
          sectors: { p1: sectorEntry({ ...UNCLASSIFIED, reason: "no RV book row", tab: null }) },
          matched: [],
        }),
      );
      expect(lines()).toEqual(["Unclassified · FY · Q3-24", "Run sector: Aerospace"]);
    });
  });
});

// ---------------------------------------------------------------------------------------------
// K4-15 (S6-C5b; phase-c-plan.md 3.3 sectorAverageBlockOf, 3.6): the RV cards on the page.
// ---------------------------------------------------------------------------------------------
describe("K4-15: the RV cards' trace buttons and the default sector-averages block", () => {
  /** H2's name for a trace button, as sideCards.answerKey holds it. */
  const SOURCES = /^Sources · \d+ (reference|gap|limitation|note)s?$/;
  const block = (
    tab: string,
    line: number,
    sector: { l1: string; l2: string } | null,
    issuers: string,
  ): RvAverageBlock => ({
    ...TELECOMS_AVERAGE_BLOCK,
    tab,
    line,
    sector,
    // Ba2's "# Issuers" tells the blocks apart: TELECOMS_AVERAGE_BLOCK's own is "1".
    rows: TELECOMS_AVERAGE_BLOCK.rows.map((row, at) =>
      at === 0 ? { ...row, "# Issuers": { text: issuers, kind: "number" as const } } : row,
    ),
  });
  const shown = () => {
    const [table] = within(cardOf(SECTOR_AVERAGES)).getAllByRole("grid");
    if (!table) throw new Error("no table");
    const head = within(table)
      .getAllByRole("columnheader")
      .map((node) => node.textContent);
    const ba2 = within(table)
      .getAllByRole("row")
      .find((row) => row.children[0]?.textContent === "Ba2");
    return ba2?.children[head.indexOf("# Issuers")]?.textContent;
  };

  it("each RV card holds one trace button, named by H2's pattern and described by the card's title", async () => {
    await page(withRv({}));
    for (const title of [SECTOR_AVERAGES, INDEX_STATISTICS]) {
      const buttons = within(cardOf(title)).getAllByRole("button", { name: SOURCES });
      expect(buttons).toHaveLength(1);
      expect(buttons[0]?.getAttribute("aria-description")).toBe(title);
    }
  });

  it("pressing the index card's opens the drawer on 'RV book' and the block's tab", async () => {
    await page(withRv({}));
    fireEvent.click(within(cardOf(INDEX_STATISTICS)).getByRole("button", { name: SOURCES }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("RV book");
    expect(dialog).toHaveTextContent("index-statistics");
  });

  it("the default block is the first when no issuer is open", async () => {
    await page(
      withRv({
        sectorAverages: [block("alpha", 3, null, "1"), block("beta", 9, null, "9")],
      }),
    );
    expect(shown()).toBe("1");
  });

  it("the default block is the block on the open issuer's own tab", async () => {
    window.history.replaceState(null, "", "/coverage?issuer=p1");
    await page(
      withRv({
        sectorAverages: [block("alpha", 3, null, "1"), block("beta", 9, null, "9")],
        sectors: { p1: sectorEntry({ tab: "beta" }) },
      }),
    );
    expect(shown()).toBe("9");
  });

  it("else the one block mapped to the issuer's L1 and L2", async () => {
    window.history.replaceState(null, "", "/coverage?issuer=p1");
    await page(
      withRv({
        sectorAverages: [
          block("alpha", 3, { l1: "Energy", l2: "Oil" }, "1"),
          block("beta", 9, { l1: "Communications", l2: "Telecommunications" }, "9"),
        ],
        sectors: { p1: sectorEntry({ tab: "elsewhere" }) },
      }),
    );
    expect(shown()).toBe("9");
  });

  it("two candidates for the issuer: the first block (the reader does not choose)", async () => {
    window.history.replaceState(null, "", "/coverage?issuer=p1");
    await page(
      withRv({
        sectorAverages: [
          block("alpha", 3, { l1: "Communications", l2: "Telecommunications" }, "1"),
          block("beta", 9, { l1: "Communications", l2: "Telecommunications" }, "9"),
        ],
        sectors: { p1: sectorEntry({ tab: "elsewhere" }) },
      }),
    );
    expect(shown()).toBe("1");
  });

  it("the reader's pick wins over the default, and is page state: choosing the other block shows it", async () => {
    window.history.replaceState(null, "", "/coverage?issuer=p1");
    await page(
      withRv({
        sectorAverages: [block("alpha", 3, null, "1"), block("beta", 9, null, "9")],
        sectors: { p1: sectorEntry({ tab: "beta" }) },
      }),
    );
    expect(shown()).toBe("9");
    fireEvent.click(
      within(cardOf(SECTOR_AVERAGES)).getByRole("button", { name: /Sector averages for/ }),
    );
    fireEvent.click(await screen.findByRole("option", { name: "alpha" }));
    await waitFor(() => {
      expect(shown()).toBe("1");
    });
  });
});
