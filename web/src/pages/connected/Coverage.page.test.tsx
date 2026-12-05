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
import type { Coverage as Data, Fact, Issuer } from "./coverageData";

configure({ asyncUtilTimeout: 4000 });

const NET = "cp-1/coverage-data/net-leverage";
const COVER = "cp-1/coverage-data/interest-cover";
const SHA = "c".repeat(64);
const GROUP = "FY/2024-Q3";

type Spec = {
  key: string;
  cash?: [string, string];
  undrawn?: [string, string];
  net?: string;
  cover?: string;
  dm?: { text: string; seniority?: string; tenor?: string; bucket?: string };
  rating?: {
    composite: string;
    bucket: string;
    agencies: { agency: string; rating: string; date: string | null }[];
  };
};

function fact(issuer: string, field: string, text: string, unit: string, period = "FY2024"): Fact {
  return {
    field,
    issuer,
    run: `${issuer}-run`,
    period,
    row: null,
    text,
    at: Number(text),
    unit,
    line: 1,
    output: "o",
    sha256: SHA,
    group: GROUP,
  };
}

function build(specs: Spec[], more: Partial<Data> = {}): Data {
  const issuers: Issuer[] = specs.map((s) => ({
    key: s.key,
    name: `Issuer ${s.key.toUpperCase()}`,
    sector: "Aerospace",
    runs: [
      {
        key: `${s.key}-run`,
        folder: `${s.key}-folder`,
        asOf: "2024-09-30",
        pathway: "p",
        pathwayTitle: "Full credit assessment",
        cells: {},
        other: [],
      },
    ],
  }));
  const facts = specs.flatMap((s) => [
    ...(s.net ? [fact(s.key, NET, s.net, "x")] : []),
    ...(s.cover ? [fact(s.key, COVER, s.cover, "x")] : []),
    ...(s.cash ? [fact(s.key, "cp-1/coverage-data/cash", s.cash[0], s.cash[1])] : []),
    ...(s.undrawn
      ? [fact(s.key, "cp-1/coverage-data/undrawn-committed-facilities", s.undrawn[0], s.undrawn[1])]
      : []),
  ]);
  const instruments = specs.flatMap((s, at) =>
    s.dm
      ? [
          {
            issuer: s.key,
            line: at + 2,
            instrument: `${s.key} 2030`,
            seniority: s.dm.seniority ?? "1L",
            currency: "USD",
            maturity: { text: "2030-06-30" },
            tenor: s.dm.tenor ?? "3 to 5 years",
            ratings: [],
            composite: "B",
            compositeBucket: s.dm.bucket ?? "B",
            computed: true,
            price: { missing: true },
            size: { text: "500" },
            yield: { missing: true },
            dm: { text: s.dm.text, unit: "bps" },
            spread: { missing: true },
            // landed RV reply keys (L-S4b1b; C3), empty: this test reads none of them
            tab: "book",
            rv: {},
            figi: null,
          },
        ]
      : [],
  );
  return {
    columns: [],
    issuers,
    fields: [
      {
        id: NET,
        module: "CP-1",
        group: "Coverage data",
        label: "net leverage",
        kind: "number",
        series: "period",
      },
      {
        id: COVER,
        module: "CP-1",
        group: "Coverage data",
        label: "interest cover",
        kind: "number",
        series: "period",
      },
      {
        id: "cp-1/coverage-data/cash",
        module: "CP-1",
        group: "Coverage data",
        label: "cash",
        kind: "number",
        series: "period",
      },
      {
        id: "cp-1/coverage-data/undrawn-committed-facilities",
        module: "CP-1",
        group: "Coverage data",
        label: "undrawn committed facilities",
        kind: "number",
        series: "period",
      },
    ],
    facts,
    periodGroups: {
      groups: [
        {
          id: GROUP,
          kind: "FY",
          year: 2024,
          quarter: 3,
          label: "FY · Q3-24 (" + String(specs.length) + " issuers)",
          issuerCount: specs.length,
          members: specs.map((s) => ({
            issuer: s.key,
            name: `Issuer ${s.key.toUpperCase()}`,
            period: "FY2024",
            end: "2024-09-30",
          })),
        },
      ],
      leftOut: [],
      opens: GROUP,
    },
    market: {
      readAt: "2026-12-01T12:00:00+00:00",
      stale: false,
      // landed RV reply keys (L-S4b1b; C3), empty: this test reads none of them
      lastError: null,
      sectors: {},
      matched: [],
      tabs: [],
      sectorAverages: [],
      indexStatistics: [],
      bands: {
        leverage: [5.5, 7],
        cover: [2.5, 2],
        fcf_debt: [5, 0],
        liquidity: [1.5, 1],
        covenant_headroom: [15, 5],
      },
      instruments,
      issuers: Object.fromEntries(
        specs.map((s) => [
          s.key,
          {
            composite: s.rating?.composite ?? "NR",
            bucket: s.rating?.bucket ?? "NR",
            source: s.rating ? "market" : null,
            instrument: null,
            agencies: s.rating?.agencies ?? [],
            unmapped: [],
          },
        ]),
      ),
    },
    peers: {},
    ...more,
  };
}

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

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/coverage");
});

