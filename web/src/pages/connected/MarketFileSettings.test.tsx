/**
 * K7: the answer key for T7, the RV book admin page (phase-b-plan §3.6 and §5.3, plus the
 * L-S4b2 additions: the bindings section and its "Clear binding" flow, and XLSX-only path help).
 *
 * Every status below is written by hand from the backend shape (`react_frontend/market.py`
 * `admin_status`, `tests/test_rv_desk_admin_answer_key.py` STATUS_KEYS / OPENFIGI_KEYS, and
 * `bindings` from the L-S4b2 coordinator decision). Nothing here calls production code to build
 * an expected value. The page is read through mocked fetch; there is no backend.
 *
 * Names the page must give its controls (the plan fixes behaviour, not words, so these are the
 * conventions this key reads them by; the report to the coordinator lists them):
 *  - the mapping table is a `DataTable` whose `label` matches /mapping/i, `rowHeight` 32;
 *  - each mapping row has two `SelectMenu`s whose accessible name holds the tab and "L1" / "L2";
 *  - the mapping save button is named /save mapping/i;
 *  - "Run check"; one "Clear binding" button per bound issuer inside that issuer's row (`tr`,
 *    `li` or role=row); an OpenFIGI switch (role switch or checkbox) named /openfigi/i;
 *  - a flagged OpenFIGI row sits in a `tr`, `li` or role=row holding its FIGI, and holds a
 *    `TraceButton` with `status={{ state: "limitation", count: <its flags> }}`.
 * Colours, classes and pixel sizes are never asserted.
 */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type * as DataTableModule from "@/components/application/table/data-table";
import { DataTable } from "@/components/application/table/data-table";
import type * as SelectMenuModule from "@/components/base/select/select-menu";
import { SelectMenu } from "@/components/base/select/select-menu";
import { AdminConsole } from "@/clean-sheet/AdminConsole";
import type * as TraceControlModule from "@/pages/library/parts/TraceControl";
import { TraceButton } from "@/pages/library/parts/TraceControl";
import { AccountSettings } from "./AccountSettings";
import { MarketFileSettings } from "./MarketFileSettings";

// The kit components are wrapped, not replaced: they draw as they do, and their props are seen.
vi.mock("@/components/application/table/data-table", async (importOriginal) => {
  const actual = await importOriginal<typeof DataTableModule>();
  return { ...actual, DataTable: vi.fn(actual.DataTable) };
});
vi.mock("@/components/base/select/select-menu", async (importOriginal) => {
  const actual = await importOriginal<typeof SelectMenuModule>();
  return { ...actual, SelectMenu: vi.fn(actual.SelectMenu) };
});
vi.mock("@/pages/library/parts/TraceControl", async (importOriginal) => {
  const actual = await importOriginal<typeof TraceControlModule>();
  return { ...actual, TraceButton: vi.fn(actual.TraceButton) };
});

const API = "/connected/admin/market";

const OPTIONS = {
  path: "/desk/rv-book.xlsx",
  interval_minutes: 60,
  enabled: true,
  bands: {
    leverage: [5.5, 7],
    cover: [2.5, 2],
    fcf_debt: [5, 0],
    liquidity: [1.5, 1],
    covenant_headroom: [15, 5],
  },
};

const BICS = {
  Communications: ["Telecommunications", "Media"],
  "Consumer Discretionary": ["Retail Discretionary", "Leisure Facilities & Services"],
  Industrials: ["Transportation & Logistics"],
};

const KESTREL = {
  issuer: "id:kestrel",
  name: "Kestrel Telecom",
  figis: ["BBG000KESTR1", "BBG000KESTR2"],
  rows: [
    { tab: "Telecoms", line: 12 },
    { tab: "Telecoms", line: 13 },
  ],
};
const LUMEN = {
  issuer: "id:lumen",
  name: "Lumen Cable",
  figis: ["BBG000LUMEN1"],
  rows: [{ tab: "Cable", line: 5 }],
};

