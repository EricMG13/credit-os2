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
import {
  build,
  CASH,
  fact,
  instrument,
  NET,
  REVENUE,
  UNDRAWN,
  type Options,
  type Rating,
} from "./coverage/replyFixture";

configure({ asyncUtilTimeout: 4000 });

/**
 * The viewport as the page sees it: below 1440 the panel is a drawer. Returns a setter that
 * changes the width and tells every change listener, as a window resize does.
 */
function stubWidth(drawer: boolean): (next: boolean) => void {
  let narrow = drawer;
  const listeners = new Set<() => void>();
  vi.stubGlobal("matchMedia", (query: string) => ({
    get matches() {
      return narrow && query.includes("1439");
    },
    media: query,
    addEventListener: (_type: string, listener: () => void) => listeners.add(listener),
    removeEventListener: (_type: string, listener: () => void) => listeners.delete(listener),
  }));
  return (next) => {
    narrow = next;
    act(() => {
      for (const listener of [...listeners]) listener();
    });
  };
}

/**
 * jsdom ignores `inert`; Chrome does not move focus onto a node inside an inert subtree. This
 * stands in for that, so a test sees the focus a browser would leave.
 */
function focusIgnoresInert() {
  const real: (this: HTMLElement, options?: FocusOptions) => void = Reflect.get(
    HTMLElement.prototype,
    "focus",
  );
  vi.spyOn(HTMLElement.prototype, "focus").mockImplementation(function (
    this: HTMLElement,
    options?: FocusOptions,
  ) {
    if (this.closest("[inert]")) return;
    real.call(this, options);
  });
}

type Posted = { url: string; body: unknown };

function serve(body: unknown, screens: unknown = null): Posted[] {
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
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/coverage");
});

const rowOf = async (name: string) =>
  (await screen.findByRole("link", { name })).closest("tr") as HTMLElement;
const cellsOf = (row: HTMLElement) => within(row).getAllByRole("cell");
const rating = (
  composite: string,
  bucket: string,
  agencies: Rating["agencies"] = [],
  source: string | null = "market",
): Rating => ({
  composite,
  bucket,
  source,
  instrument: null,
  agencies,
  unmapped: [],
});
const openPanel = async (name: string) => {
  window.history.replaceState(null, "", `/coverage?issuer=${name}`);
  render(<Coverage />);
  return within(
    await screen.findByRole("complementary", { name: `Issuer ${name.toUpperCase()} panel` }),
  );
};