// G-24: every card is on one page and the Trend card links each issuer too, so a row is asked of the grid.
const gridRegion = () => within(screen.getByRole("region", { name: "Coverage grid" }));
const rowOf = async (name: string) => {
  await screen.findByRole("region", { name: "Coverage grid" });
  return (await gridRegion().findByRole("link", { name })).closest("tr") as HTMLElement;
};
// §1.9.8: the row's children in column order (the DataTable's `tr` children).
const cellsOf = (row: HTMLElement) => [...row.children] as HTMLElement[];
// G-24: a cell is found by its column's heading, not by a position §3.1 can move.
const headingAt = (name: string) =>
  screen.getAllByRole("columnheader").indexOf(screen.getByRole("columnheader", { name }));

it("draws the composite as BB with computed, and each agency as written", async () => {
  serve(
    build([
      {
        key: "a",
        rating: {
          composite: "BB",
          bucket: "BB",
          agencies: [
            { agency: "Moody's", rating: "Ba2", date: null },
            { agency: "S&P", rating: "BB-", date: null },
            { agency: "Fitch", rating: "BB", date: null },
          ],
        },
      },
    ]),
  );
  render(<Coverage />);
  const row = await rowOf("Issuer A");
  // PC-Q18, G-24: the Composite rating cell is found by its heading.
  const rating = headingAt("Composite rating");
  expect(cellsOf(row)[rating]?.textContent).toContain("BB");
  expect(cellsOf(row)[rating]?.textContent).toContain("computed");
  fireEvent.click(screen.getByText("Columns"));
  for (const name of ["Moody's", "S&P", "Fitch"])
    fireEvent.click(screen.getByRole("checkbox", { name }));
  const text = (await rowOf("Issuer A")).textContent;
  expect(text).toContain("Ba2");
  expect(text).toContain("BB-");
});

