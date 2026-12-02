// R16 fix round (Impeccable critique R16-17..24 and pre-merge R16-26..29). Every expected value is
// written by hand from the rulings in the slice brief; none is read from the production code.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Coverage } from "./Coverage";
import type { Coverage as Data, Fact } from "./coverageData";
import { build, fact, instrument, NET, type Options } from "./coverage/replyFixture";

type Issuer = Data["issuers"][number];

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
});

function serve(body: Data, screens: unknown = null) {
  vi.stubGlobal(
    "fetch",
    vi.fn((address: string) =>
      Promise.resolve(
        address.includes("/connected/screens")
          ? screens === null
            ? new Response("{}", { status: 404 })
            : new Response(JSON.stringify({ screens }), { status: 200 })
          : new Response(JSON.stringify(body), { status: 200 }),
      ),
    ),
  );
}

const rowOf = async (name: string) =>
  (await screen.findByRole("link", { name })).closest("tr") as HTMLElement;
const cellsOf = (row: HTMLElement) => within(row).getAllByRole("cell");
/** Default columns: Issuer, Index rtg, Sector, 3Y DM, Net lev, Int cover, Liquidity, Δ, News. */
const COL = { dm: 3, net: 4, delta: 7, news: 8 } as const;
const dm = (text: string) => ({ dm: { text, unit: "bps" } });
const visible = (node: Element) => {
  const copy = node.cloneNode(true) as Element;
  copy.querySelectorAll(".sr-only").forEach((hidden) => {
    hidden.remove();
  });
  return copy.textContent;
};
const withIssuer = (data: Data, key: string, over: Partial<Issuer>): Data => ({
  ...data,
  issuers: data.issuers.map((issuer) => (issuer.key === key ? { ...issuer, ...over } : issuer)),
});

describe("R16-18: hollow marks for the median, filled marks for change only", () => {
  const marks = (row: HTMLElement, at: number) =>
    [...(cellsOf(row)[at]?.querySelectorAll(".cs-cov-position [aria-hidden]") ?? [])].map(
      (node) => node.textContent,
    );

  it("a figure below, at and above the group median draws ▽, ○ and △", async () => {
    serve(
      build(
        ["a", "b", "c"],
        [fact("a", NET, "4.00", "x"), fact("b", NET, "5.00", "x"), fact("c", NET, "6.00", "x")],
      ),
    );
    render(<Coverage />);
    expect(marks(await rowOf("Issuer A"), COL.net)).toEqual(["▽"]);
    expect(marks(await rowOf("Issuer B"), COL.net)).toEqual(["○"]);
    expect(marks(await rowOf("Issuer C"), COL.net)).toEqual(["△"]);
  });

  it("the 3Y DM mark against its market group is hollow too", async () => {
    const options: Options = {
      instruments: [
        instrument("a", 1, dm("100")),
        instrument("b", 2, dm("110")),
        instrument("c", 3, dm("120")),
      ],
    };
    serve(build(["a", "b", "c"], [], options));
    render(<Coverage />);
    expect(marks(await rowOf("Issuer A"), COL.dm)).toEqual(["▽"]);
    expect(marks(await rowOf("Issuer B"), COL.dm)).toEqual(["○"]);
    expect(marks(await rowOf("Issuer C"), COL.dm)).toEqual(["△"]);
  });

  it("the Δ column keeps the filled arrows", async () => {
    serve(build(["a"], [fact("a", NET, "5.00", "x", "FY2023", null), fact("a", NET, "4.50", "x")]));
    render(<Coverage />);
    expect(
      cellsOf(await rowOf("Issuer A"))[COL.delta]?.querySelector("[aria-hidden]")?.textContent,
    ).toBe("▼");
  });
});

describe("R16-24: numeric, Δ, date and agency cells do not wrap; Δ cells drop YoY", () => {
  it("the Δ cell shows no YoY, the column header carries it, the screen-reader text is unchanged", async () => {
    serve(build(["a"], [fact("a", NET, "5.00", "x", "FY2023", null), fact("a", NET, "4.50", "x")]));
    render(<Coverage />);
    const cell = cellsOf(await rowOf("Issuer A"))[COL.delta] as HTMLElement;
    expect(visible(cell)).not.toContain("YoY");
    expect(visible(cell)).toContain("(0.50x)");
    expect(cell.textContent).toContain("(0.50x) YoY");
    expect(screen.getByRole("columnheader", { name: /Δ Net lev YoY/ })).toBeTruthy();
  });
});

