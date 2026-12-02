// S6 Phase B, key K4 (B4b): the Coverage page as a bento terminal, in jsdom. Written by hand from
// phase-b-s2-plan.md section 6 K4 and the appended rulings (G-24, S6-Q2, O-32, C-D5-1 lead rulings).
// The implementer does not edit, rename, skip or weaken it. Layout in pixels is K4-B's, in a browser.
// Re-keyed at T4b / L-S4b1: item 3's "Market data as of" line (until the RV book line) and item 9's
// nine default column ids (until the catalogue is re-keyed). Re-keyed at T4b / L-S4b1 (items 1, 6, 10, 13:
// Sector averages and Index statistics not drawn yet; K4-3 'Market data as of').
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
import { build, fact, instrument, NET } from "./coverage/replyFixture";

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
const REST = [STRIP, ISSUERS, SCATTER, TREND];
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
  it("are the strip, the issuers, the scatter and the trend, with no other panel", async () => {
    await page();
    expect(cards()).toEqual(REST);
    for (const name of ["Sector averages", "Index statistics", QUARTILES]) {
      expect(screen.queryByRole("region", { name })).toBeNull();
    }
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
  it("holds the saved screens, the save form, the as-of line, the period group, the search, the filters and the O-32 button", async () => {
    await page();
    const strip = card(STRIP);
    const screens = strip.getByRole("group", { name: "Saved screens" });
    expect(screens).toHaveTextContent("No saved screens");
    expect(strip.getByRole("textbox", { name: "Name for this screen" })).toBeTruthy();
    expect(strip.getByRole("button", { name: "Save screen" })).toBeTruthy();
    // replyFixture.ts:78 readAt 2026-12-01T12:00:00+00:00 (Coverage.tsx:70-87)
    expect(strip.getByText(/Market data as of/).textContent).toContain("1 Dec 2026");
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
    expect(cards()).toEqual([STRIP, TREND, ISSUERS, SCATTER]);
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 2, name: TREND }));
    press(`Expand ${SCATTER}`);
    expect(cards()).toEqual([STRIP, SCATTER, ISSUERS, TREND]);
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
  it("posts view grid, the group and the thirteen default columns (plan §3.1)", async () => {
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
    // plan §3.1 DEFAULT_COLUMNS, in order (re-keyed at C1a)
    expect(saved.columns).toEqual([
      "issuer",
      "sector",
      "rating",
      "mkt:dm",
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
    expect(cards()).toEqual([STRIP, ISSUERS, SCATTER, QUARTILES, TREND]);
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
    expect(found).toHaveLength(5);
    for (const node of found) {
      expect(node.getAttribute("style")).toMatch(/grid-row:\s*span \d+;/);
    }
  });
});