// G-3 (K1-2): a figure that crosses a band draws a dot and its band, no tint class and no word.
it("marks net leverage and cover by a dot and its band, with no tint and no word, and not a missing figure", async () => {
  serve(
    build([
      { key: "a", net: "6.53", cover: "2.00" },
      { key: "b", net: "7.00", cover: "1.99" },
      { key: "c", net: "5.49", cover: "2.50" },
      { key: "d" },
    ]),
  );
  render(<Coverage />);
  const rows = new Map<string, HTMLElement>(
    await Promise.all(
      ["A", "B", "C", "D"].map(
        async (k) => [`Issuer ${k}`, await rowOf(`Issuer ${k}`)] as [string, HTMLElement],
      ),
    ),
  );
  const cell = (name: string, at: number) =>
    cellsOf(rows.get(name) as HTMLElement)[at] as HTMLElement;
  const dots = (name: string, at: number) => [
    ...cell(name, at).querySelectorAll<HTMLElement>("[data-temperature]"),
  ];
  const expected: [string, string, "warm" | "hot" | null, string | null][] = [
    ["Issuer A", "Net lev", "warm", "5.5x–7.0x warm band"],
    ["Issuer B", "Net lev", "hot", "7.0x and above: hot band"],
    ["Issuer C", "Net lev", null, null],
    // G-24, S6-Q29: Int cover follows Δ Net lev YoY, so it is the seventh cell.
    ["Issuer A", "Int cover", "warm", "2.0x–2.5x warm band"],
    ["Issuer B", "Int cover", "hot", "below 2.0x: hot band"],
    ["Issuer C", "Int cover", null, null],
    ["Issuer D", "Net lev", null, null],
  ];
  for (const [name, heading, level, band] of expected) {
    // G-24: the column is found by its heading.
    const at = headingAt(heading);
    const found = dots(name, at);
    if (level === null) {
      expect(found).toHaveLength(0);
    } else {
      expect(found).toHaveLength(1);
      expect(found[0]?.getAttribute("data-temperature")).toBe(level);
      expect(found[0]?.getAttribute("data-band")).toBe(band);
    }
    expect(cell(name, at).className).not.toMatch(/cs-cov-(warm|hot)/);
    expect(cell(name, at).textContent).not.toMatch(/\b(warm|hot)\b/i);
  }
  expect(cell("Issuer D", headingAt("Net lev")).textContent).toContain("–");
});

it("fits a line over five issuers, labelled computed, with R2 0.81 and the point 100bps below", async () => {
  const xs = ["1", "2", "3", "4", "5"];
  const ys = ["100", "300", "200", "400", "500"];
  serve(build(xs.map((x, i) => ({ key: `p${x}`, net: x, dm: { text: ys[i] ?? "" } }))));
  render(<Coverage />);
  // G-24: no view buttons; the scatter card is on the page.
  await screen.findByRole("region", { name: "Scatter against DM" });
  expect(screen.queryByText(/fitted line, computed/)).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: "Fitted line" }));
  const label = screen.getByText(/fitted line, computed/).parentElement?.textContent ?? "";
  expect(label).toContain("R² 0.81");
  expect(label).toContain("5 issuers");
  expect(screen.getByLabelText(/Issuer P3 ·.*100bps below line/)).toBeTruthy();
});

it("draws the market tooltip as +62bps vs median of 7", async () => {
  const dms = ["90", "95", "100", "110", "120", "130", "172"];
  serve(build(dms.map((dm, i) => ({ key: `m${String(i)}`, dm: { text: dm } }))));
  render(<Coverage />);
  const text = cellsOf(await rowOf("Issuer M6"))[3]?.textContent ?? "";
  expect(text).toContain("+62bps vs median of 7 (1L · 3–5y · B), computed");
});

it("draws the 3Y DM of the most senior seniority's 3 to 5 year instrument, else a dash; zero stays zero", async () => {
  serve(
    build([
      { key: "a", dm: { text: "0" } },
      { key: "b", dm: { text: "250", tenor: "over 5 years" } },
    ]),
  );
  render(<Coverage />);
  expect(cellsOf(await rowOf("Issuer A"))[3]?.textContent).toContain("0bps");
  // R16-35: the dash carries its reason for screen readers (visible text stays "–").
  expect(cellsOf(await rowOf("Issuer B"))[3]?.textContent).toBe(
    "–No 3–5 year instrument for this issuer.",
  );
});