/** A full status: every section holds rows, every value distinct so a text can name its section. */
const FULL = {
  options: OPTIONS,
  last_read: "2026-12-01T10:00:00+00:00",
  last_error: "Tab Cable was not found in the workbook.",
  row_count: 469,
  stale: true,
  history: [
    {
      read_at: "2026-12-01T11:00:00+00:00",
      row_count: null,
      error: "Tab Cable was not found in the workbook.",
    },
    { read_at: "2026-12-01T10:00:00+00:00", row_count: 469, error: null },
    {
      read_at: "2026-11-30T10:00:00+00:00",
      row_count: null,
      error: "Header row not found on Towers.",
    },
  ],
  reader: "running",
  in_flight_since: null,
  tabs: [
    {
      tab: "Telecoms",
      result: "rows",
      rows: 412,
      kept: false,
      rows_read_at: "2026-12-01T10:00:00+00:00",
      notes: ["Two rows have no ISIN."],
      sector: { l1: "Communications", l2: "Telecommunications" },
    },
    {
      tab: "Cable",
      result: "tab not found",
      rows: 38,
      kept: true,
      rows_read_at: "2026-11-30T10:00:00+00:00",
      notes: [],
      sector: { l1: "Communications", l2: "Media" },
    },
    {
      tab: "Towers",
      result: "header changed: Maturity date moved from column F to G",
      rows: 19,
      kept: true,
      rows_read_at: "2026-11-29T10:00:00+00:00",
      notes: [],
      sector: null,
    },
  ],
  header_changes: ["header changed: Towers, Maturity date moved from column F to G"],
  notices: [],
  mapping: [
    { tab: "Telecoms", l1: "Communications", l2: "Telecommunications" },
    { tab: "Cable", l1: "Communications", l2: "Media" },
  ],
  bics: BICS,
  aliases: [{ name: "Kestrel Telecom Holdings plc", borrower_name: "Kestrel Group plc" }],
  unmatched: [
    { issuer: "id:harbour", name: "Harbour Towers", reason: "no RV book row has this name" },
  ],
  unmatched_borrowers: ["Quillfeather Networks"],
  sector_notes: [
    {
      tab: "Telecoms",
      line: 41,
      l1: "Communications",
      l2: "Telecommunications",
      reason: "the sector word differs from the tab mapping",
    },
  ],
  openfigi: {
    enabled: true,
    state: "idle",
    last_run: "2026-12-01T09:00:00+00:00",
    checked_read_at: "2026-12-01T10:00:00+00:00",
    failures: ["OpenFIGI refused batch 3: rate limited"],
    skipped: [{ tab: "Cable", line: 7, reason: "no Borrower Name" }],
    flags: [
      {
        figi: "BBG000FLAG01",
        tab: "Telecoms",
        line: 12,
        borrower_name: "Kestrel Group plc",
        issuer: "id:kestrel",
        flags: ["name differs", "sector differs"],
        failure: null,
        returned_name: "KESTREL TELECOM PLC",
        market_sector: "Corp",
        security_type: "Global",
      },
      {
        figi: "BBG000FLAG02",
        tab: "Cable",
        line: 5,
        borrower_name: "Lumen Cable Ltd",
        issuer: null,
        flags: ["no issuer match"],
        failure: "no figi returned for this row",
        returned_name: null,
        market_sector: null,
        security_type: null,
      },
    ],
  },
  bindings: [KESTREL, LUMEN],
};

/** No rows anywhere (the empty-list case), but the BICS list is still sent. */
const EMPTY = {
  ...FULL,
  last_read: null,
  last_error: null,
  row_count: null,
  stale: false,
  history: [],
  reader: "not started",
  tabs: [],
  header_changes: [],
  notices: [],
  mapping: [],
  aliases: [],
  unmatched: [],
  unmatched_borrowers: [],
  sector_notes: [],
  openfigi: {
    enabled: false,
    state: "idle",
    last_run: null,
    checked_read_at: null,
    failures: [],
    skipped: [],
    flags: [],
  },
  bindings: [],
};

function withCheck(state: "idle" | "running", enabled = true) {
  return { ...EMPTY, openfigi: { ...EMPTY.openfigi, enabled, state } };
}

type Reply = { status?: number; body: unknown };
type Seen = { url: string; method: string; body: unknown };

/**
 * Mocked fetch. The reply is a plain object with an immediately resolved `json()`, so the page's
 * `request` works under fake timers too. `seen` records every call.
 */
function stubFetch(handle: (seen: Seen) => Reply) {
  const seen: Seen[] = [];
  const mock = vi.fn<typeof globalThis.fetch>((input, init) => {
    const call: Seen = {
      url: typeof input === "string" ? input : "(not a string url)",
      method: init?.method ?? "GET",
      body: typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined,
    };
    seen.push(call);
    const { status = 200, body } = handle(call);
    return Promise.resolve({
      ok: status >= 200 && status < 300,
      status,
      json: () => Promise.resolve(body),
    } as unknown as Response);
  });
  vi.stubGlobal("fetch", mock);
  return seen;
}

const gets = (seen: Seen[]) => seen.filter((call) => call.method === "GET" && call.url === API);
const posts = (seen: Seen[]) => seen.filter((call) => call.method === "POST");

/** Whether the page shows the text, as text or as the value of a field. */
function shown(text: string): boolean {
  if (document.body.textContent.includes(text)) return true;
  return Array.from(
    document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input, textarea"),
  ).some((field) => field.value.includes(text));
}
function expectShown(...texts: string[]) {
  for (const text of texts) expect(shown(text), `the page shows "${text}"`).toBe(true);
}

const ROW = "tr, li, [role='row']";
function rowOf(element: Element): HTMLElement {
  const row = element.closest<HTMLElement>(ROW);
  if (!row) throw new Error("the element is not inside a row or list item");
  return row;
}

async function loaded() {
  await screen.findByRole("heading", { name: /market file|rv book/i });
  await waitFor(() => {
    expect(screen.queryByText(/Loading/)).toBeNull();
  });
}