describe("R16-19 / L-c: one reason for a missing figure on the grid and the panel", () => {
  const gap = (issuer: string): Fact => ({
    ...fact(issuer, NET, "–", "x"),
    gap: true,
    at: null,
    reason: "not disclosed",
  });
  const data = (): Data => {
    let built = build(
      ["a", "b", "c", "d", "e", "f"],
      [
        fact("a", NET, "4.00", "x"),
        // b states net leverage, but in another period group only.
        fact("b", NET, "5.00", "x", "FY2023", "FY/2023-Q3"),
        gap("f"),
      ],
    );
    built = withIssuer(built, "c", { typed: { "CP-1": { state: "not in this run" } } });
    built = withIssuer(built, "d", { typed: { "CP-1": { state: "not in pathway" } } });
    built = withIssuer(built, "e", {
      typed: { "CP-1": { state: "unreadable", reason: "line 3 is not in its shape" } },
    });
    return built;
  };
  const why = (cell: HTMLElement | undefined) => {
    const node = cell?.querySelector("[title]");
    return {
      title: node?.getAttribute("title"),
      reader: node?.querySelector(".sr-only")?.textContent,
    };
  };

  it("says no figure in this period group where the issuer states the field elsewhere", async () => {
    serve(data());
    render(<Coverage />);
    expect(why(cellsOf(await rowOf("Issuer B"))[COL.net])).toEqual({
      title: "no figure in this period group",
      reader: "no figure in this period group",
    });
  });

  it("uses the typed-state words only where the issuer has no figure in any group", async () => {
    serve(data());
    render(<Coverage />);
    expect(why(cellsOf(await rowOf("Issuer C"))[COL.net]).title).toBe("not in this run");
    expect(why(cellsOf(await rowOf("Issuer D"))[COL.net]).title).toBe("not in pathway");
    expect(why(cellsOf(await rowOf("Issuer E"))[COL.net])).toEqual({
      title: "unreadable: line 3 is not in its shape",
      reader: "unreadable: line 3 is not in its shape",
    });
  });

  it("gives a typed gap's stated reason as the cell's title and screen-reader text", async () => {
    serve(data());
    render(<Coverage />);
    const cell = cellsOf(await rowOf("Issuer F"))[COL.net];
    expect(visible(cell as HTMLElement)).toBe("–");
    expect(why(cell)).toEqual({ title: "not disclosed", reader: "not disclosed" });
  });

  it("the panel gives the same reason as the grid", async () => {
    const netLine = async (key: string) => {
      window.history.replaceState(null, "", `/coverage?issuer=${key}`);
      render(<Coverage />);
      const panel = within(
        await screen.findByRole("complementary", { name: `Issuer ${key.toUpperCase()} panel` }),
      );
      const line = panel
        .getByRole("region", { name: "Figures against the group" })
        .querySelector("li");
      cleanup();
      return line?.textContent;
    };
    serve(data());
    expect(await netLine("b")).toBe("net leverage–No figure in this period group.");
    expect(await netLine("c")).toBe("net leverage–Not in this run.");
    expect(await netLine("e")).toBe("net leverage–Unreadable: line 3 is not in its shape.");
  });
});

describe("R16-20 / R16-27 / L-a: the legend is a key strip", () => {
  it("is one item per key, each line at most 72 characters, no prose paragraph", async () => {
    serve(build(["a"], [fact("a", NET, "4.00", "x")]));
    render(<Coverage />);
    await rowOf("Issuer A");
    const legend = document.querySelector(".cs-cov-legend") as HTMLElement;
    expect(legend.tagName).toBe("UL");
    expect(legend.querySelector("p")).toBeNull();
    const items = [...legend.querySelectorAll("li")].map((item) => item.textContent);
    expect(items.length).toBeGreaterThanOrEqual(6);
    for (const item of items) expect(item.length).toBeLessThanOrEqual(72);
  });

  it("names the warm and hot bands (leverage, cover, FCF / debt), the median marks, c and Δ", async () => {
    serve(build(["a"], [fact("a", NET, "4.00", "x")]));
    render(<Coverage />);
    await rowOf("Issuer A");
    const items = [...document.querySelectorAll(".cs-cov-legend li")].map(
      (item) => item.textContent,
    );
    const warm = items.find((item) => item.startsWith("warm")) ?? "";
    const hot = items.find((item) => item.startsWith("hot")) ?? "";
    expect(warm).toMatch(/leverage from 5\.50x/);
    expect(warm).toMatch(/cover under 2\.50x/);
    expect(warm).toMatch(/FCF \/ debt under 5/);
    expect(hot).toMatch(/leverage from 7\.00x/);
    expect(hot).toMatch(/cover under 2\.00x/);
    expect(hot).toMatch(/FCF \/ debt under 0/);
    expect(
      items.some((item) => item.includes("△") && item.includes("▽") && item.includes("○")),
    ).toBe(true);
    const filled = items.filter((item) => /[▲▼]/u.test(item));
    expect(filled).toHaveLength(1);
    expect(filled[0]).toMatch(/^▲ ▼ ● mark a Δ only/);
    expect(filled[0]).toMatch(/● no change/);
    const change = items.find((item) => item.startsWith("Δ = ")) ?? "";
    expect(change).toMatch(/green better/);
    // R16 re-critique L2: the worse colour is named as drawn (DESIGN.md: red-orange, drawn orange).
    expect(change).toMatch(/orange worse/);
    expect(change).not.toMatch(/red worse/);
    expect(items.some((item) => item.startsWith("c ") && item.includes("computed"))).toBe(true);
  });
});