describe("R16-5: nearest peers state their basis and their figure", () => {
  const peers = (own: string | null): NonNullable<Options["peers"]> => ({
    "FY/2024-Q3": {
      a: {
        computed: true,
        fewer: false,
        netLeverage: own,
        peers: [
          { issuer: "b", name: "Issuer B", named: true, netLeverage: "8.34" },
          { issuer: "c", name: "Issuer C", named: false, netLeverage: "26.56" },
          { issuer: "d", name: "Issuer D", named: false, netLeverage: "4.10" },
          { issuer: "e", name: "Issuer E", named: false, netLeverage: "5.25" },
          { issuer: "f", name: "Issuer F", named: false, netLeverage: "6.00" },
        ],
      },
    },
  });
  const data = (own: string | null, unit = "x") =>
    build(
      ["a", "b", "c", "d", "e", "f"],
      ["8.34", "26.56", "4.10", "5.25", "6.00"].map((text, at) =>
        fact("bcdef"[at] ?? "", NET, text, unit),
      ),
      {
        peers: peers(own),
        sectors: { d: "Defence", f: "Defence" },
        ratings: {
          a: rating("B", "B"),
          b: rating("B", "B"),
          c: rating("B", "B"),
          d: rating("B", "B"),
          e: rating("BB", "BB"),
          f: rating("BB", "BB"),
        },
      },
    );
  const section = async () => (await openPanel("a")).getByRole("region", { name: "Nearest peers" });

  it("gives the method in one line", async () => {
    serve(data("7.10"));
    expect((await section()).textContent).toContain(
      "by named peers, then sector, rating bucket and net leverage, computed",
    );
  });

  it("says why each peer is there and draws its net leverage with the field's unit", async () => {
    serve({ ...data("7.10"), facts: [...data("7.10").facts, fact("a", NET, "7.10", "x")] });
    const items = within(await section()).getAllByRole("listitem");
    const text = (name: string) =>
      items.find((item) => item.textContent.includes(name))?.textContent ?? "";
    expect(text("Issuer B")).toContain("named peer");
    expect(text("Issuer B")).toContain("net leverage 8.34x");
    expect(text("Issuer C")).toContain("same sector and rating bucket");
    expect(text("Issuer D")).toContain("same rating bucket");
    expect(text("Issuer E")).toContain("same sector");
    expect(text("Issuer E")).not.toContain("rating bucket");
    expect(text("Issuer F")).toContain("closest net leverage");
  });

  it("R16-12: draws the basis as a tag beside the name and the figure on the right", async () => {
    serve({ ...data("7.10"), facts: [...data("7.10").facts, fact("a", NET, "7.10", "x")] });
    const items = within(await section()).getAllByRole("listitem");
    const item = (name: string) => items.find((node) => node.textContent.includes(name));
    const [named, figure] = Array.from(item("Issuer B")?.children ?? []);
    expect(named?.textContent).toBe("Issuer Bnamed peer");
    expect(named?.lastElementChild?.textContent).toBe("named peer");
    expect(figure?.textContent).toBe("net leverage 8.34x");
    // Where the tag already says "net leverage" the figure's words are not drawn a second time.
    const closest = Array.from(item("Issuer F")?.children ?? []);
    expect(closest[0]?.textContent).toContain("closest net leverage");
    expect(closest[1]?.querySelector(".sr-only")?.textContent).toBe("net leverage ");
    expect(closest[1]?.textContent).toBe("net leverage 6.00x");
  });

  it("takes the unit from the field, never a fixed x", async () => {
    serve(data("7.10", "times"));
    const text = (await section()).textContent;
    expect(text).toContain("net leverage 8.34 times");
    expect(text).not.toMatch(/8\.34x/);
  });

  it("draws the issuer's own net leverage as the reference, or says it has none", async () => {
    serve({ ...data("7.10"), facts: [...data("7.10").facts, fact("a", NET, "7.10", "x")] });
    expect((await section()).textContent).toContain("This issuer: net leverage 7.10x");
    cleanup();
    serve(data(null));
    expect((await section()).textContent).toContain("This issuer: no net leverage stated");
    expect((await section()).textContent).not.toContain("No net leverage for this issuer");
  });

  it("still says fewer than three", async () => {
    const d = data("7.10");
    d.peers = {
      "FY/2024-Q3": { a: { computed: true, fewer: true, netLeverage: "7.10", peers: [] } },
    };
    serve(d);
    expect((await section()).textContent.toLowerCase()).toContain("fewer than three");
  });
});

describe("R16-6: each agency rating is drawn as written with its date", () => {
  const withAgencies = (agencies: Rating["agencies"], source: string | null = "market") =>
    build(["a"], [], { ratings: { a: rating("BB", "BB", agencies, source) } });
  const chooseAgencies = () => {
    fireEvent.click(screen.getByText("Columns"));
    for (const name of ["Moody's", "S&P", "Fitch"])
      fireEvent.click(screen.getByRole("checkbox", { name }));
  };

  it("draws the date in the header form beside the rating", async () => {
    serve(withAgencies([{ agency: "Moody's", rating: "Ba2", date: "2024-09-30" }]));
    render(<Coverage />);
    await rowOf("Issuer A");
    chooseAgencies();
    const text = (await rowOf("Issuer A")).textContent;
    expect(text).toContain("Ba2");
    expect(text).toContain("30 Sep 2024");
  });

  it("draws a date it cannot read as written", async () => {
    serve(withAgencies([{ agency: "S&P", rating: "BB-", date: "Q1 2024" }]));
    render(<Coverage />);
    await rowOf("Issuer A");
    chooseAgencies();
    expect((await rowOf("Issuer A")).textContent).toContain("Q1 2024");
  });

  it("draws a watch mark beside the rating, not in it and not dropped", async () => {
    serve(withAgencies([{ agency: "Moody's", rating: "Ba2 *-", date: "2024-09-30", watch: "*-" }]));
    render(<Coverage />);
    await rowOf("Issuer A");
    chooseAgencies();
    const row = await rowOf("Issuer A");
    const mark = row.querySelector(".cs-cov-watch");
    expect(mark?.textContent).toContain("*-");
    expect(mark?.getAttribute("title")).toContain("on watch");
    expect(row.textContent).toContain("Ba2");
    expect(row.textContent.match(/\*-/g)).toHaveLength(1);
  });

  it("says the date is not stated, in the title and for a screen reader", async () => {
    serve(withAgencies([{ agency: "Fitch", rating: "BB", date: null }]));
    render(<Coverage />);
    await rowOf("Issuer A");
    chooseAgencies();
    const row = await rowOf("Issuer A");
    expect(row.querySelector('[title*="date not stated"]')).not.toBeNull();
    expect(
      [...row.querySelectorAll(".sr-only")].some((node) =>
        node.textContent.includes("date not stated"),
      ),
    ).toBe(true);
  });

  it("lists the agencies with their dates in the panel and names a rating entered at run start", async () => {
    serve(
      withAgencies(
        [{ agency: "Moody's", rating: "B1", date: "2025-02-28" }],
        "entered at run start",
      ),
    );
    const panel = await openPanel("a");
    const ratings = panel.getByRole("region", { name: "Ratings" }).textContent;
    expect(ratings).toContain("B1");
    expect(ratings).toContain("28 Feb 2025");
    expect(ratings).toContain("entered at run start");
  });

  it("shows market-held agency dates in the panel too", async () => {
    serve(withAgencies([{ agency: "S&P", rating: "BB-", date: "2024-03-15" }]));
    const panel = await openPanel("a");
    expect(panel.getByRole("region", { name: "Ratings" }).textContent).toContain("15 Mar 2024");
  });
});