/** react-aria's select opens on a mouse press and takes an option on a mouse press. */
function press(element: Element) {
  const pointer = { button: 0, pointerType: "mouse", pointerId: 1 };
  fireEvent.pointerDown(element, pointer);
  fireEvent.pointerUp(element, pointer);
  fireEvent.click(element);
}
function selectOf(tab: string, level: "L1" | "L2") {
  return screen.getByRole("button", {
    name: new RegExp(`${tab}.*\\b${level}\\b|\\b${level}\\b.*${tab}`),
  });
}
function optionsOf(button: HTMLElement): string[] {
  press(button);
  return within(screen.getByRole("listbox"))
    .getAllByRole("option")
    .map((option) => option.textContent);
}
async function closed() {
  await waitFor(() => {
    expect(screen.queryByRole("listbox")).toBeNull();
  });
}
async function choose(button: HTMLElement, name: string) {
  press(button);
  press(within(screen.getByRole("listbox")).getByRole("option", { name }));
  await closed();
}

beforeEach(() => {
  vi.mocked(DataTable).mockClear();
  vi.mocked(SelectMenu).mockClear();
  vi.mocked(TraceButton).mockClear();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("U11-M01 puts the failed read and exact zero above staged settings and re-reads through GET", async () => {
  const failure = "Missing market columns: Fitch date.";
  const unavailable = "Market file settings could not be loaded.";
  const stale = {
    ...EMPTY,
    last_read: FULL.last_read,
    last_error: failure,
    row_count: 0,
    stale: true,
  };
  const current = {
    ...FULL,
    last_error: null,
    stale: false,
    history: FULL.history.filter((entry) => entry.error === null),
  };
  const replies = [
    { status: 503, body: { error: unavailable } },
    { body: stale },
    { body: current },
  ];
  const seen = stubFetch((call) => {
    expect(call).toEqual({ url: API, method: "GET", body: undefined });
    const reply = replies.shift();
    if (!reply) throw new Error("Unexpected market status read");
    return reply;
  });
  render(<MarketFileSettings />);

  const openingError = await screen.findByRole("alert");
  expect(openingError).toHaveTextContent(unavailable);
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));

  const market = within(screen.getByRole("region", { name: /market file|rv book/i }));
  const failed = await market.findByText("Last read failed. " + failure);
  const lastRead = market.getByText(/1 Dec 2026,?\s+10:00/u);
  const utc = market.getByText(/\bUTC\b/u);
  const staleFlag = market.getByText("Stale");
  const zero = market.getByText(/^(?:0(?: instrument rows)?|instrument rows\s*0)$/iu);
  const path = market.getByLabelText(/^Market file path/i);
  const after = Node.DOCUMENT_POSITION_FOLLOWING;
  for (const detail of [failed, lastRead, utc, staleFlag, zero]) {
    expect(detail).toBeVisible();
    expect(detail.compareDocumentPosition(path) & after).toBe(after);
  }
  expect(path).toHaveValue("/desk/rv-book.xlsx");
  expect(market.getByLabelText("Read interval (minutes)")).toHaveValue(60);

  fireEvent.click(market.getByRole("button", { name: "Refresh status" }));
  expect(await market.findByText("Market file status refreshed.")).toBeVisible();
  expect(market.queryByText("Stale")).toBeNull();
  expect(market.queryByText("Last read failed. " + failure)).toBeNull();
  expect(
    market.getByText(/^(?:469(?: instrument rows)?|instrument rows\s*469)$/iu, { selector: "dd" }),
  ).toBeVisible();
  const history = market.getByRole("button", { name: "Read history" });
  if (history.getAttribute("aria-expanded") !== "true") fireEvent.click(history);
  const historyDate = await market.findByText(
    (text, node) => text === "1 Dec 2026, 10:00 UTC" && Boolean(node?.closest("li")),
  );
  expect(within(rowOf(historyDate)).getByText("469 instrument rows")).toBeVisible();
  expect(gets(seen)).toHaveLength(3);
  expect(posts(seen)).toHaveLength(0);
});