describe("R16-22: a scatter of fewer than three points is a figure, not a chart", () => {
  const two = () =>
    build(["a", "b"], [fact("a", NET, "4.00", "x"), fact("b", NET, "5.00", "x")], {
      instruments: [instrument("a", 1, dm("200")), instrument("b", 2, dm("300"))],
    });

  it("draws the table, no plot and no fitted line, and says why", async () => {
    serve(two());
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Scatter" }));
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.queryByRole("checkbox", { name: "Fitted line" })).toBeNull();
    expect(screen.getByText("2 issuers have both figures; a scatter needs three")).toBeTruthy();
    const table = within(screen.getByRole("region", { name: "Scatter table" }));
    expect(table.getByText("Issuer A")).toBeVisible();
    expect(table.getByText("4.00x")).toBeVisible();
    expect(table.getByText("300bps")).toBeVisible();
  });

  it("three points are still plotted", async () => {
    serve(
      build(
        ["a", "b", "c"],
        [fact("a", NET, "4.00", "x"), fact("b", NET, "5.00", "x"), fact("c", NET, "6.00", "x")],
        {
          instruments: [
            instrument("a", 1, dm("200")),
            instrument("b", 2, dm("300")),
            instrument("c", 3, dm("250")),
          ],
        },
      ),
    );
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Scatter" }));
    expect(screen.getByRole("img")).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: "Fitted line" })).toBeTruthy();
  });
});

describe("L4: R² always shows two places", () => {
  it("a line with no slope reads 0.00", async () => {
    const ys = ["100", "200", "300", "200", "100"];
    serve(
      build(
        ["a", "b", "c", "d", "e"],
        ["a", "b", "c", "d", "e"].map((key, at) => fact(key, NET, String(at + 1), "x")),
        {
          instruments: ys.map((text, at) =>
            instrument(["a", "b", "c", "d", "e"][at] ?? "", at + 1, dm(text)),
          ),
        },
      ),
    );
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Scatter" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Fitted line" }));
    expect(screen.getByText(/fitted line, computed/).parentElement?.textContent).toContain(
      "R² 0.00",
    );
  });
});

