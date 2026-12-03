/**
 * R4 admin: a FIGI flagged on two RV book rows must draw both rows (and open one at a time), and an
 * admin action's reply must not be dropped for a re-read that started after it. Statuses are
 * written by hand from the backend shape; the page is read through mocked fetch.
 */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MarketFileSettings } from "./MarketFileSettings";

const KESTREL = {
  issuer: "id:kestrel",
  name: "Kestrel Telecom",
  figis: ["BBG000KESTR1"],
  rows: [{ tab: "Telecoms", line: 12 }],
};

function status(over: Record<string, unknown> = {}, state: "idle" | "running" = "idle") {
  return {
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
    last_read: null,
    last_error: null,
    row_count: null,
    stale: false,
    history: [],
    reader: "running",
    tabs: [],
    header_changes: [],
    mapping: [],
    bics: { Communications: ["Telecommunications", "Media"] },
    aliases: [],
    unmatched: [],
    unmatched_borrowers: [],
    sector_notes: [],
    openfigi: {
      enabled: true,
      state,
      last_run: null,
      checked_read_at: null,
      failures: [],
      skipped: [],
      flags: [],
    },
    bindings: [],
    ...over,
  };
}

type Call = { method: string; body: unknown };
type Reply = { status?: number; body: unknown };

/** Mocked fetch. A handler may return a promise, so a reply can be held back and let go later. */
function stubFetch(handle: (call: Call, index: number) => Reply | Promise<Reply>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof globalThis.fetch>((_input, init) => {
      const call: Call = {
        method: init?.method ?? "GET",
        body: typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined,
      };
      calls.push(call);
      return Promise.resolve(handle(call, calls.length - 1)).then(
        ({ status: code = 200, body }) =>
          ({
            ok: code >= 200 && code < 300,
            status: code,
            json: () => Promise.resolve(body),
          }) as unknown as Response,
      );
    }),
  );
  return calls;
}

async function flush(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function press(element: Element) {
  const pointer = { button: 0, pointerType: "mouse", pointerId: 1 };
  fireEvent.pointerDown(element, pointer);
  fireEvent.pointerUp(element, pointer);
  fireEvent.click(element);
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("an action reply is not dropped for a re-read that started after it", () => {
  it("draws the action's reply when a poll started after the action lands first", async () => {
    vi.useFakeTimers();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const before = status({ bindings: [KESTREL] }, "running");
    const after = status({ bindings: [] }, "idle");
    let releasePost: (reply: Reply) => void = () => undefined;
    let posted = false;
    stubFetch((call) => {
      if (posted) return { body: after };
      if (call.method === "POST")
        return new Promise<Reply>((resolve) => {
          releasePost = resolve;
        });
      return { body: before };
    });
    render(<MarketFileSettings />);
    await flush();
    await flush(5000);
    fireEvent.click(screen.getByRole("button", { name: /clear binding for kestrel/i }));
    await flush(5000);
    posted = true;
    releasePost({ body: after });
    await flush();
    expect(screen.queryByText("Binding cleared.")).not.toBeNull();
    expect(screen.queryByRole("button", { name: /clear binding for kestrel/i })).toBeNull();
    await flush(5000);
    expect(screen.queryByRole("button", { name: /clear binding for kestrel/i })).toBeNull();
  });
});

describe("one FIGI written on two RV book rows (the two-issuers flag)", () => {
  const flag = (tab: string, line: number, borrower: string, issuer: string) => ({
    figi: "BBG000SHARED1",
    tab,
    line,
    borrower_name: borrower,
    issuer,
    flags: ["two issuers"],
    failure: null,
    returned_name: "SHARED CO",
    market_sector: "Corp",
    security_type: "Term",
  });
  async function draw() {
    const body = status({});
    (body.openfigi as { flags: unknown[] }).flags = [
      flag("Telecoms", 12, "Kestrel Telecom", "id:kestrel"),
      flag("Media", 40, "Osprey Media", "id:osprey"),
    ];
    vi.useFakeTimers();
    stubFetch(() => ({ body }));
    render(<MarketFileSettings />);
    await flush(50);
    return screen.getByRole("grid", { name: "Flagged FIGIs" });
  }

  it("draws one flagged row per RV book row", async () => {
    const table = await draw();
    expect(within(table).queryByText(/Telecoms, line 12/)).not.toBeNull();
    expect(within(table).queryByText(/Media, line 40/)).not.toBeNull();
  });

  it("opens only the row whose detail button was pressed", async () => {
    const table = await draw();
    const buttons = within(table).getAllByRole("button", { name: /detail for BBG000SHARED1/ });
    expect(buttons).toHaveLength(2);
    press(buttons[0] as Element);
    await flush();
    const after = within(screen.getByRole("grid", { name: "Flagged FIGIs" }));
    expect(after.getAllByRole("button", { name: /Hide detail for BBG000SHARED1/ })).toHaveLength(1);
    expect(after.getAllByRole("button", { name: /Show detail for BBG000SHARED1/ })).toHaveLength(1);
  });
});
