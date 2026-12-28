import { act, fireEvent, screen, within } from "@testing-library/react";
import { vi } from "vitest";

export const KESTREL = {
  issuer: "id:kestrel",
  name: "Kestrel Telecom",
  figis: ["BBG000KESTR1"],
  rows: [{ tab: "Telecoms", line: 12 }],
};

export function status(over: Record<string, unknown> = {}, state: "idle" | "running" = "idle") {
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
    notices: [],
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

export type Call = { method: string; body: unknown };
export type Reply = { status?: number; body: unknown };

/** Mocked fetch. A handler may return a promise, so a reply can be held back and let go later. */
export function stubFetch(handle: (call: Call, index: number) => Reply | Promise<Reply>) {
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

export async function flush(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

export function press(element: Element) {
  const pointer = { button: 0, pointerType: "mouse", pointerId: 1 };
  fireEvent.pointerDown(element, pointer);
  fireEvent.pointerUp(element, pointer);
  fireEvent.click(element);
}

export function confirmClearBinding() {
  const dialog = screen.getByRole("dialog", { name: /clear the binding for/i });
  press(within(dialog).getByRole("button", { name: "Confirm clear binding" }));
}