describe("L1: an applied saved screen's chip is pressed", () => {
  const record = {
    id: "1",
    name: "Stressed",
    owner: "u",
    shared: false,
    deskDefault: false,
    view: "scatter",
    periodGroup: null,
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

  it("is aria-pressed once applied, and not before", async () => {
    serve(build(["a"], [fact("a", NET, "4.00", "x")]), [record]);
    render(<Coverage />);
    const chip = await screen.findByRole("button", { name: "Stressed" });
    expect(chip.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(chip);
    expect(screen.getByRole("button", { name: "Stressed" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
    // The page no longer shows exactly that screen once the reader changes the view.
    fireEvent.click(screen.getByRole("button", { name: "Grid" }));
    expect(screen.getByRole("button", { name: "Stressed" }).getAttribute("aria-pressed")).toBe(
      "false",
    );
  });
});

describe("R16-21: trend lines are solid", () => {
  it("draws the connecting line with the trend class, not the dashed fitted-line class", async () => {
    // R16-36: a line needs three points; two are drawn as figures.
    serve(
      build(
        ["a"],
        [
          fact("a", NET, "5.00", "x", "FY2022", null),
          fact("a", NET, "4.80", "x", "FY2023", null),
          fact("a", NET, "4.50", "x"),
        ],
      ),
    );
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Trend" }));
    const line = document.querySelector("polyline");
    expect(line?.getAttribute("class")).toBe("cs-cov-trend");
  });
});

describe("R16-23: at 1440 and wider, opening the panel moves focus to its heading", () => {
  it("moves focus on click, does not trap or inert the page, ignores Escape, returns on Close", async () => {
    serve(build(["a", "b"], [fact("a", NET, "4.00", "x"), fact("b", NET, "5.00", "x")]));
    render(<Coverage />);
    const opener = await screen.findByRole("button", { name: "Open Issuer A panel" });
    opener.focus();
    fireEvent.click(opener);
    const panel = await screen.findByRole("complementary", { name: "Issuer A panel" });
    const heading = within(panel).getByRole("heading", { level: 2 });
    await waitFor(() => {
      expect(document.activeElement).toBe(heading);
    });
    expect(panel.getAttribute("aria-modal")).toBeNull();
    expect(document.querySelector("[inert]")).toBeNull();
    expect(document.querySelector(".cs-cov-backdrop")).toBeNull();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("complementary", { name: "Issuer A panel" })).not.toBeNull();
    fireEvent.click(within(panel).getByRole("button", { name: "Close panel" }));
    await waitFor(() => {
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: "Open Issuer A panel" }),
      );
    });
  });
});

describe("R16-26: the Signal channel link leaves Coverage for Signal", () => {
  it("links to /signal plus the reply's channel hash path", async () => {
    const story = { headline: "A story", date: "2026-11-30", kind: "news", id: 41 };
    serve({
      ...build(["a"], [fact("a", NET, "4.00", "x")]),
      news: {
        a: {
          count7d: 1,
          flag: null,
          latest: story,
          stories: [story],
          recent: [story],
          channel: "#/signal/main/issuer/7",
        },
      },
    } as Data);
    window.history.replaceState(null, "", "/coverage?issuer=a");
    render(<Coverage />);
    const panel = within(await screen.findByRole("complementary", { name: "Issuer A panel" }));
    expect(panel.getByRole("link", { name: "Open the Signal channel" }).getAttribute("href")).toBe(
      "/signal#/signal/main/issuer/7",
    );
  });
});

describe("R16-28: a peer's basis tag is true", () => {
  const peers = (own: string | null): NonNullable<Options["peers"]> => ({
    "FY/2024-Q3": {
      a: {
        computed: true,
        fewer: false,
        netLeverage: own,
        peers: [
          {
            issuer: "b",
            name: "Issuer B",
            named: false,
            netLeverage: own === null ? null : "4.10",
          },
        ],
      },
    },
  });
  const tagsFor = async (own: string | null, sectors: Options["sectors"]) => {
    serve(
      build(
        ["a", "b"],
        own === null ? [] : [fact("a", NET, own, "x"), fact("b", NET, "4.10", "x")],
        {
          peers: peers(own),
          sectors,
        },
      ),
    );
    window.history.replaceState(null, "", "/coverage?issuer=a");
    render(<Coverage />);
    const panel = within(await screen.findByRole("complementary", { name: "Issuer A panel" }));
    const list = panel.getByRole("region", { name: "Nearest peers" });
    return [...list.querySelectorAll("li span.rounded-ds-sm")].map((node) => node.textContent);
  };

  it("says closest net leverage only when the issuer states a net leverage", async () => {
    expect(await tagsFor("4.00", { a: "Retail", b: "Aerospace" })).toEqual([
      "closest net leverage",
    ]);
  });

  it("says same period group when the issuer states none and nothing else is shared", async () => {
    expect(await tagsFor(null, { a: "Retail", b: "Aerospace" })).toEqual(["same period group"]);
  });

  it("says same sector, as the service ordered, when the issuer states no net leverage", async () => {
    expect(await tagsFor(null, { a: "Aerospace", b: "Aerospace" })).toEqual(["same sector"]);
  });
});

describe("R16-29 / R16-33: a news failure is drawn", () => {
  const failed = (): Data => ({
    ...build(["a"], [fact("a", NET, "4.00", "x")]),
    newsError: "news unavailable",
  });

  // R16-33 (supersedes the "–" the R16-29 round drew): the cell says "unavailable" in the tertiary
  // text colour, and the page notice is the stale pill's style with the ruled words.
  it("shows a page notice, marks the News cell, and says so in the panel", async () => {
    serve(failed());
    render(<Coverage />);
    const cell = cellsOf(await rowOf("Issuer A"))[COL.news] as HTMLElement;
    const notice = screen
      .getAllByRole("status")
      .find((node) => node.textContent.includes("News unavailable"));
    expect(notice?.textContent).toBe("News unavailable: News column and 7-day filter off");
    expect(notice?.querySelector(".cs-cov-stale")).not.toBeNull();
    expect(cell.textContent).toBe("unavailable");
    expect(cell.querySelector(".text-text-tertiary")?.textContent).toBe("unavailable");
    const mark = cell.querySelector("[title]");
    expect(mark?.getAttribute("title")).toBe("news unavailable");
    expect(mark?.getAttribute("aria-label")).toBe("news unavailable");
    fireEvent.click(screen.getByRole("button", { name: "Open Issuer A panel" }));
    const panel = within(await screen.findByRole("complementary", { name: "Issuer A panel" }));
    expect(
      within(panel.getByRole("region", { name: "Latest stories" })).getByText("news unavailable"),
    ).toBeTruthy();
  });

  it("disables the last-7-days filter with that note rather than dropping issuers", async () => {
    serve(failed());
    render(<Coverage />);
    await rowOf("Issuer A");
    const box = screen.getByRole("checkbox", { name: /Stories in the last 7 days/ });
    expect((box as HTMLInputElement).disabled).toBe(true);
    expect(box.closest("fieldset, nav, div")?.textContent).toContain("news unavailable");
  });

  // R16-29 re-review (rr/r29_saved_news7d.probe): a saved screen holding news7d is ignored while newsError is set.
  it("applies a saved screen that holds the 7-day filter without dropping an issuer", async () => {
    const record = {
      id: "1",
      name: "With news",
      owner: "u",
      shared: false,
      deskDefault: false,
      view: "grid",
      periodGroup: null,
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
        news7d: true,
      },
      notify: { membership: false, levels: [], news: false },
    };
    serve(
      {
        ...build(["a", "b"], [fact("a", NET, "4.00", "x"), fact("b", NET, "5.00", "x")]),
        newsError: "news unavailable",
      },
      [record],
    );
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "With news" }));
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", { name: /Stories in the last 7 days/ })
        .disabled,
    ).toBe(true);
    expect(screen.getByText("2 of 2 issuers")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Issuer A" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Issuer B" })).toBeTruthy();
  });
});