describe("K7-1 each section of the page draws from the status", () => {
  it("keeps the id market-file", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    expect(document.getElementById("market-file")).not.toBeNull();
  });

  it("draws the path, interval, switch and bands as the settings form", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    expect(screen.getByLabelText(/path/i)).toHaveValue("/desk/rv-book.xlsx");
    expect(screen.getByLabelText("Read interval (minutes)")).toHaveValue(60);
    expect(screen.getByRole("checkbox", { name: "Enable scheduled reads" })).toBeChecked();
    expect(screen.getByLabelText("Gross or net leverage (x) warm")).toHaveValue(5.5);
    expect(screen.getByLabelText("Gross or net leverage (x) hot")).toHaveValue(7);
    expect(screen.getByLabelText("Covenant headroom (pp) hot")).toHaveValue(5);
  });

  it("draws the last read with the stale mark, the last error and the read history", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    expectShown(
      "1 Dec 2026, 10:00",
      "Stale",
      "Tab Cable was not found in the workbook.",
      "Header row not found on Towers.",
      "30 Nov 2026",
    );
  });

  it("draws no stale mark for a read that is not stale", async () => {
    stubFetch(() => ({ body: { ...FULL, stale: false } }));
    render(<MarketFileSettings />);
    await loaded();
    expect(shown("Stale")).toBe(false);
  });

  it("draws the rows per tab and each tab's result, with the tab notes", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    expectShown(
      "Telecoms",
      "412",
      "Cable",
      "38",
      "tab not found",
      "Towers",
      "19",
      "header changed: Maturity date moved from column F to G",
      "Two rows have no ISIN.",
    );
  });

  it("draws the header-change reports", async () => {
    stubFetch(() => ({ body: { ...FULL, tabs: [] } }));
    render(<MarketFileSettings />);
    await loaded();
    expectShown("header changed: Towers, Maturity date moved from column F to G");
  });

  it("draws the alias list", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    expectShown("Kestrel Telecom Holdings plc", "Kestrel Group plc");
  });

  it("draws the two unmatched lists and the sector notes", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    expectShown(
      "Harbour Towers",
      "no RV book row has this name",
      "Quillfeather Networks",
      "the sector word differs from the tab mapping",
    );
  });

  it("draws the OpenFIGI switch on, Run check, the failures, the skipped rows and the flagged rows", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    const toggles = [...screen.queryAllByRole("switch"), ...screen.queryAllByRole("checkbox")];
    const openfigi = toggles.find((toggle) =>
      /openfigi/i.test(
        toggle.getAttribute("aria-label") ?? toggle.closest("label")?.textContent ?? "",
      ),
    );
    expect(openfigi, "an OpenFIGI switch").toBeDefined();
    expect(openfigi).toBeChecked();
    expect(screen.getByRole("button", { name: "Run check" })).toBeInTheDocument();
    expectShown(
      "OpenFIGI refused batch 3: rate limited",
      "no Borrower Name",
      "BBG000FLAG01",
      "KESTREL TELECOM PLC",
      "name differs",
      "sector differs",
      "BBG000FLAG02",
      "no figi returned for this row",
      "no issuer match",
    );
  });

  it("draws the bindings: each issuer's name, its FIGIs and its tab and line rows", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    const clear = screen.getAllByRole("button", { name: /clear binding/i });
    expect(clear).toHaveLength(2);
    const kestrel = clear.map(rowOf).find((row) => row.textContent.includes("Kestrel Telecom"));
    expect(kestrel, "a row for Kestrel Telecom").toBeDefined();
    const text = kestrel?.textContent ?? "";
    expect(text).toContain("BBG000KESTR1");
    expect(text).toContain("BBG000KESTR2");
    expect(text).toMatch(/Telecoms\D{0,12}12\b/);
    expect(text).toMatch(/Telecoms\D{0,12}13\b/);
    const lumen = clear.map(rowOf).find((row) => row.textContent.includes("Lumen Cable"));
    expect(lumen?.textContent).toContain("BBG000LUMEN1");
    expect(lumen?.textContent ?? "").toMatch(/Cable\D{0,12}5\b/);
  });

  it("gives each flagged OpenFIGI row a TraceButton in the limitation state with its flag count", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    const statuses = vi.mocked(TraceButton).mock.calls.map(([props]) => props.status);
    expect(statuses).toContainEqual({ state: "limitation", count: 2 });
    expect(statuses).toContainEqual({ state: "limitation", count: 1 });
    for (const [figi, count] of [
      ["BBG000FLAG01", 2],
      ["BBG000FLAG02", 1],
    ] as const) {
      const row = rowOf(screen.getAllByText(figi)[0] as HTMLElement);
      const trace = row.querySelector('[data-trace-state="limitation"]');
      expect(trace, `a limitation TraceButton in the row of ${figi}`).not.toBeNull();
      const words = `${trace?.getAttribute("aria-label") ?? ""} ${trace?.getAttribute("aria-description") ?? ""}`;
      expect(words).toContain(`${String(count)} limitation${count === 1 ? "" : "s"}`);
    }
  });

  it("makes each flag row's trace an inline toggle: aria-expanded, no aria-haspopup", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    const row = rowOf(screen.getAllByText("BBG000FLAG01")[0] as HTMLElement);
    const trace = row.querySelector('[data-trace-state="limitation"]');
    expect(trace).not.toBeNull();
    expect(trace).not.toHaveAttribute("aria-haspopup");
    expect(trace).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(trace as Element);
    expect(trace).toHaveAttribute("aria-expanded", "true");
  });

  it("holds the flag row at 32 px: the trace sits in a -my-1.5 self-center box (measured 40 px without, 32 with)", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    const row = rowOf(screen.getAllByText("BBG000FLAG01")[0] as HTMLElement);
    const box = row.querySelector('[data-trace-state="limitation"]')?.parentElement;
    expect(box?.className.split(/\s+/u)).toEqual(
      expect.arrayContaining(["-my-1.5", "self-center"]),
    );
  });
});

