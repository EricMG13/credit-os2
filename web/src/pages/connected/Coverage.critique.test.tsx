// R16 fix round (Impeccable critique R16-17..24 and pre-merge R16-26..29). Every expected value is
// written by hand from the rulings in the slice brief; none is read from the production code.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Coverage } from "./Coverage";
import type { Coverage as Data, Fact } from "./coverageData";
import { build, fact, instrument, NET, type Options } from "./coverage/replyFixture";

type Issuer = Data["issuers"][number];

const FCF = "cp-2a/coverage-data/fcf-debt";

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

// G-24: every card is on one page and the Trend card links each issuer too, so a row is asked of the grid.
const gridRegion = () => within(screen.getByRole("region", { name: "Coverage grid" }));
const rowOf = async (name: string) => {
  await screen.findByRole("region", { name: "Coverage grid" });
  return (await gridRegion().findByRole("link", { name })).closest("tr") as HTMLElement;
};
// §1.9.8: the row's children in column order (the DataTable's `tr` children).
const cellsOf = (row: HTMLElement) => [...row.children] as HTMLElement[];
// G-24, K2-10: the issuer's panel is the card region "Quartiles and peers", its heading level 3.
const quartiles = async () =>
  within(await screen.findByRole("region", { name: "Quartiles and peers" }));
/** The panel of a named issuer: the card, once its level-3 heading names that issuer. */
const panelOf = async (issuer: string) => {
  const card = await quartiles();
  await card.findByRole("heading", { level: 3, name: issuer });
  return card;
};
// S6-Q15: Ratings, Latest stories and the Signal link sit behind the card's Detailed depth.
const detailed = () => {
  fireEvent.click(
    within(screen.getByRole("region", { name: "Quartiles and peers" })).getByRole("radio", {
      name: "Detailed",
    }),
  );
};
// G-24, chips: a filter control is reached by pressing its chip (focused first, as a keyboard user does).
const openChip = async (name: string | RegExp) => {
  const chip = within(screen.getByRole("group", { name: "Filters" })).getByRole("button", { name });
  act(() => {
    chip.focus();
  });
  fireEvent.click(chip);
  return within(await screen.findByRole("dialog"));
};
const scatterCard = async () =>
  within(await screen.findByRole("region", { name: "Scatter against DM" }));
const trendCard = async () => within(await screen.findByRole("region", { name: "Trend" }));
/**
 * Default columns (PC-Q9/§3.5: fifteen defaults; the credit columns follow the market ones). `build`'s six fields
 * carry no gross or secured field, so four of the fifteen are not drawn: Issuer, L1/L2, Composite rating, 3Y DM, Δ 1M,
 * YTM, Net lev, Δ Net lev YoY, Int cover, Δ Int cover YoY, News.
 */
// PC-Q9/§3.5: fifteen defaults (L1/L2, Δ 1M and YTM now sit before the credit columns), so a cell is found by
// its column heading, read when the grid is drawn, not by an index the default list can move.
const headingAt = (name: string) => {
  const grid = within(screen.getByRole("region", { name: "Coverage grid" }));
  return grid.getAllByRole("columnheader").indexOf(grid.getByRole("columnheader", { name }));
};
const COL = {
  get dm() {
    return headingAt("3Y DM");
  },
  get net() {
    return headingAt("Net lev");
  },
};
const DELTA = "Δ Net lev YoY";
// R5: the four Δ YoY columns are choosable, not default; a test of the Δ column turns it on in the chooser.
const showDelta = async () => {
  fireEvent.click(await screen.findByText("Columns"));
  fireEvent.click(screen.getByRole("checkbox", { name: DELTA }));
};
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

  // G-7: the Δ column's filled ▲ ▼ glyphs are the kit's badge; 5.00x to 4.50x is a fall, better.
  it("the Δ column draws the badge: a down arrow, the dash form and the words", async () => {
    serve(build(["a"], [fact("a", NET, "5.00", "x", "FY2023", null), fact("a", NET, "4.50", "x")]));
    render(<Coverage />);
    await showDelta();
    const badge = within(
      cellsOf(await rowOf("Issuer A"))[headingAt(DELTA)] as HTMLElement,
    ).getByRole("img");
    expect(badge.querySelector('[data-arrow="down"]')).not.toBeNull();
    expect(badge.textContent).toBe("–0.50x YoY");
    expect(badge).toHaveAccessibleName("fell 0.50x year on year, better");
  });
});