describe("R16-7: every scroll box is named and focusable", () => {
  it("names the grid's box and puts it in the tab order", async () => {
    serve(build(["a"], []));
    render(<Coverage />);
    const box = await screen.findByRole("region", { name: "Coverage grid" });
    expect(box.tabIndex).toBe(0);
  });

  it("does the same for the trend table", async () => {
    serve(build(["a"], [fact("a", NET, "5.00", "x")]));
    render(<Coverage />);
    await rowOf("Issuer A");
    fireEvent.click(screen.getByRole("button", { name: "Trend" }));
    const box = screen.getByRole("region", { name: "Trend table" });
    expect(box.tabIndex).toBe(0);
    expect(box.className).toContain("cs-cov-table-wrap");
  });

  it("does the same for the scatter table", async () => {
    serve(
      build(["a"], [fact("a", NET, "5.00", "x")], {
        instruments: [instrument("a", 2, { dm: { text: "100", unit: "bps" } })],
      }),
    );
    render(<Coverage />);
    await rowOf("Issuer A");
    fireEvent.click(screen.getByRole("button", { name: "Scatter" }));
    expect(screen.getByRole("region", { name: "Scatter table" }).tabIndex).toBe(0);
  });
});

describe("R16-8: a figure in another unit is not compared with the group", () => {
  const liquid = (issuer: string, cash: string, unit: string) => [
    fact(issuer, CASH, cash, unit),
    fact(issuer, UNDRAWN, "0", unit),
  ];
  const data = () =>
    build(
      ["a", "b", "c", "d"],
      [
        ...liquid("a", "100", "US$m"),
        ...liquid("b", "200", "US$m"),
        ...liquid("c", "300", "US$m"),
        ...liquid("d", "250", "EURm"),
      ],
    );
  const LIQ = 6;

  it("marks a member against the median and none for the other unit", async () => {
    serve(data());
    render(<Coverage />);
    expect(cellsOf(await rowOf("Issuer A"))[LIQ]?.textContent).toContain(
      "below group median $200m, computed",
    );
    const other = cellsOf(await rowOf("Issuer D"))[LIQ]?.textContent;
    expect(other).toContain("€250m");
    expect(other).not.toMatch(/group median/);
  });

  it("gives the panel no quartiles for the other unit, and says what was not compared", async () => {
    serve(data());
    const panel = await openPanel("d");
    const figures = panel.getByRole("region", { name: "Figures against the group" }).textContent;
    expect(figures).toContain("Not compared: EURm against the group's US$m");
    expect(figures).not.toMatch(/median €200m/);
  });

  it("gives the panel the quartiles for a member", async () => {
    serve(data());
    const panel = await openPanel("a");
    expect(panel.getByRole("region", { name: "Figures against the group" }).textContent).toContain(
      "Quartiles $100m · median $200m · $300m, 3 issuers, computed",
    );
  });

  it("does not mark a fraction FCF / debt against a percent cohort", async () => {
    const fcf = "cp-2a/coverage-data/fcf-debt";
    serve(
      build(
        ["a", "b", "c", "d"],
        [
          fact("a", fcf, "3", "%"),
          fact("b", fcf, "4", "%"),
          fact("c", fcf, "5", "%"),
          fact("d", fcf, "0.05", "fraction"),
        ],
      ),
    );
    render(<Coverage />);
    await rowOf("Issuer A");
    fireEvent.click(screen.getByText("Columns"));
    fireEvent.click(screen.getByRole("checkbox", { name: "FCF / debt" }));
    const at = screen
      .getAllByRole("columnheader")
      .findIndex((head) => head.textContent.startsWith("FCF / debt"));
    const text = cellsOf(await rowOf("Issuer D"))[at]?.textContent;
    expect(text).toContain("5.0%");
    expect(text).not.toMatch(/group median/);
  });
});