describe("K7-2 the tab mapping table", () => {
  it("is a DataTable of 32 px rows, one row per read tab, and L1 and L2 are SelectMenus from bics", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    const tables = vi.mocked(DataTable).mock.calls.map(([props]) => props);
    const mapping = tables.find((props) => /mapping/i.test(props.label));
    expect(mapping, "a DataTable labelled as the mapping").toBeDefined();
    expect(mapping?.rowHeight).toBe(32);
    // C-S4-T7-M1 (coordinator): mapping rows come from status.tabs
    expect(mapping?.rows).toHaveLength(3);
    expect(screen.getByRole("region", { name: mapping?.label })).toBeInTheDocument();
    const menus = vi.mocked(SelectMenu).mock.calls.map(([props]) => props);
    const l1 = menus.filter((props) => /\bL1\b/.test(props.label));
    const l2 = menus.filter((props) => /\bL2\b/.test(props.label));
    expect(l1.length).toBeGreaterThanOrEqual(2);
    expect(l2.length).toBeGreaterThanOrEqual(2);
    for (const props of l1) {
      expect(props.options.map((option) => option.value)).toEqual(Object.keys(BICS));
    }
    const telecomsL2 = l2.find((props) => props.label.includes("Telecoms"));
    expect(telecomsL2?.options.map((option) => option.value)).toEqual(BICS.Communications);
    expect(telecomsL2?.value).toBe("Telecommunications");
  });

  it("limits the L2 options to the chosen L1's groups", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    expect(optionsOf(selectOf("Telecoms", "L1"))).toEqual(Object.keys(BICS));
    fireEvent.keyDown(screen.getByRole("listbox"), { key: "Escape" });
    await closed();
    await choose(selectOf("Telecoms", "L1"), "Consumer Discretionary");
    expect(selectOf("Telecoms", "L1")).toHaveTextContent("Consumer Discretionary");
    expect(optionsOf(selectOf("Telecoms", "L2"))).toEqual(BICS["Consumer Discretionary"]);
  });

  it("saves the whole table with the mapping action", async () => {
    const seen = stubFetch((call) => ({
      body:
        call.method === "POST"
          ? {
              ...FULL,
              mapping: [
                {
                  tab: "Telecoms",
                  l1: "Consumer Discretionary",
                  l2: "Leisure Facilities & Services",
                },
                { tab: "Cable", l1: "Communications", l2: "Media" },
              ],
            }
          : FULL,
    }));
    render(<MarketFileSettings />);
    await loaded();
    await choose(selectOf("Telecoms", "L1"), "Consumer Discretionary");
    await choose(selectOf("Telecoms", "L2"), "Leisure Facilities & Services");
    fireEvent.click(screen.getByRole("button", { name: /save mapping/i }));
    await waitFor(() => {
      expect(posts(seen)).toHaveLength(1);
    });
    expect(posts(seen)[0]).toMatchObject({
      url: API,
      body: {
        action: "mapping",
        mapping: [
          { tab: "Telecoms", l1: "Consumer Discretionary", l2: "Leisure Facilities & Services" },
          { tab: "Cable", l1: "Communications", l2: "Media" },
        ],
      },
    });
    await waitFor(() => {
      expect(selectOf("Telecoms", "L1")).toHaveTextContent("Consumer Discretionary");
    });
  });

  it("shows the server's text when a save is refused with 400", async () => {
    const refusal =
      "Telecoms: Leisure Facilities & Services is not a group of Consumer Discretionary.";
    stubFetch((call) =>
      call.method === "POST" ? { status: 400, body: { error: refusal } } : { body: FULL },
    );
    render(<MarketFileSettings />);
    await loaded();
    await choose(selectOf("Telecoms", "L1"), "Consumer Discretionary");
    await choose(selectOf("Telecoms", "L2"), "Retail Discretionary");
    fireEvent.click(screen.getByRole("button", { name: /save mapping/i }));
    expect(await screen.findByText(refusal)).toBeInTheDocument();
  });
});

describe("K7-3 an empty list draws nothing for its table", () => {
  it("draws no table, grid or column heading when every list is empty", async () => {
    stubFetch(() => ({ body: EMPTY }));
    render(<MarketFileSettings />);
    await loaded();
    expect(screen.queryAllByRole("grid")).toHaveLength(0);
    expect(screen.queryAllByRole("table")).toHaveLength(0);
    expect(screen.queryAllByRole("columnheader")).toHaveLength(0);
    expect(screen.queryAllByRole("region", { name: /mapping|alias|binding/i })).toHaveLength(0);
    expect(screen.queryAllByRole("button", { name: /clear binding/i })).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /save mapping/i })).toBeNull();
    for (const [props] of vi.mocked(DataTable).mock.calls) {
      expect(props.rows.length, `DataTable "${props.label}" is given no rows`).toBeGreaterThan(0);
    }
  });

  it("still draws the settings form when every list is empty", async () => {
    stubFetch(() => ({ body: EMPTY }));
    render(<MarketFileSettings />);
    await loaded();
    expect(screen.getByLabelText(/path/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save settings" })).toBeInTheDocument();
  });
});