describe("R16-24: numeric, Δ, date and agency cells do not wrap; Δ cells drop YoY", () => {
  // G-7: the badge's own text is the dash form with YoY ("–0.50x YoY"); the "(0.50x)" form is the grid
  // figure cell's (S6-Q28), not the Δ cell's. The header still carries YoY.
  it("the Δ cell draws the badge's dash form, the column header carries YoY", async () => {
    serve(build(["a"], [fact("a", NET, "5.00", "x", "FY2023", null), fact("a", NET, "4.50", "x")]));
    render(<Coverage />);
    await showDelta();
    const cell = cellsOf(await rowOf("Issuer A"))[headingAt(DELTA)] as HTMLElement;
    expect(visible(cell)).toContain("–0.50x YoY");
    expect(visible(cell)).not.toContain("(0.50x)");
    expect(within(cell).getByRole("img")).toHaveAccessibleName("fell 0.50x year on year, better");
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
      const panel = await panelOf(`Issuer ${key.toUpperCase()}`);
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

// G-24, G-3, K1-H, S6-Q11: the legend strip and the interim "Key" list are retired; each grid heading carries
// columnHelp's own sentence as its tooltip and accessible description (read through aria-describedby).
describe("R16-20 / R16-27 / L-a: the heading help", () => {
  const MEDIAN = "△ above · ▽ below · ○ at the group median (computed; three or more).";
  const keyItems = async () => {
    await rowOf("Issuer A");
    expect(screen.queryByRole("list", { name: "Key" })).toBeNull();
    const heads = within(screen.getByRole("region", { name: "Coverage grid" })).getAllByRole(
      "columnheader",
    );
    // The description elements the headings point at (aria-describedby), not the hidden span by selector;
    // react-aria's own "sortable column" description is not a help sentence.
    const described = heads.flatMap((head) =>
      (head.getAttribute("aria-describedby") ?? "")
        .split(" ")
        .flatMap((id) => document.getElementById(id) ?? [])
        .filter((node) => node.textContent !== "sortable column"),
    );
    // One entry per distinct sentence, as the key list drew it.
    return {
      described,
      items: [...new Set(described.map((node) => node.textContent))],
    };
  };

  // Q-L2: the 72-character limit was replaced by §3.6/K1-H (S6-Q11's interim key list, whose words run longer).
  it("one help string per heading", async () => {
    serve(build(["a"], [fact("a", NET, "4.00", "x")]));
    render(<Coverage />);
    await showDelta();
    const { described, items } = await keyItems();
    // Each help heading's description is plain text (no paragraph element).
    for (const node of described) expect(node.querySelector("p")).toBeNull();
    // G-24, §3.1: Liquidity is no longer a default, so the count is not "six". The exact distinct strings of the
    // default headings for one issuer with NET 4.00x, hand-written from columnHelp's sentences and the bands
    // of build's reply (net 5.5x-7.0x, cover 2.0x-2.5x): Composite rating, 3Y DM, Net lev, Int cover, and one
    // Δ sentence shared by the two Δ headings. Issuer, Sector and News have no help.
    expect([...items].sort()).toEqual(
      [
        "c = computed: the composite of the agency ratings.",
        "Marks count instruments of the same seniority, tenor, rating bucket and currency.",
        `A dot marks 5.5x–7.0x (amber) or 7.0x and above (red). ${MEDIAN}`,
        `A dot marks 2.0x–2.5x (amber) or below 2.0x (red). ${MEDIAN}`,
        "The change from a year earlier, computed. Green better, red worse; grey for a measure the badge colours do not cover, a leverage at or below zero, or a negative cover. Money shows growth, others the difference.",
      ].sort(),
    );
  });

  it("names the amber and red bands (leverage, cover, FCF / debt), the median marks, c and Δ", async () => {
    serve(build(["a"], [fact("a", NET, "4.00", "x"), fact("a", FCF, "8", "%")]));
    render(<Coverage />);
    fireEvent.click(await screen.findByText("Columns"));
    fireEvent.click(screen.getByRole("checkbox", { name: "FCF / debt" }));
    fireEvent.click(screen.getByRole("checkbox", { name: DELTA }));
    const { items } = await keyItems();
    // K1-H (G-3 form, one decimal): the bounds as the key draws them, R16's own numbers (5.5, 7; 2.5, 2; 5, 0).
    expect(items).toContain(`A dot marks 5.5x–7.0x (amber) or 7.0x and above (red). ${MEDIAN}`);
    expect(items).toContain(`A dot marks 2.0x–2.5x (amber) or below 2.0x (red). ${MEDIAN}`);
    expect(items).toContain(`A dot marks 0.0%–5.0% (amber) or below 0.0% (red). ${MEDIAN}`);
    expect(
      items.some((item) => item.includes("△") && item.includes("▽") && item.includes("○")),
    ).toBe(true);
    // G-3: no temperature word in the key.
    for (const item of items) expect(item).not.toMatch(/\b(warm|hot)\b/i);
    // G-7: the filled-glyph item is the badge now; the Δ sentence names green better, red worse.
    expect(items.filter((item) => /[▲▼]/u.test(item))).toHaveLength(0);
    const change = items.find((item) => item.startsWith("The change from a year earlier")) ?? "";
    expect(change).toContain(
      "Green better, red worse; grey for a measure the badge colours do not cover, a leverage at or below zero, or a negative cover.",
    );
    expect(change).not.toMatch(/orange/);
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
    // G-24: no view buttons; the card is on the page, and "no plot" is asked of the scatter card only.
    const card = await scatterCard();
    expect(card.queryByRole("img")).toBeNull();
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
    // G-24: the scatter card is on the page.
    expect((await scatterCard()).getByRole("img")).toBeTruthy();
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
    // G-24: the scatter card is on the page.
    await scatterCard();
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
    // G-24: there is no view to change; sorting a column is what makes the page differ from the screen.
    fireEvent.click(
      within(screen.getByRole("region", { name: "Coverage grid" })).getByText("Net lev"),
    );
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
    // G-24: the Trend card is on the page.
    const line = (await screen.findByRole("region", { name: "Trend" })).querySelector("polyline");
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
    // G-24, K2-10 (S-M1): the card region "Quartiles and peers", its level-3 heading naming Issuer A.
    const panel = await panelOf("Issuer A");
    const heading = panel.getByRole("heading", { level: 3, name: "Issuer A" });
    await waitFor(() => {
      expect(document.activeElement).toBe(heading);
    });
    expect(
      screen.getByRole("region", { name: "Quartiles and peers" }).getAttribute("aria-modal"),
    ).toBeNull();
    expect(document.querySelector("[inert]")).toBeNull();
    expect(document.querySelector(".cs-cov-backdrop")).toBeNull();
    fireEvent.keyDown(document, { key: "Escape" });
    // G-24, K2-10 (S-M1): after Escape the same issuer's card is still open.
    await panelOf("Issuer A");
    fireEvent.click(panel.getByRole("button", { name: "Close panel" }));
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
    const panel = await panelOf("Issuer A");
    // S6-Q15: the Signal link is behind Detailed.
    detailed();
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
    const panel = await panelOf("Issuer A");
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
    const cell = cellsOf(await rowOf("Issuer A"))[headingAt("News")] as HTMLElement;
    const notice = screen
      .getAllByRole("status")
      .find((node) => node.textContent.includes("News unavailable"));
    expect(notice?.textContent).toBe("News unavailable: News column and 7-day filter off");
    expect(notice?.querySelector(".cs-cov-stale")).not.toBeNull();
    expect(cell.textContent).toBe("unavailable");
    // B5 S-L2 (small text)
    expect(cell.querySelector(".text-text-small-strong")?.textContent).toBe("unavailable");
    const mark = cell.querySelector("[title]");
    expect(mark?.getAttribute("title")).toBe("news unavailable");
    expect(mark?.getAttribute("aria-label")).toBe("news unavailable");
    fireEvent.click(screen.getByRole("button", { name: "Open Issuer A panel" }));
    const panel = await panelOf("Issuer A");
    // S6-Q15: Latest stories is behind Detailed.
    detailed();
    expect(
      within(panel.getByRole("region", { name: "Latest stories" })).getByText("news unavailable"),
    ).toBeTruthy();
  });

  it("disables the last-7-days filter with that note rather than dropping issuers", async () => {
    serve(failed());
    render(<Coverage />);
    await rowOf("Issuer A");
    // G-24, chips: the filter is in the News chip's editor.
    const box = (await openChip("News")).getByRole("checkbox", {
      name: /Stories in the last 7 days/,
    });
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
    // G-24, chips: the filter is in the News chip's editor (named "News" or "News: …" while a filter holds).
    expect(
      (await openChip(/^News/)).getByRole<HTMLInputElement>("checkbox", {
        name: /Stories in the last 7 days/,
      }).disabled,
    ).toBe(true);
    // G-24, the chips' modal popover: it is still open here and hides the page, so Escape closes it first.
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    // explicit timeout: the modal popover can outlive the default 1 s wait under load
    await waitFor(
      () => {
        expect(screen.queryByRole("dialog")).toBeNull();
      },
      { timeout: 5000 },
    );
    expect(screen.getByText("2 of 2 issuers")).toBeTruthy();
    expect(gridRegion().getByRole("link", { name: "Issuer A" })).toBeTruthy();
    expect(gridRegion().getByRole("link", { name: "Issuer B" })).toBeTruthy();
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
    // G-24 (L1/L2 in the Sector column's place), PC-Q9/§3.5: Issuer, L1/L2, Composite rating, 3Y DM, Δ 1M, YTM,
    // Net lev, Int cover, News: nine cells, no tenth (R5: the four Δ YoY columns are not default).
    expect(cellsOf(row)).toHaveLength(9);
    // G-24: the page holds other tables; the grid's headings are asked of the grid.
    expect(
      within(screen.getByRole("region", { name: "Coverage grid" })).getAllByRole("columnheader"),
    ).toHaveLength(9);
    expect(screen.queryByRole("columnheader", { name: "Details" })).toBeNull();
  });

  it("clicking it opens the panel once, without the row's own click opening a second", async () => {
    serve(build(["a", "b"], [fact("a", NET, "4.00", "x"), fact("b", NET, "5.00", "x")]));
    render(<Coverage />);
    const row = await rowOf("Issuer B");
    fireEvent.click(within(row).getByRole("button", { name: "Open Issuer B panel" }));
    // G-24, K2-10: the card region, named by issuer through its level-3 heading.
    const panel = await panelOf("Issuer B");
    expect(panel.queryByRole("heading", { level: 3, name: "Issuer A" })).toBeNull();
  });
});

describe("R16-35: the 3Y DM line gives the real reason", () => {
  const MISSING_TENOR = "No 3–5 year instrument for this issuer.";
  const SMALL_GROUP = "No market group of three to compare with.";
  const reason = async () => {
    const panel = await panelOf("Issuer A");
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

  it("a 3–5 year instrument the RV book gives no DM for is not called a small group", async () => {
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
    // G-21 / phase-c-plan 3.4 rule 3 (O-19): the DM reason words say "RV book".
    expect(note).toBe("The RV book gives no DM for this instrument.");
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
    const panel = await panelOf(name);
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
      // negative checks stay page-wide: an issuer filtered out must appear nowhere, Trend card included (G-24)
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
    const panel = await panelOf("Issuer A");
    expect(
      (panel.getByText("3Y DM").closest("li") as HTMLElement).querySelector("p")?.textContent,
    ).toBe(BELOW);
  });
});

describe("R16-41: no 3Y reason is claimed about an issuer when no market was read", () => {
  const states: [string, (data: Data) => Data, string][] = [
    // G-21 / 3.4 rule 3 (O-19): re-pointed to the RV book words, not deleted.
    ["market null", (data) => ({ ...data, market: null }), "The RV book is not set up."],
    [
      "readAt null",
      (data) => ({
        ...data,
        market: { ...(data.market as NonNullable<Data["market"]>), readAt: null, instruments: [] },
      }),
      // G-21 / 3.4 rule 3 (O-19): re-pointed to the RV book words, not deleted.
      "The RV book has not been read.",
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
    const panel = await panelOf("Issuer A");
    expect(
      (panel.getByText("3Y DM").closest("li") as HTMLElement).querySelector("p")?.textContent,
    ).toBe(words);
  });
});

describe("R16-36: a Trend card with fewer than three points draws figures as text", () => {
  // G-24: the Trend card is on the page; the issuer's link is asked of that card (the grid holds one too).
  const cardOf = async () =>
    (await trendCard()).getByRole("link", { name: "Issuer A" }).closest("li") as HTMLElement;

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
    // §1.9.8: the kit pins the first column; the class is not the grid's.
    const pin = box.querySelector("thead th");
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
    // G-24: the scatter card is on the page.
    await scatterCard();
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
    // G-24, K2-10 (S-M1): the card region, its level-3 heading naming Issuer AMC.
    const panel = await panelOf("Issuer AMC");
    const heading = panel.getByRole("heading", { level: 3, name: "Issuer AMC" });
    await waitFor(() => {
      expect(document.activeElement).toBe(heading);
    });
    const search = screen.getByRole("searchbox", { name: "Search issuers" });
    search.focus();
    fireEvent.change(search, { target: { value: "zz" } });
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Open Issuer AMC panel" })).toBeNull();
    });
    // G-24, K2-10 (S-M1): the card still names Issuer AMC while the filter hides its row.
    await panelOf("Issuer AMC");
    fireEvent.change(search, { target: { value: "" } });
    await screen.findByRole("button", { name: "Open Issuer AMC panel" });
    expect(document.activeElement).toBe(search);
    expect(document.activeElement).not.toBe(
      (await panelOf("Issuer AMC")).getByRole("heading", { level: 3, name: "Issuer AMC" }),
    );
  });

  it("2: an unreadable market time is drawn as written and does not throw", async () => {
    const data = two();
    serve({ ...data, market: { ...market(data), readAt: "2026-12-01 22:00 BST" } });
    render(<Coverage />);
    await rowOf("Issuer AMC");
    expect(document.querySelector(".cs-cov-asof")?.textContent).toContain(
      // G-21 / 6.3 read line, 3.3 rule 8 (O-19): an unreadable readAt is drawn as written.
      "RV book · read 2026-12-01 22:00 BST",
    );
  });

  it("3: a band with one value missing uses both defaults in the key", async () => {
    const data = two();
    serve({
      ...data,
      market: { ...market(data), bands: { ...market(data).bands, leverage: [6] } },
    });
    render(<Coverage />);
    await rowOf("Issuer AMC");
    // G-24, G-3, K1-H: the key's own sentence, bounds one decimal.
    // S6-Q11 / G-24: the sentence is the heading's description now, not a list item.
    // Read through aria-describedby, as keyItems() does, not by the hidden span's selector.
    const items = within(screen.getByRole("region", { name: "Coverage grid" }))
      .getAllByRole("columnheader")
      .flatMap((head) =>
        (head.getAttribute("aria-describedby") ?? "")
          .split(" ")
          .flatMap((id) => document.getElementById(id)?.textContent ?? [])
          .filter((text) => text !== "sortable column"),
      );
    expect(
      items.some((i) => i.startsWith("A dot marks 5.5x–7.0x (amber) or 7.0x and above (red).")),
    ).toBe(true);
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
    // §1.9.8: the first heading of the grid's table.
    const first = within(screen.getByRole("region", { name: "Coverage grid" })).getAllByRole(
      "columnheader",
    )[0];
    expect(first?.textContent).toMatch(/Issuer/);
  });
});

// C-S6-B7, re-keyed for E-CV-15 (coordinator ruling D186): the Issuers card follows its own rows, so its
// content column is no longer stretched (h-full) to the side stack's height. jsdom draws no layout.
describe("C-S6-B7: the grid box sits in the Issuers card's own-height column", () => {
  it("the card content is a flex column without an h-full stretch and the box takes the rest", async () => {
    serve(build(["amc", "aap"], [fact("amc", NET, "4.00", "x"), fact("aap", NET, "5.00", "x")]));
    render(<Coverage />);
    const box = await screen.findByRole("region", { name: "Coverage grid" });
    expect(box.className).toContain("flex-1");
    expect(box.className).toContain("min-h-0");
    const column = box.parentElement;
    expect(column?.className).toContain("flex-col");
    expect(column?.className).not.toContain("h-full");
    expect(column?.className).toContain("min-h-0");
  });
});