describe("R16-34: the open-panel control lives in the pinned Issuer cell", () => {
  it("is in the Issuer cell, keeps data-open-panel, and leaves no Details column", async () => {
    serve(build(["a", "b"], [fact("a", NET, "4.00", "x"), fact("b", NET, "5.00", "x")]));
    render(<Coverage />);
    const row = await rowOf("Issuer A");
    const opener = within(cellsOf(row)[0] as HTMLElement).getByRole("button", {
      name: "Open Issuer A panel",
    });
    expect(opener.getAttribute("data-open-panel")).toBe("a");
    // Issuer, Index rtg, Sector, 3Y DM, Net lev, Int cover, Liquidity, Δ, News: nine cells, no tenth.
    expect(cellsOf(row)).toHaveLength(9);
    expect(screen.getAllByRole("columnheader")).toHaveLength(9);
    expect(screen.queryByRole("columnheader", { name: "Details" })).toBeNull();
  });

  it("clicking it opens the panel once, without the row's own click opening a second", async () => {
    serve(build(["a", "b"], [fact("a", NET, "4.00", "x"), fact("b", NET, "5.00", "x")]));
    render(<Coverage />);
    const row = await rowOf("Issuer B");
    fireEvent.click(within(row).getByRole("button", { name: "Open Issuer B panel" }));
    expect(await screen.findByRole("complementary", { name: "Issuer B panel" })).toBeTruthy();
    expect(screen.queryByRole("complementary", { name: "Issuer A panel" })).toBeNull();
  });
});