describe("K7-4 polling while a check runs", () => {
  async function flush(ms = 0) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  }

  it("re-reads the status every 5 seconds while the check runs, and stops when it does not", async () => {
    vi.useFakeTimers();
    let state: "idle" | "running" = "running";
    const seen = stubFetch(() => ({ body: withCheck(state) }));
    render(<MarketFileSettings />);
    await flush();
    expect(gets(seen)).toHaveLength(1);
    await flush(4999);
    expect(gets(seen)).toHaveLength(1);
    await flush(1);
    expect(gets(seen)).toHaveLength(2);
    await flush(5000);
    expect(gets(seen)).toHaveLength(3);
    state = "idle";
    await flush(5000);
    expect(gets(seen)).toHaveLength(4);
    await flush(60_000);
    expect(gets(seen)).toHaveLength(4);
  });

  it("does not poll when the first status is idle", async () => {
    vi.useFakeTimers();
    const seen = stubFetch(() => ({ body: withCheck("idle") }));
    render(<MarketFileSettings />);
    await flush();
    await flush(60_000);
    expect(gets(seen)).toHaveLength(1);
  });

  it("stops polling when the page goes away", async () => {
    vi.useFakeTimers();
    const seen = stubFetch(() => ({ body: withCheck("running") }));
    const page = render(<MarketFileSettings />);
    await flush();
    await flush(5000);
    const before = gets(seen).length;
    expect(before).toBeGreaterThanOrEqual(2);
    page.unmount();
    await flush(60_000);
    expect(gets(seen)).toHaveLength(before);
  });

  it("re-reads at most 1,000 times however long the check shows as running", async () => {
    vi.useFakeTimers();
    const seen = stubFetch(() => ({ body: withCheck("running") }));
    render(<MarketFileSettings />);
    await flush();
    for (let tick = 0; tick < 1100; tick += 1) await flush(5000);
    // The first read is the load; the re-reads are the rest. At most 1,000 of them, and the
    // bound is reached (a page that never polled would also stay under it).
    expect(gets(seen).length).toBeGreaterThanOrEqual(1000);
    expect(gets(seen).length).toBeLessThanOrEqual(1001);
    const reached = gets(seen).length;
    await flush(60_000);
    expect(gets(seen)).toHaveLength(reached);
  }, 120_000);

  it("posts the check action on Run check and then polls while the status says running", async () => {
    vi.useFakeTimers();
    const seen = stubFetch((call) => ({
      body: call.method === "POST" ? withCheck("running") : withCheck("idle"),
    }));
    render(<MarketFileSettings />);
    await flush();
    fireEvent.click(screen.getByRole("button", { name: "Run check" }));
    await flush();
    expect(posts(seen)).toHaveLength(1);
    expect(posts(seen)[0]).toMatchObject({ url: API, body: { action: "check" } });
    const before = gets(seen).length;
    await flush(5000);
    expect(gets(seen).length).toBeGreaterThan(before);
  });
});

describe("K7-4b the OpenFIGI switch", () => {
  it("posts the openfigi action with the new value", async () => {
    const seen = stubFetch((call) => ({
      body: call.method === "POST" ? withCheck("idle", false) : withCheck("idle", true),
    }));
    render(<MarketFileSettings />);
    await loaded();
    const toggles = [...screen.queryAllByRole("switch"), ...screen.queryAllByRole("checkbox")];
    const openfigi = toggles.find((toggle) =>
      /openfigi/i.test(
        toggle.getAttribute("aria-label") ?? toggle.closest("label")?.textContent ?? "",
      ),
    );
    expect(openfigi, "an OpenFIGI switch").toBeDefined();
    fireEvent.click(openfigi as HTMLElement);
    await waitFor(() => {
      expect(posts(seen)).toHaveLength(1);
    });
    expect(posts(seen)[0]).toMatchObject({
      url: API,
      body: { action: "openfigi", enabled: false },
    });
  });
});

