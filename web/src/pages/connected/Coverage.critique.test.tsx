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
    expect(filled[0]).toMatch(/^▲ ▼ mark a Δ only/);
    const change = items.find((item) => item.startsWith("Δ = ")) ?? "";
    expect(change).toMatch(/green better/);
    expect(change).toMatch(/red worse/);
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
    serve(build(["a"], [fact("a", NET, "5.00", "x", "FY2023", null), fact("a", NET, "4.50", "x")]));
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

describe("R16-29: a news failure is drawn", () => {
  const failed = (): Data => ({
    ...build(["a"], [fact("a", NET, "4.00", "x")]),
    newsError: "news unavailable",
  });

  it("shows a page notice, marks the News cell, and says so in the panel", async () => {
    serve(failed());
    render(<Coverage />);
    const cell = cellsOf(await rowOf("Issuer A"))[COL.news] as HTMLElement;
    expect(
      screen.getAllByRole("status").some((node) => node.textContent.includes("news unavailable")),
    ).toBe(true);
    expect(cell.textContent).toBe("–");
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
});
