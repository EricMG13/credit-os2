/**
 * Review Lows for L-S4b2 on the market file admin page (L1 race, L2 re-seed, L3 poll error,
 * L4 poll cap notice, L6 cleared line, L7 confirm text). Statuses are written by hand from the
 * backend shape; the page is read through mocked fetch. `MarketFileSettings.test.tsx` (K7) is the
 * answer key and is not edited.
 */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
const gets = (calls: Call[]) => calls.filter((call) => call.method === "GET");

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

describe("L1 an action reply is not overwritten by an older poll reply", () => {
  it("keeps the cleared binding when the poll that was in flight lands after the clear", async () => {
    vi.useFakeTimers();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const before = status({ bindings: [KESTREL] }, "running");
    const after = status({ bindings: [] }, "running");
    let release: (reply: Reply) => void = () => undefined;
    const calls = stubFetch((call, index) => {
      if (call.method === "POST") return { body: after };
      if (index === 0) return { body: before };
      return new Promise<Reply>((resolve) => {
        release = resolve;
      });
    });
    render(<MarketFileSettings />);
    await flush();
    await flush(5000); // the poll GET is now in flight and held
    expect(gets(calls)).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: /clear binding for kestrel/i }));
    await flush(); // the POST reply has landed
    expect(screen.queryByRole("button", { name: /clear binding/i })).toBeNull();
    release({ body: before }); // the stale GET lands last
    await flush();
    expect(screen.queryByRole("button", { name: /clear binding/i })).toBeNull();
    expect(screen.queryByText("Kestrel Telecom")).toBeNull();
  });
});

describe("L2 refresh and poll re-seed the mapping table unless there are unsaved edits", () => {
  const mapping = (l2: string) => [{ tab: "Telecoms", l1: "Communications", l2 }];
  const l2Button = () => screen.getByRole("button", { name: /Telecoms.*L2/ });

  it("shows the mapping a refresh returns when nothing was edited", async () => {
    let served = status({ mapping: mapping("Telecommunications") });
    stubFetch(() => ({ body: served }));
    render(<MarketFileSettings />);
    await screen.findByRole("button", { name: /Telecoms.*L2/ });
    expect(l2Button().textContent).toContain("Telecommunications");
    served = status({ mapping: mapping("Media") });
    fireEvent.click(screen.getByRole("button", { name: "Refresh status" }));
    await waitFor(() => {
      expect(l2Button().textContent).toContain("Media");
    });
  });

  it("never overwrites an unsaved edit", async () => {
    let served = status({ mapping: mapping("Telecommunications") });
    stubFetch(() => ({ body: served }));
    render(<MarketFileSettings />);
    await screen.findByRole("button", { name: /Telecoms.*L2/ });
    press(l2Button());
    press(within(screen.getByRole("listbox")).getByRole("option", { name: "Media" }));
    await waitFor(() => {
      expect(screen.queryByRole("listbox")).toBeNull();
    });
    served = status({ mapping: mapping("Telecommunications"), last_error: "changed on server" });
    fireEvent.click(screen.getByRole("button", { name: "Refresh status" }));
    await screen.findByText(/changed on server/);
    expect(l2Button().textContent).toContain("Media");
  });
});

describe("L3 a poll error goes when the state becomes idle", () => {
  it("clears the poll error once a refresh shows the check idle", async () => {
    vi.useFakeTimers();
    let fail = false;
    stubFetch((call) => {
      if (fail && call.method === "GET") return { status: 500, body: { error: "Poll broke." } };
      return { body: status({}, fail ? "idle" : "running") };
    });
    render(<MarketFileSettings />);
    await flush();
    fail = true;
    await flush(5000);
    expect(screen.getByText("Poll broke.")).toBeInTheDocument();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Refresh status" }));
    await flush();
    expect(screen.queryByText("Poll broke.")).toBeNull();
  });
});

describe("L4 after the poll cap the page says it stopped", () => {
  it("shows a notice and re-reads again after Refresh status", async () => {
    vi.useFakeTimers();
    const calls = stubFetch(() => ({ body: status({}, "running") }));
    render(<MarketFileSettings />);
    await flush();
    expect(screen.queryByText(/stopped re-reading/i)).toBeNull();
    for (let tick = 0; tick < 1100; tick += 1) await flush(5000);
    expect(screen.getByText(/stopped re-reading/i)).toBeInTheDocument();
    const reached = gets(calls).length;
    fireEvent.click(screen.getByRole("button", { name: "Refresh status" }));
    await flush();
    expect(gets(calls)).toHaveLength(reached + 1);
    expect(screen.queryByText(/stopped re-reading/i)).toBeNull();
  }, 120_000);
});

describe("L6 and L7 clearing the last binding", () => {
  it("asks with the ruled words", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    stubFetch(() => ({ body: status({ bindings: [KESTREL] }) }));
    render(<MarketFileSettings />);
    fireEvent.click(await screen.findByRole("button", { name: /clear binding for kestrel/i }));
    expect(confirm).toHaveBeenCalledWith(
      "Clear the binding for Kestrel Telecom? Its stored FIGIs are forgotten; the issuer is matched again by name the next time this page loads.",
    );
  });

  it("still says Binding cleared. when the Bindings section is now empty", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    stubFetch((call) => ({
      body: status({ bindings: call.method === "POST" ? [] : [KESTREL] }),
    }));
    render(<MarketFileSettings />);
    fireEvent.click(await screen.findByRole("button", { name: /clear binding for kestrel/i }));
    expect(await screen.findByText("Binding cleared.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Bindings" })).toBeNull();
  });
});

describe("T23 summaries are 32 px targets", () => {
  it("gives every summary the min-h-8 class", async () => {
    stubFetch(() => ({ body: status({ bindings: [KESTREL] }) }));
    const { container } = render(<MarketFileSettings />);
    await screen.findByRole("button", { name: /clear binding for kestrel/i });
    const summaries = Array.from(container.querySelectorAll("summary"));
    expect(summaries.length).toBeGreaterThan(0);
    for (const summary of summaries) expect(summary).toHaveClass("min-h-8");
  });
});