describe("R16-35: the 3Y DM line gives the real reason", () => {
  const MISSING_TENOR = "No 3–5 year instrument for this issuer.";
  const SMALL_GROUP = "No market group of three to compare with.";
  const reason = async () => {
    const panel = within(await screen.findByRole("complementary", { name: "Issuer A panel" }));
    const line = panel.getByText("3Y DM").closest("li") as HTMLElement;
    return {
      value: line.querySelector(".font-medium")?.textContent,
      note: line.querySelector("p")?.textContent,
    };
  };

  it("an issuer with no instrument in the 3–5 year bucket is told so, in the panel and the grid cell", async () => {
    serve(
      build(["a", "b", "c"], [], {
        instruments: [
          instrument("a", 1, { tenor: "7 to 10 years", ...dm("100") }),
          instrument("b", 2, dm("110")),
          instrument("c", 3, dm("120")),
        ],
      }),
    );
    render(<Coverage />);
    const row = await rowOf("Issuer A");
    const cell = cellsOf(row)[COL.dm] as HTMLElement;
    expect(visible(cell)).toBe("–");
    expect(cell.querySelector("[title]")?.getAttribute("title")).toBe(MISSING_TENOR);
    expect(cell.textContent).toContain(MISSING_TENOR);
    fireEvent.click(within(row).getByRole("button", { name: "Open Issuer A panel" }));
    expect(await reason()).toEqual({ value: "–", note: MISSING_TENOR });
  });

  it("an issuer whose market group is under three is told that, in the panel and the grid cell", async () => {
    serve(
      build(["a", "b"], [], {
        instruments: [instrument("a", 1, dm("100")), instrument("b", 2, dm("110"))],
      }),
    );
    render(<Coverage />);
    const row = await rowOf("Issuer A");
    const cell = cellsOf(row)[COL.dm] as HTMLElement;
    expect(visible(cell)).toBe("100bps");
    expect(cell.querySelector("[title]")?.getAttribute("title")).toBe(SMALL_GROUP);
    expect(cell.textContent).toContain(SMALL_GROUP);
    fireEvent.click(within(row).getByRole("button", { name: "Open Issuer A panel" }));
    expect(await reason()).toEqual({ value: "100bps", note: SMALL_GROUP });
  });

  it("a 3–5 year instrument whose market file gives no DM is not called a small group", async () => {
    serve(
      build(["a", "b", "c"], [], {
        instruments: [
          instrument("a", 1),
          instrument("b", 2, dm("110")),
          instrument("c", 3, dm("120")),
        ],
      }),
    );
    render(<Coverage />);
    const row = await rowOf("Issuer A");
    fireEvent.click(within(row).getByRole("button", { name: "Open Issuer A panel" }));
    const { note } = await reason();
    expect(note).toBe("The market file gives no DM for this instrument.");
  });
});

describe("R16-38: the 3Y DM mark is placed over every matched instrument", () => {
  const MARK_TITLE = (move: string) => `${move} vs median of 3 (1L · 3–5y · B), computed`;
  const cohort = () => [
    instrument("n", 1, dm("140")),
    instrument("amc", 2, dm("180")),
    instrument("aap", 3, dm("202")),
  ];
  const markOf = (row: HTMLElement) =>
    cellsOf(row)[COL.dm]?.querySelector(".cs-cov-position")?.getAttribute("title");
  const panelNote = async (name: string) => {
    const panel = within(await screen.findByRole("complementary", { name: `${name} panel` }));
    return (panel.getByText("3Y DM").closest("li") as HTMLElement).querySelector("p")?.textContent;
  };

  it("a period group of two still places AMC and AAP against the median of three", async () => {
    serve(
      build(["amc", "aap"], [fact("amc", NET, "4.00", "x"), fact("aap", NET, "5.00", "x")], {
        instruments: cohort(),
      }),
    );
    render(<Coverage />);
    const amc = await rowOf("Issuer AMC");
    expect(markOf(amc)).toBe(MARK_TITLE("0bps"));
    expect(markOf(await rowOf("Issuer AAP"))).toBe(MARK_TITLE("+22bps"));
    fireEvent.click(within(amc).getByRole("button", { name: "Open Issuer AMC panel" }));
    expect(await panelNote("Issuer AMC")).toBe(MARK_TITLE("0bps"));
  });

  it("a search narrowing the grid to AMC leaves the mark over the median of three", async () => {
    serve(
      build(
        ["n", "amc", "aap"],
        [fact("n", NET, "3.00", "x"), fact("amc", NET, "4.00", "x"), fact("aap", NET, "5.00", "x")],
        {
          instruments: cohort(),
        },
      ),
    );
    render(<Coverage />);
    await rowOf("Issuer AMC");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search issuers" }), {
      target: { value: "Issuer AMC" },
    });
    await waitFor(() => {
      expect(screen.queryByRole("link", { name: "Issuer AAP" })).toBeNull();
    });
    const amc = await rowOf("Issuer AMC");
    expect(markOf(amc)).toBe(MARK_TITLE("0bps"));
    fireEvent.click(within(amc).getByRole("button", { name: "Open Issuer AMC panel" }));
    expect(await panelNote("Issuer AMC")).toBe(MARK_TITLE("0bps"));
  });
});