describe("K7-5 clearing a binding", () => {
  const kestrelClear = () =>
    screen
      .getAllByRole("button", { name: /clear binding/i })
      .find((button) => rowOf(button).textContent.includes("Kestrel Telecom")) as HTMLElement;

  it("asks first, then posts exactly the clear_binding action and draws the returned status", async () => {
    const seen = stubFetch((call) => ({
      body: call.method === "POST" ? { ...FULL, bindings: [LUMEN] } : FULL,
    }));
    render(<MarketFileSettings />);
    await loaded();
    fireEvent.click(kestrelClear());
    const dialog = await screen.findByRole("dialog", { name: /clear the binding for kestrel/i });
    expect(posts(seen)).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Confirm clear binding" }));
    await waitFor(() => {
      expect(posts(seen)).toHaveLength(1);
    });
    expect(posts(seen)[0]?.url).toBe(API);
    expect(posts(seen)[0]?.body).toStrictEqual({ action: "clear_binding", issuer: "id:kestrel" });
    await waitFor(() => {
      expect(screen.queryAllByRole("button", { name: /clear binding/i })).toHaveLength(1);
    });
    const left = screen.getByRole("button", { name: /clear binding/i });
    expect(rowOf(left).textContent).toContain("Lumen Cable");
    expect(shown("BBG000KESTR1")).toBe(false);
  });

  it("sends nothing when the confirmation is cancelled", async () => {
    const seen = stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    fireEvent.click(kestrelClear());
    const dialog = await screen.findByRole("dialog", { name: /clear the binding for kestrel/i });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await act(async () => {
      await Promise.resolve();
    });
    expect(posts(seen)).toHaveLength(0);
    expect(screen.getAllByRole("button", { name: /clear binding/i })).toHaveLength(2);
  });

  it("shows the server's text when the clear is refused with 400, and keeps the binding", async () => {
    const refusal = "That binding cannot be cleared.";
    stubFetch((call) =>
      call.method === "POST" ? { status: 400, body: { error: refusal } } : { body: FULL },
    );
    render(<MarketFileSettings />);
    await loaded();
    fireEvent.click(kestrelClear());
    const dialog = await screen.findByRole("dialog", { name: /clear the binding for kestrel/i });
    fireEvent.click(within(dialog).getByRole("button", { name: "Confirm clear binding" }));
    expect(await screen.findByText(refusal)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /clear binding/i })).toHaveLength(2);
  });
});

it("U11-M03 names the binding confirmation and focuses Cancel before any write", async () => {
  const nativeConfirmation = vi.spyOn(window, "confirm").mockReturnValue(false);
  const refusal = "That binding cannot be cleared.";
  let refuse = true;
  const seen = stubFetch((call) => {
    if (call.method === "GET") return { body: FULL };
    expect(call).toEqual({
      url: API,
      method: "POST",
      body: { action: "clear_binding", issuer: "id:kestrel" },
    });
    return refuse
      ? { status: 400, body: { error: refusal } }
      : { body: { ...FULL, bindings: [LUMEN] } };
  });
  render(<MarketFileSettings />);

  const name = { name: /clear.*(?:binding.*kestrel|kestrel.*binding)/i };
  const openedDialog = () =>
    screen.queryByRole("alertdialog", name) ?? screen.queryByRole("dialog", name);
  const open = async () => {
    fireEvent.click(
      await screen.findByRole("button", { name: "Clear binding for Kestrel Telecom" }),
    );
    expect(nativeConfirmation).not.toHaveBeenCalled();
    const dialog = await waitFor(() => openedDialog() ?? screen.getByRole("alertdialog", name));
    expect(dialog).toHaveTextContent(
      "Its stored FIGIs are forgotten; the issuer is matched again by name the next time this page loads.",
    );
    return dialog;
  };
  const confirm = (dialog: HTMLElement) =>
    fireEvent.click(
      within(dialog).getByRole("button", { name: /^(?:confirm|clear).*\bbinding\b/i }),
    );
  let dialog = await open();
  const cancel = within(dialog).getByRole("button", { name: "Cancel" });
  expect(cancel).toHaveFocus();
  expect(posts(seen)).toHaveLength(0);
  fireEvent.click(cancel);
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
  expect(posts(seen)).toHaveLength(0);

  dialog = await open();
  confirm(dialog);
  expect(await screen.findByText(refusal)).toBeVisible();
  expect(posts(seen)).toHaveLength(1);
  expect(screen.getByText(/BBG000KESTR1/u)).toBeVisible();
  expect(screen.getByText("Lumen Cable")).toBeVisible();

  refuse = false;
  confirm(openedDialog() ?? (await open()));
  expect(await screen.findByText("Binding cleared.")).toBeVisible();
  expect(posts(seen)).toHaveLength(2);
  expect(screen.queryByText(/BBG000KESTR1/u)).toBeNull();
  expect(screen.getByText("Lumen Cable")).toBeVisible();
});

describe("K7-6 a non-admin sees none of the controls", () => {
  it("draws no field, button or table when the server answers 403", async () => {
    const seen = stubFetch(() => ({
      status: 403,
      body: { error: "Only an Admin can manage the market file." },
    }));
    render(<MarketFileSettings />);
    await waitFor(() => {
      expect(seen).toHaveLength(1);
    });
    await act(async () => {
      await new Promise((done) => setTimeout(done, 0));
    });
    expect(screen.queryAllByRole("textbox")).toHaveLength(0);
    expect(screen.queryAllByRole("spinbutton")).toHaveLength(0);
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
    expect(screen.queryAllByRole("switch")).toHaveLength(0);
    expect(screen.queryAllByRole("grid")).toHaveLength(0);
    expect(
      screen.queryAllByRole("button", { name: /save|refresh|run check|clear binding/i }),
    ).toHaveLength(0);
    expect(posts(seen)).toHaveLength(0);
  });

  it("is not mounted for a reader on the settings page", async () => {
    const seen = stubFetch((call) =>
      call.url === "/auth/me"
        ? { body: { account: { id: 4, display_name: "Casey", profile_type: "reader" } } }
        : { body: {} },
    );
    render(<AccountSettings signIn readOnly={false} signal={false} />);
    expect(await screen.findByText("Casey · Reader")).toBeInTheDocument();
    expect(seen.some((call) => call.url === API)).toBe(false);
    expect(screen.queryByRole("heading", { name: /market file|rv book/i })).toBeNull();
  });
});

