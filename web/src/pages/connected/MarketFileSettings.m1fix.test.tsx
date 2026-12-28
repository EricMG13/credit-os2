/**
 * Fix round 1 for C-S4-T7-M1 on the market file admin page: M1 a changed L1 must not delete the
 * stored mapping, M2 visible alias labels, L1 folded tab matching, L2 the L2 placeholder text,
 * L3 an edit typed during a save survives its reply. Statuses are written by hand from the backend
 * shape; the page is read through mocked fetch.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MarketFileSettings } from "./MarketFileSettings";

const BICS = {
  Communications: ["Telecommunications", "Media"],
  Technology: ["Software & Services", "Hardware"],
};
const TAB = {
  tab: "Telecoms",
  result: "rows",
  rows: 412,
  kept: false,
  rows_read_at: "2026-12-01T10:00:00+00:00",
  notes: [],
  sector: null,
};
const SOFTWARE = { ...TAB, tab: "Software", rows: 77 };
const STORED = { tab: "Telecoms", l1: "Communications", l2: "Telecommunications" };

const BASE = {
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
  tabs: [TAB],
  header_changes: [],
  notices: [],
  mapping: [STORED] as { tab: string; l1: string; l2: string }[],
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

type Seen = { method: string; body: unknown };
type Reply = { body: unknown; hold?: Promise<void> };

function stubFetch(handle: (seen: Seen) => Reply) {
  const seen: Seen[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof globalThis.fetch>(async (_input, init) => {
      const call: Seen = {
        method: init?.method ?? "GET",
        body: typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined,
      };
      seen.push(call);
      const { body, hold } = handle(call);
      if (hold) await hold;
      return { ok: true, status: 200, json: () => Promise.resolve(body) } as unknown as Response;
    }),
  );
  return seen;
}
const posts = (seen: Seen[]) => seen.filter((call) => call.method === "POST");

async function loaded() {
  await screen.findByRole("heading", { name: /market file|rv book/i });
  await waitFor(() => {
    expect(screen.queryByText(/Loading/)).toBeNull();
  });
  // The mapping row is drawn after the heading; wait for it so a loaded page is a drawn one.
  await screen.findAllByRole("button", { name: /\bL1\b/ });
}
function press(element: Element) {
  const pointer = { button: 0, pointerType: "mouse", pointerId: 1 };
  fireEvent.pointerDown(element, pointer);
  fireEvent.pointerUp(element, pointer);
  fireEvent.click(element);
}
async function choose(button: HTMLElement, name: string) {
  press(button);
  press(within(screen.getByRole("listbox")).getByRole("option", { name }));
  await waitFor(() => {
    expect(screen.queryByRole("listbox")).toBeNull();
  });
}
const selectOf = (tab: string, level: "L1" | "L2") =>
  screen.getByRole("button", { name: new RegExp(`${tab}.*\\b${level}\\b|\\b${level}\\b.*${tab}`) });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("M1 a stored tab mapping survives a changed L1", () => {
  it("posts the stored pair for an incomplete stored row, with the complete rows", async () => {
    const seen = stubFetch(() => ({ body: { ...BASE, tabs: [TAB, SOFTWARE] } }));
    render(<MarketFileSettings />);
    await loaded();
    await choose(selectOf("Software", "L1"), "Technology");
    await choose(selectOf("Software", "L2"), "Hardware");
    await choose(selectOf("Telecoms", "L1"), "Technology");
    fireEvent.click(screen.getByRole("button", { name: /save mapping/i }));
    await waitFor(() => {
      expect(posts(seen)).toHaveLength(1);
    });
    expect(posts(seen)[0]?.body).toEqual({
      action: "mapping",
      mapping: [STORED, { tab: "Software", l1: "Technology", l2: "Hardware" }],
    });
  });

  it("does not post an empty mapping when the only tab is incomplete", async () => {
    const seen = stubFetch(() => ({ body: BASE }));
    render(<MarketFileSettings />);
    await loaded();
    await choose(selectOf("Telecoms", "L1"), "Technology");
    fireEvent.click(screen.getByRole("button", { name: /save mapping/i }));
    await waitFor(() => {
      expect(posts(seen)).toHaveLength(1);
    });
    expect(posts(seen)[0]?.body).toEqual({ action: "mapping", mapping: [STORED] });
  });
});

describe("M2 the alias fields carry visible labels", () => {
  it("draws both column labels when an alias row exists", async () => {
    stubFetch(() => ({
      body: { ...BASE, aliases: [{ name: "Kestrel Telecom", borrower_name: "Kestrel Group" }] },
    }));
    render(<MarketFileSettings />);
    await loaded();
    expect(screen.getByText("Issuer name")).toBeTruthy();
    expect(screen.getByText("Borrower name in the RV book")).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "Issuer name, alias 1" })).toBeTruthy();
    expect(
      screen.getByRole("textbox", { name: "Borrower name in the RV book, alias 1" }),
    ).toBeTruthy();
  });
});

describe("L1 stored tabs match the read tabs by folded title", () => {
  it("prefills a read tab from a differently cased stored tab and draws one row", async () => {
    stubFetch(() => ({ body: { ...BASE, mapping: [{ ...STORED, tab: "TELECOMS" }] } }));
    render(<MarketFileSettings />);
    await loaded();
    expect(screen.getAllByRole("button", { name: /L1/ })).toHaveLength(1);
    expect(selectOf("Telecoms", "L1").textContent).toContain("Communications");
    expect(screen.queryByText("TELECOMS")).toBeNull();
  });
});

describe("L2 the L2 placeholder is visible", () => {
  it("shows the choose-L1-first text for a row with no L1", async () => {
    stubFetch(() => ({ body: { ...BASE, mapping: [] } }));
    render(<MarketFileSettings />);
    await loaded();
    // The kit select keeps its options in a hidden native select; the text must be drawn outside it.
    const drawn = screen.getByText("Choose an L1 sector first", {
      ignore: "option, select, script",
    });
    expect(drawn.closest("[aria-hidden='true'], select")).toBeNull();
  });
});

describe("L3 an edit typed during a save survives the reply", () => {
  it("keeps text typed into alias row 2 while the alias save is pending", async () => {
    let release: () => void = () => undefined;
    const hold = new Promise<void>((resolve) => {
      release = resolve;
    });
    const one = { name: "Kestrel Telecom", borrower_name: "Kestrel Group" };
    const two = { name: "Lumen Cable", borrower_name: "Lumen Holdings" };
    const body = { ...BASE, aliases: [one, two] };
    const seen = stubFetch((call) => (call.method === "POST" ? { body, hold } : { body }));
    render(<MarketFileSettings />);
    await loaded();
    fireEvent.click(screen.getByRole("button", { name: /save aliases/i }));
    await waitFor(() => {
      expect(posts(seen)).toHaveLength(1);
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Issuer name, alias 2" }), {
      target: { value: "Lumen Cable Ltd" },
    });
    release();
    await screen.findByText("Name aliases saved.");
    const box = screen.getByRole("textbox", { name: "Issuer name, alias 2" });
    expect((box as HTMLInputElement).value).toBe("Lumen Cable Ltd");
  });
});

describe("L-a the fold collapses inner whitespace", () => {
  it("matches a two-space read tab to its stored single-space mapping", async () => {
    stubFetch(() => ({
      body: {
        ...BASE,
        tabs: [{ ...TAB, tab: "Telecom  Media" }],
        mapping: [{ tab: "Telecom Media", l1: "Communications", l2: "Media" }],
      },
    }));
    render(<MarketFileSettings />);
    await loaded();
    expect(screen.getAllByRole("button", { name: /L1/ })).toHaveLength(1);
    expect(selectOf("Telecom Media", "L1").textContent).toContain("Communications");
  });
});

describe("L-b the borrower field name contains its visible label", () => {
  it("names the field with the visible label first (WCAG 2.5.3)", async () => {
    stubFetch(() => ({
      body: { ...BASE, aliases: [{ name: "Kestrel Telecom", borrower_name: "Kestrel Group" }] },
    }));
    render(<MarketFileSettings />);
    await loaded();
    const field = screen.getByRole("textbox", { name: /borrower name/i });
    expect(field.getAttribute("aria-label")).toContain("Borrower name in the RV book");
  });
});

describe("L-d the kept-tabs hint agrees with its subject", () => {
  it("uses the plural form for two tabs and the singular for one", async () => {
    stubFetch(() => ({
      body: {
        ...BASE,
        tabs: [TAB, SOFTWARE],
        mapping: [STORED, { tab: "Software", l1: "Technology", l2: "Hardware" }],
      },
    }));
    render(<MarketFileSettings />);
    await loaded();
    await choose(selectOf("Telecoms", "L1"), "Technology");
    expect(screen.getByText(/Keeps its saved sector until/)).toBeTruthy();
    await choose(selectOf("Software", "L1"), "Communications");
    expect(
      screen.getByText(
        /Keep their saved sectors until both an L1 sector and an L2 group are chosen: Telecoms, Software\./,
      ),
    ).toBeTruthy();
  });
});
