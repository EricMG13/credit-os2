/**
 * K7 additions (ruling C-S4-T7-M1): the mapping table is built from the tabs the reader read, and
 * a small alias editor posts the `aliases` action. Statuses are written by hand from the backend
 * shape (`react_frontend/market.py` `_act`: bodies `{action: "mapping", mapping: [{tab, l1, l2}]}`
 * and `{action: "aliases", aliases: [{name, borrower_name}]}`, exactly those keys). The page is read
 * through mocked fetch; nothing here calls production code to build an expected value.
 *
 * Names this key reads the new controls by (the report to the coordinator lists them):
 *  - one mapping row per entry of `status.tabs`; its `SelectMenu`s are named "<tab> L1" / "<tab> L2";
 *  - "Save mapping" posts only rows holding both L1 and L2; an incomplete row gets a hint text, not
 *    an alert; with no tabs there is no row and no "Save mapping" button;
 *  - the alias editor: every alias is a row of two textboxes named /issuer name/i and
 *    /borrower name/i, holding the stored values; a button "Add alias" appends an empty row; one
 *    button named /remove/i inside each row; a button "Save aliases" posts the full list;
 *  - BLANK FIELDS: "Save aliases" is disabled while any row has a blank (empty or whitespace)
 *    issuer or borrower name, and a hint is shown. A blank is never posted, and no error is needed.
 * Colours, classes and pixel sizes are never asserted.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type * as DataTableModule from "@/components/application/table/data-table";
import { DataTable } from "@/components/application/table/data-table";
import type * as SelectMenuModule from "@/components/base/select/select-menu";
import { SelectMenu } from "@/components/base/select/select-menu";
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

const API = "/connected/admin/market";

const BICS = {
  Communications: ["Telecommunications", "Media"],
  Technology: ["Software & Services", "Hardware"],
};

const TELECOMS_TAB = {
  tab: "Telecoms",
  result: "rows",
  rows: 412,
  kept: false,
  rows_read_at: "2026-12-01T10:00:00+00:00",
  notes: [],
  sector: null,
};
const SOFTWARE_TAB = { ...TELECOMS_TAB, tab: "Software", rows: 77 };

/** A fresh store whose reader has read two tabs: nothing mapped, no aliases. */
const FRESH = {
  options: {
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
  },
  last_read: "2026-12-01T10:00:00+00:00",
  last_error: null,
  row_count: 489,
  stale: false,
  history: [],
  reader: "running",
  in_flight_since: null,
  tabs: [TELECOMS_TAB, SOFTWARE_TAB],
  header_changes: [],
  notices: [],
  mapping: [] as { tab: string; l1: string; l2: string }[],
  bics: BICS,
  aliases: [] as { name: string; borrower_name: string }[],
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

const KESTREL = { name: "Kestrel Telecom Holdings plc", borrower_name: "Kestrel Group plc" };
const LUMEN = { name: "Lumen Cable Ltd", borrower_name: "Lumen Holdings" };
const WITH_ALIASES = { ...FRESH, aliases: [KESTREL, LUMEN] };

type Reply = { status?: number; body: unknown };
type Seen = { url: string; method: string; body: unknown };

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

const posts = (seen: Seen[]) => seen.filter((call) => call.method === "POST");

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
async function choose(button: HTMLElement, name: string) {
  press(button);
  press(within(screen.getByRole("listbox")).getByRole("option", { name }));
  await waitFor(() => {
    expect(screen.queryByRole("listbox")).toBeNull();
  });
}
/** The last props a SelectMenu of this label was drawn with. */
function lastMenu(label: string) {
  const calls = vi
    .mocked(SelectMenu)
    .mock.calls.map(([props]) => props)
    .filter((props) => props.label === label);
  return calls[calls.length - 1];
}

const issuerBoxes = () => screen.queryAllByRole("textbox", { name: /issuer name/i });
const borrowerBoxes = () => screen.queryAllByRole("textbox", { name: /borrower name/i });
function nth(boxes: HTMLElement[], index: number): HTMLElement {
  const box = boxes[index];
  if (!box) throw new Error(`no textbox at position ${String(index)}`);
  return box;
}
const issuerBox = (index: number) => nth(issuerBoxes(), index);
const borrowerBox = (index: number) => nth(borrowerBoxes(), index);
function type(box: HTMLElement, value: string) {
  fireEvent.change(box, { target: { value } });
}
function aliasRowHolding(value: string): HTMLElement {
  const box = issuerBoxes().find((candidate) => (candidate as HTMLInputElement).value === value);
  const row = box?.closest<HTMLElement>("tr, li, [role='row']");
  if (!row) throw new Error(`no alias row holds "${value}"`);
  return row;
}
const saveAliases = () => screen.getByRole("button", { name: /save aliases/i });

beforeEach(() => {
  vi.mocked(DataTable).mockClear();
  vi.mocked(SelectMenu).mockClear();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("K7-S1 the mapping rows come from the tabs the reader read", () => {
  it("draws one row per read tab on a fresh store, each with empty L1 and L2 menus", async () => {
    stubFetch(() => ({ body: FRESH }));
    render(<MarketFileSettings />);
    await loaded();
    const tables = vi.mocked(DataTable).mock.calls.map(([props]) => props);
    const mapping = tables.find((props) => /mapping/i.test(props.label));
    expect(mapping, "a DataTable labelled as the mapping").toBeDefined();
    expect(mapping?.rows).toHaveLength(2);
    for (const tab of ["Telecoms", "Software"]) {
      expect(lastMenu(`${tab} L1`)?.value, `${tab} L1 is empty`).toBeFalsy();
      expect(lastMenu(`${tab} L2`)?.value, `${tab} L2 is empty`).toBeFalsy();
      expect(selectOf(tab, "L1")).toBeInTheDocument();
      expect(selectOf(tab, "L2")).toBeInTheDocument();
    }
  });

  it("posts only the complete row: telecoms, in the server's {tab, l1, l2} shape", async () => {
    const telecoms = { tab: "Telecoms", l1: "Communications", l2: "Telecommunications" };
    const seen = stubFetch((call) => ({
      body: call.method === "POST" ? { ...FRESH, mapping: [telecoms] } : FRESH,
    }));
    render(<MarketFileSettings />);
    await loaded();
    await choose(selectOf("Telecoms", "L1"), "Communications");
    await choose(selectOf("Telecoms", "L2"), "Telecommunications");
    const save = screen.getByRole("button", { name: /save mapping/i });
    expect(save, "an incomplete software row does not block the save").toBeEnabled();
    fireEvent.click(save);
    await waitFor(() => {
      expect(posts(seen)).toHaveLength(1);
    });
    expect(posts(seen)[0]).toEqual({
      url: API,
      method: "POST",
      body: { action: "mapping", mapping: [telecoms] },
    });
  });

  it("shows the incomplete row as a hint, not an alert", async () => {
    stubFetch(() => ({ body: FRESH }));
    render(<MarketFileSettings />);
    await loaded();
    await choose(selectOf("Telecoms", "L1"), "Communications");
    await choose(selectOf("Telecoms", "L2"), "Telecommunications");
    expect(screen.queryByRole("alert")).toBeNull();
    // The hint names the incomplete tab (the tab name also heads its row, so look outside the table).
    const hint = screen
      .getAllByText(/Software/)
      .filter((node) => !node.closest("table, [role='grid']"));
    expect(hint.length, "a hint names the incomplete tab").toBeGreaterThan(0);
  });

  it("prefills a mapped tab from status.mapping and leaves an unmapped tab empty", async () => {
    const stored = { tab: "Telecoms", l1: "Communications", l2: "Telecommunications" };
    stubFetch(() => ({ body: { ...FRESH, mapping: [stored] } }));
    render(<MarketFileSettings />);
    await loaded();
    expect(selectOf("Telecoms", "L1")).toHaveTextContent("Communications");
    expect(selectOf("Telecoms", "L2")).toHaveTextContent("Telecommunications");
    expect(lastMenu("Software L1")?.value).toBeFalsy();
    expect(lastMenu("Software L2")?.value).toBeFalsy();
    expect(selectOf("Software", "L1")).not.toHaveTextContent("Communications");
    expect(selectOf("Software", "L1")).not.toHaveTextContent("Technology");
  });

  it("draws no mapping row and no Save mapping button when no tab was read", async () => {
    stubFetch(() => ({ body: { ...FRESH, tabs: [], mapping: [] } }));
    render(<MarketFileSettings />);
    await loaded();
    expect(screen.queryAllByRole("region", { name: /mapping/i })).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /save mapping/i })).toBeNull();
    const menus = vi.mocked(SelectMenu).mock.calls.filter(([props]) => /\bL1\b/.test(props.label));
    expect(menus).toHaveLength(0);
  });
});