describe("K7-7 the admin console keeps its one link", () => {
  it("has exactly one link to the page, worded Market file settings or the proposed RV book settings", async () => {
    stubFetch((call) => {
      if (call.url === "/auth/me")
        return { body: { account: { id: 1, display_name: "Casey", profile_type: "admin" } } };
      if (call.url === "/connected/context")
        return {
          body: {
            run: { as_of: "2026-11-28", pathway: "credit_snapshot", case_kind: "public" },
            identity: { issuer_name: "", issuer_id: "" },
            copilot_models: {},
            submission_caps_usd: {},
            run_access: { can_prepare: true, analyst_name: "Casey" },
          },
        };
      return { status: 404, body: { error: "Not found." } };
    });
    render(<AdminConsole mode="live" readOnly={false} signIn signal={false} />);
    // The link is drawn once the profile is known to be an admin's.
    await waitFor(() => {
      expect(
        screen
          .getAllByRole("link")
          .filter((link) => link.getAttribute("href")?.endsWith("#market-file")),
      ).not.toHaveLength(0);
    });
    await act(async () => {
      await new Promise((done) => setTimeout(done, 0));
    });
    const links = screen
      .getAllByRole("link")
      .filter((link) => link.getAttribute("href")?.endsWith("#market-file"));
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "/settings#market-file");
    // "RV book settings" is proposed copy (plan §3.6); today's words are also accepted.
    expect(links[0]?.textContent).toMatch(/^(Market file settings|RV book settings)$/);
    expect(links[0]).toHaveClass("inline-flex", "min-h-8", "items-center");
  });
});

describe("K7-8 the path field help", () => {
  const helpOf = () => {
    const field = screen.getByLabelText(/path/i);
    return field.closest("label")?.textContent ?? "";
  };

  it("says XLSX only, because the server refuses .csv", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    expect(helpOf()).toMatch(/xlsx/i);
    expect(helpOf()).not.toMatch(/csv/i);
  });

  it("uses the proposed wording", async () => {
    stubFetch(() => ({ body: FULL }));
    render(<MarketFileSettings />);
    await loaded();
    // PROPOSED copy (coordinator, L-S4b2): the owner may reword it; change this line with it.
    expect(helpOf()).toContain("Absolute path to the RV book (.xlsx).");
  });
});

describe("RV-N the RV book notices", () => {
  const BLANK = "Currency blank, read as USD: Loans row 11";
  const OTHER = "Currency other than USD: Loans row 10 (EUR)";

  /** The list that follows the exact `Notices` heading, found through the heading. */
  const noticeList = () => {
    const heading = screen.getByRole("heading", { name: "Notices" });
    const list = heading.parentElement?.querySelector("ul");
    if (!list) throw new Error("no list under the Notices heading");
    return list;
  };
  const texts = () =>
    within(noticeList())
      .getAllByRole("listitem")
      .map((item) => item.textContent);

  it("draws each notice word for word, in the order sent, after Header changes", async () => {
    stubFetch(() => ({ body: { ...FULL, notices: [BLANK, OTHER] } }));
    render(<MarketFileSettings />);
    await loaded();
    const changes = screen.getByRole("heading", { name: "Header changes" });
    const notices = screen.getByRole("heading", { name: "Notices" });
    expect(texts()).toEqual([BLANK, OTHER]);
    expect(
      changes.compareDocumentPosition(notices) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("draws a repeated notice twice without a duplicate-key error", async () => {
    const errors = vi.spyOn(console, "error").mockImplementation(() => undefined);
    stubFetch(() => ({ body: { ...FULL, notices: [BLANK, OTHER, BLANK] } }));
    render(<MarketFileSettings />);
    await loaded();
    expect(texts()).toEqual([BLANK, OTHER, BLANK]);
    const logged = errors.mock.calls.map((call) => call.map(String).join(" "));
    expect(logged.filter((line) => /same key|unique "key"/i.test(line))).toEqual([]);
  });

  it("draws no Notices heading for an empty list", async () => {
    stubFetch(() => ({ body: { ...FULL, notices: [] } }));
    render(<MarketFileSettings />);
    await loaded();
    expect(screen.getByRole("heading", { name: "Header changes" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Notices" })).toBeNull();
  });

  it("draws notices when there are no header changes, and no Header changes heading", async () => {
    stubFetch(() => ({ body: { ...FULL, header_changes: [], notices: [BLANK, OTHER] } }));
    render(<MarketFileSettings />);
    await loaded();
    expect(texts()).toEqual([BLANK, OTHER]);
    expect(screen.queryByRole("heading", { name: "Header changes" })).toBeNull();
  });
});