describe("R16-40: an issuer holding a 3–5 year instrument only below its top seniority says so", () => {
  const BELOW = "No 3–5 year instrument at its most senior seniority (1L).";
  it("grid title and panel name the seniority", async () => {
    serve(
      build(["a", "b", "c"], [], {
        instruments: [
          instrument("a", 1, { tenor: "over 5 years", ...dm("300") }),
          instrument("a", 2, { seniority: "Unsecured", seniorityGroup: "unsecured", ...dm("410") }),
          instrument("b", 3, dm("110")),
          instrument("c", 4, dm("120")),
        ],
      }),
    );
    render(<Coverage />);
    const row = await rowOf("Issuer A");
    expect(
      (cellsOf(row)[COL.dm] as HTMLElement).querySelector("[title]")?.getAttribute("title"),
    ).toBe(BELOW);
    fireEvent.click(within(row).getByRole("button", { name: "Open Issuer A panel" }));
    const panel = within(await screen.findByRole("complementary", { name: "Issuer A panel" }));
    expect(
      (panel.getByText("3Y DM").closest("li") as HTMLElement).querySelector("p")?.textContent,
    ).toBe(BELOW);
  });
});

describe("R16-41: no 3Y reason is claimed about an issuer when no market was read", () => {
  const states: [string, (data: Data) => Data, string][] = [
    ["market null", (data) => ({ ...data, market: null }), "Market data is not set up."],
    [
      "readAt null",
      (data) => ({
        ...data,
        market: { ...(data.market as NonNullable<Data["market"]>), readAt: null, instruments: [] },
      }),
      "Market file not read yet.",
    ],
    [
      "marketError",
      (data) => ({ ...data, market: null, marketError: "market data unavailable" }),
      "market data unavailable",
    ],
  ];
  it.each(states)("%s: the grid title and the panel say %#", async (_name, shape, words) => {
    serve(shape(build(["a", "b", "c"], [fact("a", NET, "4.00", "x")])));
    render(<Coverage />);
    const row = await rowOf("Issuer A");
    expect(
      (cellsOf(row)[COL.dm] as HTMLElement).querySelector("[title]")?.getAttribute("title"),
    ).toBe(words);
    fireEvent.click(within(row).getByRole("button", { name: "Open Issuer A panel" }));
    const panel = within(await screen.findByRole("complementary", { name: "Issuer A panel" }));
    expect(
      (panel.getByText("3Y DM").closest("li") as HTMLElement).querySelector("p")?.textContent,
    ).toBe(words);
  });
});

describe("R16-36: a Trend card with fewer than three points draws figures as text", () => {
  const cardOf = async () => {
    fireEvent.click(await screen.findByRole("button", { name: "Trend" }));
    return (await screen.findByRole("link", { name: "Issuer A" })).closest("li") as HTMLElement;
  };

  it("one point: the compact period and the figure as text, no chart", async () => {
    serve(build(["a"], [fact("a", NET, "4.50", "x")]));
    render(<Coverage />);
    const card = await cardOf();
    expect(card.querySelector("svg")).toBeNull();
    expect(card.querySelector("polyline")).toBeNull();
    expect(card.textContent).toBe("Issuer AFY244.50x");
    // The figures keep the one accessible name the chart gives a card.
    expect(within(card).getByRole("img").getAttribute("aria-label")).toBe(
      "Issuer A, net leverage, FY24 4.50x",
    );
  });

  it("two points: both as text in period order, no line", async () => {
    serve(
      build(
        ["a"],
        [fact("a", NET, "5.00", "x", "FY2023", null), fact("a", NET, "4.50", "x", "FY2024")],
      ),
    );
    render(<Coverage />);
    const card = await cardOf();
    expect(card.querySelector("svg")).toBeNull();
    expect(card.textContent).toBe("Issuer AFY235.00xFY244.50x");
  });

  it("three points are still a chart: a line and a labelled image", async () => {
    serve(
      build(
        ["a"],
        [
          fact("a", NET, "5.00", "x", "FY2022", null),
          fact("a", NET, "4.80", "x", "FY2023", null),
          fact("a", NET, "4.50", "x", "FY2024"),
        ],
      ),
    );
    render(<Coverage />);
    const card = await cardOf();
    expect(card.querySelector("polyline")).not.toBeNull();
    expect(within(card).getByRole("img")).toBeTruthy();
  });
});