describe("L1: the never-drawn words are absent with the panel open and the fitted line on", () => {
  it("holds on the panel, the scatter and its fitted line", async () => {
    const xs = ["1", "2", "3", "4", "5"];
    const ys = ["100", "300", "200", "400", "500"];
    serve(
      build(
        xs.map((x) => `p${x}`),
        xs.map((x) => fact(`p${x}`, NET, x, "x")),
        {
          instruments: xs.map((x, at) =>
            instrument(`p${x}`, at + 2, { dm: { text: ys[at] ?? "", unit: "bps" } }),
          ),
        },
      ),
    );
    await openPanel("p3");
    const words =
      /\b(score|weight|cheap|rich|attractive|improving|deteriorating|recommendation)\b/i;
    expect(document.body.textContent).not.toMatch(words);
    fireEvent.click(screen.getByRole("button", { name: "Scatter" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Fitted line" }));
    expect(screen.getByText(/fitted line, computed/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(words);
  });
});

describe("L2: the page's states", () => {
  it("says a retained preview is a test preview", async () => {
    serve({ ...build(["a"], []), preview: { reason: "Retained preview of one run." } });
    render(<Coverage />);
    expect(await screen.findByText("Retained preview of one run.")).toBeTruthy();
    // The word is also a Report state chip (R17-18); the callout is the one outside a button.
    const callouts = screen
      .getAllByText("Test preview")
      .filter((node) => node.closest("button") === null);
    expect(callouts).toHaveLength(1);
  });

  it("offers the Library, not a run, when read-only with nothing published", async () => {
    serve({ ...build([], []) });
    render(<Coverage readOnly />);
    const link = await screen.findByRole("link", { name: "Open the Library" });
    expect(link.getAttribute("href")).toBe("/");
    expect(screen.queryByRole("link", { name: "Start a run" })).toBeNull();
  });

  it("offers a run from a live empty page", async () => {
    serve({ ...build([], []) });
    render(<Coverage />);
    expect((await screen.findByRole("link", { name: "Start a run" })).getAttribute("href")).toBe(
      "/start",
    );
  });

  it("offers no run on an empty preview", async () => {
    serve({ ...build([], []), preview: { reason: "Retained preview." } });
    render(<Coverage />);
    expect(await screen.findByRole("link", { name: "Open the Library" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Start a run" })).toBeNull();
  });

  it("draws a module code in a field's label as the module's name", async () => {
    const d = build(["a"], []);
    d.fields = d.fields.map((item) =>
      item.id === NET ? { ...item, label: "net leverage per CP-2" } : item,
    );
    serve(d);
    render(<Coverage />);
    await rowOf("Issuer A");
    fireEvent.click(screen.getByText("Columns"));
    expect(document.body.textContent).not.toMatch(/CP-\d/);
    expect(document.body.textContent).toContain("net leverage per Fundamental credit");
  });
});

describe("L4: scatter tick labels are drawn from exact decimals", () => {
  it("rounds 1.255 to 1.26x (a float would give 1.25x)", async () => {
    const xs = ["1.005", "1.1", "1.5", "1.9", "2.005"];
    const ys = ["100", "200", "300", "400", "500"];
    serve(
      build(
        xs.map((_, at) => `p${String(at)}`),
        xs.map((x, at) => fact(`p${String(at)}`, NET, x, "x")),
        {
          instruments: xs.map((_, at) =>
            instrument(`p${String(at)}`, at + 2, { dm: { text: ys[at] ?? "", unit: "bps" } }),
          ),
        },
      ),
    );
    render(<Coverage />);
    await screen.findByRole("link", { name: "Issuer P0" });
    fireEvent.click(screen.getByRole("button", { name: "Scatter" }));
    const ticks = [...document.querySelectorAll("text.cs-cov-tick")].map(
      (node) => node.textContent,
    );
    expect(ticks.slice(0, 5)).toEqual(["1.01x", "1.26x", "1.51x", "1.76x", "2.01x"]);
    expect(ticks.slice(5)).toEqual(["100bps", "200bps", "300bps", "400bps", "500bps"]);
  });
});

describe("R16-10: a range states its unit and saves it", () => {
  const liquid = (issuer: string, cash: string, unit: string) => [
    fact(issuer, CASH, cash, unit),
    fact(issuer, UNDRAWN, "0", unit),
  ];
  const data = () =>
    build(
      ["a", "b", "c"],
      [...liquid("a", "600", "US$m"), ...liquid("b", "600", "JPYm"), ...liquid("c", "500", "US$m")],
    );
  const NAME = "Liquidity: cash + undrawn, computed (US$m)";

  it("labels the liquidity range with the cohort's unit and admits only that unit", async () => {
    serve(data());
    render(<Coverage />);
    await rowOf("Issuer A");
    fireEvent.change(screen.getByLabelText(`${NAME} minimum`), { target: { value: "500" } });
    expect(screen.getByRole("link", { name: "Issuer A" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Issuer C" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Issuer B" })).toBeNull();
  });

  it("saves the unit in the range record", async () => {
    const posts = serve(data());
    render(<Coverage />);
    await rowOf("Issuer A");
    fireEvent.change(screen.getByLabelText(`${NAME} minimum`), { target: { value: "500" } });
    fireEvent.change(screen.getByLabelText("Name for this screen"), {
      target: { value: "Cash rich" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save screen" }));
    await waitFor(() => {
      expect(posts).toHaveLength(1);
    });
    const body = posts[0]?.body as { filters: { ranges: Record<string, unknown> } };
    expect(body.filters.ranges).toEqual({ liquidity: { min: "500", max: null, unit: "US$m" } });
  });
});

describe("L6: a bound that is not a number is said", () => {
  it("shows 'not a number' beside the bound and admits nobody on it", async () => {
    serve(build(["a"], [fact("a", NET, "6.53", "x")]));
    render(<Coverage />);
    await rowOf("Issuer A");
    fireEvent.change(screen.getByLabelText("Net leverage (x) maximum"), {
      target: { value: "5x" },
    });
    expect(screen.getByText("not a number")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Issuer A" })).toBeNull();
  });
});

describe("Info: legend and saved-screen fall-back", () => {
  it("says the DM marks count instruments", async () => {
    serve(build(["a"], []));
    render(<Coverage />);
    await rowOf("Issuer A");
    expect(document.body.textContent).toContain("3Y DM marks count instruments");
  });

  it("says when a saved screen's period group is no longer there", async () => {
    const record = {
      id: "1",
      name: "Old group",
      owner: "u",
      shared: false,
      deskDefault: false,
      view: "grid",
      periodGroup: "LTM/1999-Q1",
      columns: [],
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
    serve(build(["a"], []), [record]);
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Old group" }));
    expect((await screen.findByRole("status")).textContent).toContain("Old group");
    expect(screen.getByRole("status").textContent).toContain("no longer");
  });
});

describe("R17-18/19/31: report state and pathway filters, and a market range's record", () => {
  const data = () => {
    const base = build(["a", "b"], []);
    const [a, b] = base.issuers;
    if (!a?.runs[0] || !b?.runs[0]) throw new Error("the fixture lacks its runs");
    return {
      ...base,
      issuers: [
        {
          ...a,
          runs: [
            {
              ...a.runs[0],
              pathway: "credit_snapshot",
              pathwayTitle: "Credit Snapshot",
              state: "Delivered" as const,
            },
          ],
        },
        {
          ...b,
          runs: [
            {
              ...b.runs[0],
              pathway: "lite_credit_assessment",
              pathwayTitle: "Lite Credit Assessment",
              state: "Partial" as const,
            },
          ],
        },
      ],
    };
  };
  const save = async (posts: Posted[]) => {
    fireEvent.change(screen.getByLabelText("Name for this screen"), { target: { value: "S" } });
    fireEvent.click(screen.getByRole("button", { name: "Save screen" }));
    await waitFor(() => {
      expect(posts).toHaveLength(1);
    });
    return posts[0]?.body as { filters: Record<string, unknown> };
  };

  it("offers the Library's state words and filters on the run's state", async () => {
    serve(data());
    render(<Coverage />);
    await rowOf("Issuer A");
    expect(screen.queryByRole("button", { name: "Complete" })).toBeNull();
    for (const word of ["Delivered", "Partial", "Test preview"]) {
      expect(screen.getByRole("button", { name: word })).toBeTruthy();
    }
    fireEvent.click(screen.getByRole("button", { name: "Delivered" }));
    expect(screen.getByRole("link", { name: "Issuer A" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Issuer B" })).toBeNull();
  });

  it("shows the pathway's title as the filter and filters on it", async () => {
    serve(data());
    render(<Coverage />);
    await rowOf("Issuer A");
    fireEvent.click(screen.getByRole("button", { name: "Lite Credit Assessment" }));
    expect(screen.queryByRole("link", { name: "Issuer A" })).toBeNull();
    expect(screen.getByRole("link", { name: "Issuer B" })).toBeTruthy();
  });

  it("saves the pathway's id, not its title", async () => {
    const posts = serve(data());
    render(<Coverage />);
    await rowOf("Issuer A");
    fireEvent.click(screen.getByRole("button", { name: "Lite Credit Assessment" }));
    const { filters } = await save(posts);
    expect(filters.pathway).toEqual(["lite_credit_assessment"]);
  });

  it("saves the state word", async () => {
    const posts = serve(data());
    render(<Coverage />);
    await rowOf("Issuer A");
    fireEvent.click(screen.getByRole("button", { name: "Partial" }));
    const { filters } = await save(posts);
    expect(filters.state).toEqual(["Partial"]);
  });

  it("saves a market range without a unit and notifications without levels", async () => {
    const posts = serve(data());
    render(<Coverage />);
    await rowOf("Issuer A");
    fireEvent.change(screen.getByLabelText(/^3Y DM.* minimum$/), { target: { value: "100" } });
    const body = (await save(posts)) as {
      filters: { ranges: Record<string, unknown> };
      notify: { levels: unknown[] };
    };
    expect(body.filters.ranges).toEqual({ dm: { min: "100", max: null } });
    expect(body.notify.levels).toEqual([]);
  });
});

describe("R16-11: below 1440 the drawer takes focus, closes on Escape and gives focus back", () => {
  it("moves focus to the panel's heading on open", async () => {
    stubWidth(true);
    serve(build(["a", "b"], []));
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Issuer A panel" }));
    const panel = await screen.findByLabelText("Issuer A panel");
    await waitFor(() => {
      expect(document.activeElement).toBe(within(panel).getByRole("heading", { name: "Issuer A" }));
    });
  });

  it("closes on Escape and gives focus back to the row's button", async () => {
    stubWidth(true);
    serve(build(["a", "b"], []));
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Issuer A panel" }));
    await screen.findByLabelText("Issuer A panel");
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    expect(screen.queryByLabelText("Issuer A panel")).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Open Issuer A panel" }),
    );
  });

  it("gives focus back to the row's button when the close button is used", async () => {
    stubWidth(true);
    serve(build(["a", "b"], []));
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Issuer B panel" }));
    fireEvent.click(await screen.findByRole("button", { name: "Close panel" }));
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Open Issuer B panel" }),
    );
  });

  it("takes focus to its heading but does not close on Escape where the panel is a column (1440 and over)", async () => {
    stubWidth(false);
    serve(build(["a", "b"], []));
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Issuer A panel" }));
    const panel = await screen.findByRole("complementary", { name: "Issuer A panel" });
    // R16-23 (critique M6): opening the column moves focus to its heading; it was left on the row's button.
    expect(document.activeElement).toBe(within(panel).getByRole("heading", { level: 2 }));
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(screen.getByRole("complementary", { name: "Issuer A panel" })).toBeTruthy();
  });
});

describe("R16-14: below 1440 the drawer is a modal dialog; at 1440 and over it is a column", () => {
  const FOCUSABLE = "a[href], button, input, select, textarea, summary, [tabindex]";

  it("is a named modal dialog and leaves nothing outside it reachable by Tab or Shift+Tab", async () => {
    stubWidth(true);
    serve(build(["a", "b"], []));
    const { container } = render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Issuer A panel" }));
    const panel = await screen.findByRole("dialog", { name: "Issuer A panel" });
    expect(panel.getAttribute("aria-modal")).toBe("true");
    expect(panel.closest("[inert]")).toBeNull();
    const outside = [...container.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
      (node) => !panel.contains(node),
    );
    expect(outside.length).toBeGreaterThan(0);
    for (const node of outside) expect(node.closest("[inert]")).not.toBeNull();
    // the rows' buttons, which Shift+Tab from the heading used to reach
    expect(outside.some((node) => node.hasAttribute("data-open-panel"))).toBe(true);
  });

  it("makes the page reachable again when the drawer closes", async () => {
    stubWidth(true);
    serve(build(["a", "b"], []));
    const { container } = render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Issuer A panel" }));
    fireEvent.click(await screen.findByRole("button", { name: "Close panel" }));
    expect(container.querySelector("[inert]")).toBeNull();
  });

  it("at 1440 and over is a side column: no dialog role, nothing inert", async () => {
    stubWidth(false);
    serve(build(["a", "b"], []));
    const { container } = render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Issuer A panel" }));
    const panel = await screen.findByRole("complementary", { name: "Issuer A panel" });
    expect(panel.getAttribute("role")).toBeNull();
    expect(panel.getAttribute("aria-modal")).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(container.querySelector("[inert]")).toBeNull();
  });
});

describe("R16-14 (third round): the drawer hands focus on in a browser, has a backdrop and is named by its heading", () => {
  const openA = async () => {
    focusIgnoresInert();
    const result = render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Issuer A panel" }));
    const dialog = await screen.findByRole("dialog", { name: "Issuer A panel" });
    return { ...result, dialog };
  };
  const opener = () => screen.getByRole("button", { name: "Open Issuer A panel" });
  const closers: [string, () => void][] = [
    [
      "the Close button",
      () => fireEvent.click(screen.getByRole("button", { name: "Close panel" })),
    ],
    ["Escape", () => fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" })],
    [
      "a click on the backdrop",
      () => fireEvent.click(document.querySelector(".cs-cov-backdrop") as Element),
    ],
    [
      "Cmd+K",
      () => fireEvent.keyDown(document.activeElement ?? document.body, { key: "k", metaKey: true }),
    ],
    [
      "Ctrl+K",
      () => fireEvent.keyDown(document.activeElement ?? document.body, { key: "k", ctrlKey: true }),
    ],
  ];

  it.each(closers)(
    "%s closes the drawer, releases the page and leaves focus on the row's button",
    async (_name, close) => {
      stubWidth(true);
      serve(build(["a", "b"], []));
      const { container } = await openA();
      close();
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(container.ownerDocument.querySelector("[inert]")).toBeNull();
      expect(document.activeElement).toBe(opener());
    },
  );

  it("moves focus to the heading when the window narrows across 1440 with the panel open", async () => {
    const resize = stubWidth(false);
    serve(build(["a", "b"], []));
    focusIgnoresInert();
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Issuer A panel" }));
    await screen.findByRole("complementary", { name: "Issuer A panel" });
    opener().focus();
    expect(document.activeElement).toBe(opener());
    resize(true);
    const dialog = await screen.findByRole("dialog", { name: "Issuer A panel" });
    expect(document.activeElement).toBe(within(dialog).getByRole("heading", { name: "Issuer A" }));
  });

  it("widening to 1440 with the drawer open releases the page and does not steal focus back to the row", async () => {
    const resize = stubWidth(true);
    serve(build(["a", "b"], []));
    const { container, dialog } = await openA();
    const heading = within(dialog).getByRole("heading", { name: "Issuer A" });
    resize(false);
    expect(container.ownerDocument.querySelector("[inert]")).toBeNull();
    expect(document.activeElement).toBe(heading);
  });

  it("has one backdrop below 1440, outside the inert part and hidden from assistive technology", async () => {
    stubWidth(true);
    serve(build(["a", "b"], []));
    await openA();
    const backdrops = document.querySelectorAll(".cs-cov-backdrop");
    expect(backdrops).toHaveLength(1);
    const [backdrop] = backdrops;
    expect(backdrop?.closest("[inert]")).toBeNull();
    expect(backdrop?.getAttribute("aria-hidden")).toBe("true");
  });

  it("has no backdrop at 1440 and over", async () => {
    stubWidth(false);
    serve(build(["a", "b"], []));
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Issuer A panel" }));
    await screen.findByRole("complementary", { name: "Issuer A panel" });
    expect(document.querySelector(".cs-cov-backdrop")).toBeNull();
  });

  it("names the dialog by its heading, with the hidden word panel after it", async () => {
    stubWidth(true);
    serve(build(["a", "b"], []));
    const { dialog } = await openA();
    const heading = within(dialog).getByRole("heading", { name: "Issuer A" });
    expect(dialog.getAttribute("aria-labelledby")?.split(" ")).toContain(heading.id);
    expect(dialog.getAttribute("aria-label")).toBeNull();
    expect(screen.getByRole("dialog", { name: "Issuer A panel" })).toBe(dialog);
  });

  it("at 1440 and over: Close returns focus to the row's button; Escape and Cmd+K leave the column open", async () => {
    stubWidth(false);
    serve(build(["a", "b"], []));
    focusIgnoresInert();
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Open Issuer A panel" }));
    await screen.findByRole("complementary", { name: "Issuer A panel" });
    fireEvent.keyDown(document.body, { key: "Escape" });
    fireEvent.keyDown(document.body, { key: "k", metaKey: true });
    expect(screen.getByRole("complementary", { name: "Issuer A panel" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Close panel" }));
    expect(screen.queryByRole("complementary", { name: "Issuer A panel" })).toBeNull();
    expect(document.activeElement).toBe(opener());
  });
});

describe("R16-15/16: a Δ cell is computed from named figures and its column sorts on what it draws", () => {
  const revenue = () =>
    build(
      ["a", "b", "c"],
      [
        fact("a", REVENUE, "100", "US$m", "FY2023", null),
        fact("a", REVENUE, "120", "US$m", "FY2024"),
        fact("b", REVENUE, "1000", "US$m", "FY2023", null),
        fact("b", REVENUE, "1050", "US$m", "FY2024"),
        fact("c", REVENUE, "10", "EUR millions", "FY2023", null),
        fact("c", REVENUE, "30", "EUR millions", "FY2024"),
      ],
    );

  it("labels the Δ cell computed, with both figures in the title and for a screen reader", async () => {
    serve(build(["a"], [fact("a", NET, "5.00", "x", "FY2023", null), fact("a", NET, "4.50", "x")]));
    render(<Coverage />);
    const row = await rowOf("Issuer A");
    const headers = screen.getAllByRole("columnheader").map((item) => item.textContent);
    const cell = cellsOf(row)[
      headers.findIndex((item) => item.startsWith("Δ Net lev YoY"))
    ] as HTMLElement;
    const words = "computed from FY24 4.50x and FY23 5.00x";
    expect(cell.querySelector("[title]")?.getAttribute("title")).toContain(words);
    expect(cell.textContent).toContain(words);
    expect(within(cell).getByText(/^c$/, { selector: "sup" })).toBeTruthy();
  });

  it("explains Δ once, in the legend", async () => {
    serve(revenue());
    render(<Coverage />);
    await rowOf("Issuer A");
    const text = document.body.textContent;
    expect(text.split("Δ = the change from a year earlier").length - 1).toBe(1);
  });

  it("sorts the Δ revenue YoY header by growth: +5.0%, +20.0%, then the other currency", async () => {
    serve(revenue());
    render(<Coverage />);
    fireEvent.click(await screen.findByText("Columns"));
    fireEvent.click(screen.getByRole("checkbox", { name: "Δ revenue YoY" }));
    fireEvent.click(screen.getByRole("button", { name: /^Δ revenue YoY/ }));
    const names = screen
      .getAllByRole("link")
      .map((item) => item.textContent)
      .filter((text) => text.startsWith("Issuer"));
    expect(names).toEqual(["Issuer B", "Issuer A", "Issuer C"]);
  });
});

describe("B5: the scatter caption counts what it plots, what is in another unit and what has no figure", () => {
  it("says 3 of 4 have both figures, 2 plotted, 1 in another unit, 1 missing a figure", async () => {
    const dm = (text: string) => ({ dm: { text, unit: "bps" } });
    serve(
      build(
        ["a", "b", "c", "d"],
        [fact("a", NET, "4.00", "x"), fact("b", NET, "5.00", "x"), fact("c", NET, "6.00", "times")],
        {
          instruments: [
            instrument("a", 1, dm("200")),
            instrument("b", 2, dm("300")),
            instrument("c", 3, dm("400")),
            instrument("d", 4, dm("500")),
          ],
        },
      ),
    );
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Scatter" }));
    expect(
      await screen.findByText(
        // R16-22: with fewer than three plotted points the caption also says why no plot is drawn.
        "3 of 4 issuers have both figures; 2 plotted, 1 in another unit; 1 missing a figure; a scatter needs three",
      ),
    ).toBeTruthy();
  });
});

describe("B6: one agency's chips follow its scale", () => {
  it("lists Moody's Ba1, Ba3, B1, B3", async () => {
    const moodys = (symbol: string) =>
      rating("B", "B", [{ agency: "Moody's", rating: symbol, date: "2026-11-30" }]);
    serve(
      build(["a", "b", "c", "d"], [], {
        ratings: { a: moodys("B1"), b: moodys("Ba1"), c: moodys("B3"), d: moodys("Ba3") },
      }),
    );
    render(<Coverage />);
    fireEvent.change(await screen.findByLabelText("Rating basis"), { target: { value: "moodys" } });
    const chips = within(screen.getByRole("group", { name: "Rating" })).getAllByRole("button");
    expect(chips.map((item) => item.textContent)).toEqual(["Ba1", "Ba3", "B1", "B3"]);
  });
});

describe("B7: Trend opens on the most common unit", () => {
  it("draws the three US$m issuers, not the one in EUR m", async () => {
    serve(
      build(
        ["a", "b", "c", "d"],
        [
          fact("a", REVENUE, "100", "US$m"),
          fact("b", REVENUE, "200", "US$m"),
          fact("c", REVENUE, "300", "US$m"),
          fact("d", REVENUE, "400", "EUR m"),
        ],
      ),
    );
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Trend" }));
    fireEvent.change(await screen.findByLabelText("Measure"), { target: { value: REVENUE } });
    const panels = screen
      .getAllByRole("img")
      .map((item) => item.getAttribute("aria-label") ?? "")
      .filter((label) => label.includes("revenue"));
    expect(panels.map((label) => label.split(",")[0])).toEqual([
      "Issuer A",
      "Issuer B",
      "Issuer C",
    ]);
  });
});