describe("K7-S2 the alias editor", () => {
  it("draws the stored aliases as editable rows", async () => {
    stubFetch(() => ({ body: WITH_ALIASES }));
    render(<MarketFileSettings />);
    await loaded();
    expect(issuerBoxes().map((box) => (box as HTMLInputElement).value)).toEqual([
      KESTREL.name,
      LUMEN.name,
    ]);
    expect(borrowerBoxes().map((box) => (box as HTMLInputElement).value)).toEqual([
      KESTREL.borrower_name,
      LUMEN.borrower_name,
    ]);
  });

  it("adds a row and posts the aliases action with the full list", async () => {
    const added = { name: "Harbour Towers plc", borrower_name: "Harbour Group" };
    const seen = stubFetch((call) => ({
      body: call.method === "POST" ? { ...FRESH, aliases: [KESTREL, LUMEN, added] } : WITH_ALIASES,
    }));
    render(<MarketFileSettings />);
    await loaded();
    fireEvent.click(screen.getByRole("button", { name: /add alias/i }));
    expect(issuerBoxes()).toHaveLength(3);
    type(issuerBox(2), added.name);
    type(borrowerBox(2), added.borrower_name);
    fireEvent.click(saveAliases());
    await waitFor(() => {
      expect(posts(seen)).toHaveLength(1);
    });
    expect(posts(seen)[0]).toEqual({
      url: API,
      method: "POST",
      body: { action: "aliases", aliases: [KESTREL, LUMEN, added] },
    });
  });

  it("adds a first row to an empty list", async () => {
    const first = { name: "Harbour Towers plc", borrower_name: "Harbour Group" };
    const seen = stubFetch(() => ({ body: FRESH }));
    render(<MarketFileSettings />);
    await loaded();
    expect(issuerBoxes()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: /add alias/i }));
    type(issuerBox(0), first.name);
    type(borrowerBox(0), first.borrower_name);
    fireEvent.click(saveAliases());
    await waitFor(() => {
      expect(posts(seen)).toHaveLength(1);
    });
    expect(posts(seen)[0]?.body).toEqual({ action: "aliases", aliases: [first] });
  });

  it("removes a row and posts the list without it", async () => {
    const seen = stubFetch((call) => ({
      body: call.method === "POST" ? { ...FRESH, aliases: [LUMEN] } : WITH_ALIASES,
    }));
    render(<MarketFileSettings />);
    await loaded();
    fireEvent.click(within(aliasRowHolding(KESTREL.name)).getByRole("button", { name: /remove/i }));
    expect(issuerBoxes()).toHaveLength(1);
    fireEvent.click(saveAliases());
    await waitFor(() => {
      expect(posts(seen)).toHaveLength(1);
    });
    expect(posts(seen)[0]?.body).toEqual({ action: "aliases", aliases: [LUMEN] });
  });

  it("shows the server's text under role=alert when a save is refused with 400", async () => {
    const refusal = "The same alias is listed twice.";
    stubFetch((call) =>
      call.method === "POST" ? { status: 400, body: { error: refusal } } : { body: WITH_ALIASES },
    );
    render(<MarketFileSettings />);
    await loaded();
    fireEvent.click(screen.getByRole("button", { name: /add alias/i }));
    type(issuerBox(2), KESTREL.name);
    type(borrowerBox(2), KESTREL.borrower_name);
    fireEvent.click(saveAliases());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(refusal);
  });

  it("never posts a blank field: Save aliases is disabled and a hint is shown", async () => {
    const seen = stubFetch(() => ({ body: WITH_ALIASES }));
    render(<MarketFileSettings />);
    await loaded();
    expect(saveAliases(), "a clean list can be saved").toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: /add alias/i }));
    expect(saveAliases(), "an empty new row blocks the save").toBeDisabled();
    type(issuerBox(2), "Harbour Towers plc");
    type(borrowerBox(2), "   ");
    expect(saveAliases(), "a whitespace-only borrower name blocks the save").toBeDisabled();
    expect(document.body.textContent, "a hint says why").toMatch(/blank|both|fill|enter/i);
    fireEvent.click(saveAliases());
    expect(posts(seen)).toHaveLength(0);
    type(borrowerBox(2), "Harbour Group");
    expect(saveAliases()).toBeEnabled();
  });
});