it("opens on the reply's group, shows its label and note, and names nobody left out", async () => {
  const data = build([{ key: "a" }, { key: "b" }]);
  data.periodGroups = {
    groups: [
      {
        id: "LTM/2024-Q3",
        kind: "LTM",
        year: 2024,
        quarter: 3,
        label: "LTM · Q3-24 (7 issuers)",
        issuerCount: 7,
        note: "ends Jul-24 to Sep-24",
        members: [{ issuer: "a", name: "Issuer A", period: "LTM", end: "2024-09-30" }],
      },
      {
        id: GROUP,
        kind: "FY",
        year: 2024,
        quarter: 3,
        label: "FY · Q3-24 (1 issuer)",
        issuerCount: 1,
        members: [{ issuer: "b", name: "Issuer B", period: "FY2024", end: "2024-09-30" }],
      },
    ],
    leftOut: [{ issuer: "z", name: "Issuer Z", period: null, reason: "end date not stated" }],
    opens: "LTM/2024-Q3",
  };
  serve(data);
  render(<Coverage />);
  await rowOf("Issuer A");
  // G-24: the period group is a SelectMenu button, not a combobox.
  expect(screen.getByRole("button", { name: /Period group/ })).toHaveTextContent(
    "LTM · Q3-24 (7 issuers)",
  );
  expect(screen.getByText("ends Jul-24 to Sep-24")).toBeTruthy();
  expect(screen.queryByText(/Issuer Z/)).toBeNull();
  expect(document.body.textContent).not.toMatch(/left out|end date not stated/i);
  // negative checks stay page-wide: an issuer filtered out must appear nowhere, Trend card included (G-24)
  expect(screen.queryByRole("link", { name: "Issuer B" })).toBeNull();
  // O-32: the one issuer with no end date is named only on request.
  const noEnd = screen.getByRole("button", { name: "1 with no end date" });
  act(() => {
    noEnd.focus();
  });
  fireEvent.click(noEnd);
  const dialog = await screen.findByRole("dialog", { name: "Issuers with no end date" });
  expect(
    within(dialog)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual(["Issuer Z"]);
});

// G-24 (§5.5, page:349): no views to click; the words are checked over the whole page, at rest and with
// each card expanded and Detailed in turn (K4-12).
it("never draws the forbidden words on any card, at rest, expanded or Detailed", async () => {
  serve(build([{ key: "a", net: "6.53", cover: "2.00", dm: { text: "100" } }]));
  render(<Coverage />);
  await rowOf("Issuer A");
  fireEvent.click(screen.getByRole("button", { name: "Open Issuer A panel" }));
  await screen.findByRole("region", { name: "Quartiles and peers" });
  const words = /\b(score|weight|cheap|rich|attractive|improving|deteriorating|recommendation)\b/i;
  expect(document.body.textContent).not.toMatch(words);
  for (const title of ["Scatter against DM", "Quartiles and peers", "Trend"]) {
    fireEvent.click(screen.getByRole("button", { name: `Expand ${title}` }));
    fireEvent.click(
      within(screen.getByRole("radiogroup", { name: `${title} depth` })).getByRole("radio", {
        name: "Detailed",
      }),
    );
    expect(document.body.textContent).not.toMatch(words);
    fireEvent.click(screen.getByRole("button", { name: `Collapse ${title}` }));
  }
});

it("opens on ?issuer= with the panel open, in a group that holds the issuer", async () => {
  const data = build([{ key: "a" }, { key: "b" }]);
  data.periodGroups = {
    groups: [
      {
        id: "LTM/2024-Q3",
        kind: "LTM",
        year: 2024,
        quarter: 3,
        label: "LTM · Q3-24 (1 issuer)",
        issuerCount: 1,
        members: [{ issuer: "a", name: "Issuer A", period: "LTM", end: "2024-09-30" }],
      },
      {
        id: GROUP,
        kind: "FY",
        year: 2024,
        quarter: 3,
        label: "FY · Q3-24 (1 issuer)",
        issuerCount: 1,
        members: [{ issuer: "b", name: "Issuer B", period: "FY2024", end: "2024-09-30" }],
      },
    ],
    leftOut: [],
    opens: "LTM/2024-Q3",
  };
  serve(data);
  window.history.replaceState(null, "", "/coverage?issuer=b");
  render(<Coverage />);
  // G-24, K2-10: the panel is the card region "Quartiles and peers", its heading level 3.
  const panel = await screen.findByRole("region", { name: "Quartiles and peers" });
  expect(within(panel).getByRole("heading", { level: 3, name: "Issuer B" })).toBeTruthy();
});

it("says there are no saved screens when the service has none, and lists chips when it does", async () => {
  serve(build([{ key: "a" }]), []);
  render(<Coverage />);
  expect(await screen.findByText("No saved screens")).toBeTruthy();
  cleanup();
  serve(build([{ key: "a" }]), [
    {
      id: "1",
      name: "Stressed",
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
        news7d: false,
      },
      notify: { membership: false, levels: [], news: false },
    },
  ]);
  render(<Coverage />);
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Stressed" })).toBeTruthy();
  });
});