describe("R16-37: the grid's scroll box takes focus without scrolling itself", () => {
  it("does not scroll when the scroll box itself takes focus", async () => {
    serve(build(["a"], [fact("a", NET, "4.00", "x")]));
    render(<Coverage />);
    await rowOf("Issuer A");
    const box = screen.getByRole("region", { name: "Coverage grid" });
    // jsdom lays nothing out: give the box, the header and the pinned header real sizes so that, without the
    // `target === box` guard, scrollClear would take the box itself for a control under them and move it.
    const rect = (left: number, top: number, width: number, height: number) =>
      ({
        left,
        top,
        right: left + width,
        bottom: top + height,
        width,
        height,
        x: left,
        y: top,
        toJSON: () => ({}),
      }) as DOMRect;
    box.getBoundingClientRect = () => rect(100, 200, 800, 400);
    Object.defineProperties(box, { clientWidth: { value: 800 }, clientHeight: { value: 400 } });
    const head = box.querySelector("thead");
    const pin = box.querySelector("thead th.cs-cov-name");
    if (!head || !pin) throw new Error("grid header missing");
    head.getBoundingClientRect = () => rect(100, 200, 800, 33);
    pin.getBoundingClientRect = () => rect(100, 200, 208, 33);
    box.scrollLeft = 120;
    box.scrollTop = 80;
    box.focus();
    expect([box.scrollLeft, box.scrollTop]).toEqual([120, 80]);
  });
});

describe("The scatter caption agrees in number", () => {
  it("says 1 of 4 issuers has both figures", async () => {
    serve(
      build(["a", "b", "c", "d"], [fact("a", NET, "4.00", "x")], {
        instruments: [instrument("a", 1, dm("200"))],
      }),
    );
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "Scatter" }));
    expect(
      await screen.findByText(
        "1 of 4 issuers has both figures; 3 missing a figure; a scatter needs three",
      ),
    ).toBeTruthy();
  });
});

describe("R16-45: the PR 308 review fixes", () => {
  const two = () =>
    build(["amc", "aap"], [fact("amc", NET, "4.00", "x"), fact("aap", NET, "5.00", "x")]);

  const market = (data: Data) => {
    if (!data.market) throw new Error("the fixture carries a market");
    return data.market;
  };

  it("1: a filter that hides then re-includes the open issuer does not move focus to the panel", async () => {
    serve(two());
    render(<Coverage />);
    await rowOf("Issuer AMC");
    fireEvent.click(screen.getByRole("button", { name: "Open Issuer AMC panel" }));
    const panel = await screen.findByRole("complementary", { name: "Issuer AMC panel" });
    const heading = within(panel).getByRole("heading", { level: 2 });
    await waitFor(() => {
      expect(document.activeElement).toBe(heading);
    });
    const search = screen.getByRole("searchbox", { name: "Search issuers" });
    search.focus();
    fireEvent.change(search, { target: { value: "zz" } });
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Open Issuer AMC panel" })).toBeNull();
    });
    expect(screen.queryByRole("complementary", { name: "Issuer AMC panel" })).not.toBeNull();
    fireEvent.change(search, { target: { value: "" } });
    await screen.findByRole("button", { name: "Open Issuer AMC panel" });
    expect(document.activeElement).toBe(search);
    expect(document.activeElement).not.toBe(
      within(screen.getByRole("complementary", { name: "Issuer AMC panel" })).getByRole("heading", {
        level: 2,
      }),
    );
  });

  it("2: an unreadable market time is drawn as written and does not throw", async () => {
    const data = two();
    serve({ ...data, market: { ...market(data), readAt: "2026-12-01 22:00 BST" } });
    render(<Coverage />);
    await rowOf("Issuer AMC");
    expect(document.querySelector(".cs-cov-asof")?.textContent).toContain(
      "Market data as of 2026-12-01 22:00 BST",
    );
  });

  it("3: a band with one value missing uses both defaults in the legend", async () => {
    const data = two();
    serve({
      ...data,
      market: { ...market(data), bands: { ...market(data).bands, leverage: [6] } },
    });
    render(<Coverage />);
    await rowOf("Issuer AMC");
    const items = [...document.querySelectorAll(".cs-cov-legend li")].map((i) => i.textContent);
    expect(items.find((i) => i.startsWith("warm"))).toMatch(/leverage from 5\.50x/);
    expect(items.find((i) => i.startsWith("hot"))).toMatch(/leverage from 7\.00x/);
  });

  it("4: a saved screen without the issuer column still shows it first", async () => {
    const record = {
      id: "1",
      name: "NoIssuer",
      owner: "u",
      shared: false,
      deskDefault: false,
      view: "grid",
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
    serve(two(), [record]);
    render(<Coverage />);
    fireEvent.click(await screen.findByRole("button", { name: "NoIssuer" }));
    await screen.findByRole("button", { name: "Open Issuer AMC panel" });
    const first = document.querySelector(".cs-cov-table thead th");
    expect(first?.textContent).toMatch(/Issuer/);
  });
});
