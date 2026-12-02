import {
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

const rowOf = async (name: string) =>
  (await screen.findByRole("link", { name })).closest("tr") as HTMLElement;
const cellsOf = (row: HTMLElement) => within(row).getAllByRole("cell");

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
  expect(cellsOf(row)[1]?.textContent).toContain("BB");
  expect(cellsOf(row)[1]?.textContent).toContain("computed");
  fireEvent.click(screen.getByText("Columns"));
  for (const name of ["Moody's", "S&P", "Fitch"])
    fireEvent.click(screen.getByRole("checkbox", { name }));
  const text = (await rowOf("Issuer A")).textContent;
  expect(text).toContain("Ba2");
  expect(text).toContain("BB-");
});

it("tints net leverage and cover by the bands, and not a missing figure", async () => {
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
  const tint = (name: string, at: number) =>
    cellsOf(rows.get(name) as HTMLElement)[at]?.className ?? "";
  expect(tint("Issuer A", 4)).toContain("cs-cov-warm");
  expect(tint("Issuer B", 4)).toContain("cs-cov-hot");
  expect(tint("Issuer C", 4)).not.toMatch(/cs-cov-(warm|hot)/);
  expect(tint("Issuer A", 5)).toContain("cs-cov-warm");
  expect(tint("Issuer B", 5)).toContain("cs-cov-hot");
  expect(tint("Issuer C", 5)).not.toMatch(/cs-cov-(warm|hot)/);
  expect(tint("Issuer D", 4)).not.toMatch(/cs-cov-(warm|hot)/);
  expect(cellsOf(await rowOf("Issuer D"))[4]?.textContent).toContain("–");
  // A word accompanies each tint.
  expect(cellsOf(await rowOf("Issuer A"))[4]?.textContent).toContain("warm");
  expect(cellsOf(await rowOf("Issuer B"))[4]?.textContent).toContain("hot");
});

it("fits a line over five issuers, labelled computed, with R2 0.81 and the point 100bps below", async () => {
  const xs = ["1", "2", "3", "4", "5"];
  const ys = ["100", "300", "200", "400", "500"];
  serve(build(xs.map((x, i) => ({ key: `p${x}`, net: x, dm: { text: ys[i] ?? "" } }))));
  render(<Coverage />);
  fireEvent.click(await screen.findByRole("button", { name: "Scatter" }));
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
  await screen.findByRole("link", { name: "Issuer A" });
  const select = screen.getByRole<HTMLSelectElement>("combobox", { name: "Period group" });
  expect(select.selectedOptions[0]?.textContent).toBe("LTM · Q3-24 (7 issuers)");
  expect(screen.getByText("ends Jul-24 to Sep-24")).toBeTruthy();
  expect(screen.queryByText(/Issuer Z/)).toBeNull();
  expect(document.body.textContent).not.toMatch(/left out|end date not stated/i);
  expect(screen.queryByRole("link", { name: "Issuer B" })).toBeNull();
});

it("never draws the forbidden words on any view", async () => {
  serve(build([{ key: "a", net: "6.53", cover: "2.00", dm: { text: "100" } }]));
  render(<Coverage />);
  await screen.findByRole("link", { name: "Issuer A" });
  const words = /\b(score|weight|cheap|rich|attractive|improving|deteriorating|recommendation)\b/i;
  for (const view of ["Grid", "Scatter", "Trend"]) {
    fireEvent.click(screen.getByRole("button", { name: view }));
    expect(document.body.textContent).not.toMatch(words);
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
  expect(await screen.findByRole("complementary", { name: "Issuer B panel" })).toBeTruthy();
});

it("says there are no saved screens when the service has none, and lists chips when it does", async () => {
  serve(build([{ key: "a" }]));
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
  expect(cells[cells.length - 2]?.textContent).toBe("–");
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
  const liquidity = async (name: string) => cellsOf(await rowOf(name))[6];
  expect((await liquidity("Issuer A"))?.textContent).toContain("$750m");
  expect((await liquidity("Issuer A"))?.textContent).toContain("computed");
  expect((await liquidity("Issuer A"))?.querySelector("[title]")?.getAttribute("title")).toContain(
    "cash $300m + undrawn committed facilities $450m, computed",
  );
  expect((await liquidity("Issuer B"))?.textContent).toBe("–");
  expect((await liquidity("Issuer C"))?.textContent).toBe("–");
});

it("writes the market read month from a fixed three-letter list, so September is Sep", async () => {
  const body = build([{ key: "a" }]);
  serve({ ...body, market: { ...body.market, readAt: "2026-09-15T10:00:00Z" } } as Data);
  render(<Coverage />);
  const asOf = (await screen.findByText(/Market data as of/)).textContent;
  expect(asOf).toContain("15 Sep 2026");
  expect(asOf).not.toContain("Sept");
});