it("draws a dash for news until the reply carries it", async () => {
  serve(build([{ key: "a" }]));
  render(<Coverage />);
  const cells = cellsOf(await rowOf("Issuer A"));
  // G-24: the News cell is found by its heading (the end-relative index named another column).
  expect(cells[headingAt("News")]?.textContent).toBe("–");
});

it("sums cash and undrawn facilities as computed liquidity; a missing figure or two units give a dash", async () => {
  serve(
    build([
      { key: "a", cash: ["300", "US$m"], undrawn: ["450", "US$m"] },
      { key: "b", undrawn: ["450", "US$m"] },
      { key: "c", cash: ["300", "GBPm"], undrawn: ["450", "US$m"] },
    ]),
  );
  render(<Coverage />);
  // G-24: Liquidity leaves the defaults and stays in the chooser; the test adds it and finds it by heading.
  await rowOf("Issuer A");
  fireEvent.click(screen.getByText("Columns"));
  fireEvent.click(screen.getByRole("checkbox", { name: "Liquidity (cash + undrawn)" }));
  const at = screen
    .getAllByRole("columnheader")
    .indexOf(screen.getByRole("columnheader", { name: "Liquidity (cash + undrawn)" }));
  const liquidity = async (name: string) => cellsOf(await rowOf(name))[at];
  expect((await liquidity("Issuer A"))?.textContent).toContain("$750m");
  expect((await liquidity("Issuer A"))?.textContent).toContain("computed");
  expect((await liquidity("Issuer A"))?.querySelector("[title]")?.getAttribute("title")).toContain(
    "cash $300m + undrawn committed facilities $450m, computed",
  );
  // T5-L2 (§1.9.6 item 4): a dash plus a source control naming the gap.
  for (const name of ["Issuer B", "Issuer C"]) {
    const gap = (await liquidity(name)) as HTMLElement;
    expect(gap.textContent).toContain("–");
    // Q-L1 (T5-L2): the dash is the aria-hidden mark, no money symbol, and one source control.
    expect(gap.querySelector('[aria-hidden="true"]')?.textContent).toBe("–");
    expect(gap.textContent).not.toContain("$");
    expect(within(gap).getAllByRole("button")).toHaveLength(1);
    expect(within(gap).getByRole("button", { name: "Sources · 1 gap" })).toBeTruthy();
  }
});

it("writes the market read month from a fixed three-letter list, so September is Sep", async () => {
  const body = build([{ key: "a" }]);
  serve({ ...body, market: { ...body.market, readAt: "2020-09-15T10:00:00Z" } } as Data);
  render(<Coverage />);
  // G-21 / 3.3 rule 8 (O-19): the read line "RV book · read 15 Sep 2020, 10:00 UTC". 2020 differs
  // from any current year and the day from today's, so the date part and the year are both drawn.
  const asOf = (await screen.findByText(/RV book · read/)).textContent;
  expect(asOf).toContain("RV book · read 15 Sep 2020, 10:00 UTC");
  expect(asOf).not.toContain("Sept");
});
