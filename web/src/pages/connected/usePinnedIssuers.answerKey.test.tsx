import assert from "node:assert/strict";
import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "./LibraryIndex";
import { resetIqCapabilityForTests } from "./iq/api";
import type { LibraryReply } from "./libraryTable/adapter";
import type { Watchlist } from "./workbench/workbenchTypes";

type PinOptions = {
  watchlists: LibraryReply["watchlists"];
  readOnly: boolean;
  preview: boolean;
};
type PinState = {
  pinnedKeys: readonly string[];
  canPin: boolean;
  pending: boolean;
  error: string | null;
  unavailable: boolean;
  isPinned(key: string): boolean;
  pin(key: string): Promise<boolean>;
  unpin(key: string): Promise<boolean>;
  toggle(key: string): Promise<boolean>;
  clearError(): void;
};

// Keep the Library integration tests runnable on the pre-build revision too.
const modules = import.meta.glob<{ usePinnedIssuers: (options: PinOptions) => PinState }>(
  "./usePinnedIssuers.ts",
  { eager: true },
);
const endpoint = "/connected/watchlists";
const id = "pin123";
const name = "Pinned issuers";
const route = `${endpoint}/${id}`;
const body = (items: string[], revision?: number) => ({
  name,
  kind: "issuers",
  items,
  shared: false,
  ...(revision === undefined ? {} : { revision }),
});
const stored = (items: string[], revision: number, other: Partial<Watchlist> = {}): Watchlist => ({
  id,
  name,
  kind: "issuers",
  items,
  ownerId: 7,
  shared: false,
  deskDefault: false,
  preset: false,
  revision,
  createdAt: "2026-12-12T09:00:00Z",
  updatedAt: "2026-12-12T09:00:00Z",
  ...other,
});
const list = (...watchlists: Watchlist[]) =>
  Response.json({ watchlists, revision: "collection-rev" });
const problem = (status: number, error: string, message: string) =>
  Response.json({ error, message }, { status });
const conflict = () =>
  problem(409, "revision_conflict", "Watchlist changed. Reload and try again.");

function serve(...responses: (Response | Promise<Response> | Error)[]) {
  const queued = [...responses];
  let contextServed = false;
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    // The Library reads the analyst-inputs capability (IQ off here) once per test: it
    // is cached by the module (reset before each test), so a second read in a test is unexpected.
    if (url === "/connected/context" && !contextServed) {
      contextServed = true;
      return Response.json({ iq_inputs: false });
    }
    const next = queued.shift();
    if (next === undefined) throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
    if (next instanceof Error) throw next;
    return next;
  });
  vi.stubGlobal("fetch", fetcher);
  return () =>
    fetcher.mock.calls.map(([url, init]) => [
      init?.method ?? "GET",
      url,
      ...(typeof init?.body === "string" ? [JSON.parse(init.body) as unknown] : []),
    ]);
}

function openPins(watchlists: PinOptions["watchlists"] = [], flags: Partial<PinOptions> = {}) {
  const usePinnedIssuers = modules["./usePinnedIssuers.ts"]?.usePinnedIssuers;
  assert.ok(usePinnedIssuers, "S12a usePinnedIssuers.ts must export usePinnedIssuers");
  return renderHook(usePinnedIssuers, {
    initialProps: { watchlists, readOnly: false, preview: false, ...flags },
  }).result;
}

async function mutate(
  pins: { current: PinState },
  action: "pin" | "unpin" | "toggle",
  key = "beta",
) {
  let written: boolean | undefined;
  await act(async () => {
    written = await pins.current[action](key);
  });
  return written;
}

beforeEach(resetIqCapabilityForTests);
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("S12a watchlist persistence", () => {
  it("hydrates only the private issuer list in stored order and fetches nothing on mount", () => {
    const calls = serve();
    const pins = openPins([
      stored(["wrong-shared"], 1, { id: "shared", shared: true }),
      stored(["wrong-desk"], 1, { id: "desk", shared: true, deskDefault: true }),
      stored(["wrong-preset"], 1, { id: "preset", shared: true, preset: true }),
      stored(["wrong-kind"], 1, { id: "instrument", kind: "instruments" }),
      stored(["wrong-name"], 1, { id: "other", name: "Other issuers" }),
      stored(["gamma", "alpha"], 8),
    ]);
    expect(pins.current.pinnedKeys).toEqual(["gamma", "alpha"]);
    expect(pins.current.isPinned("alpha")).toBe(true);
    expect(pins.current.isPinned("wrong-shared")).toBe(false);
    expect(pins.current).toMatchObject({
      canPin: true,
      pending: false,
      unavailable: false,
      error: null,
    });
    expect(calls()).toEqual([]);
  });

  it("creates a private issuer list, prepends the next pin and uses the saved revision for each update", async () => {
    const calls = serve(
      list(),
      Response.json(stored(["alpha"], 1), { status: 201 }),
      Response.json(stored(["beta", "alpha"], 2)),
      Response.json(stored(["alpha"], 3)),
    );
    const pins = openPins([stored(["gamma"], 1, { id: "other", shared: true })]);
    expect(pins.current.pinnedKeys).toEqual([]);
    expect(await mutate(pins, "pin", "alpha")).toBe(true);
    expect(pins.current.pinnedKeys).toEqual(["alpha"]);
    expect(await mutate(pins, "toggle")).toBe(true);
    expect(pins.current.pinnedKeys).toEqual(["beta", "alpha"]);
    expect(await mutate(pins, "unpin")).toBe(true);
    expect(pins.current.pinnedKeys).toEqual(["alpha"]);
    expect(calls()).toEqual([
      ["GET", endpoint],
      ["POST", endpoint, body(["alpha"])],
      ["PUT", route, body(["beta", "alpha"], 1)],
      ["PUT", route, body(["alpha"], 2)],
    ]);
  });

  it("reads the latest id and revision on the first mutation of a legacy Library reply", async () => {
    const calls = serve(
      list(stored(["gamma", "alpha"], 9, { id: "replacement" })),
      Response.json(stored(["beta", "gamma", "alpha"], 10, { id: "replacement" })),
    );
    const pins = openPins([{ id, name, kind: "issuers", items: ["alpha"] }]);
    expect(pins.current.pinnedKeys).toEqual(["alpha"]);
    expect(calls()).toEqual([]);
    expect(await mutate(pins, "pin")).toBe(true);
    expect(calls()).toEqual([
      ["GET", endpoint],
      ["PUT", `${endpoint}/replacement`, body(["beta", "gamma", "alpha"], 9)],
    ]);
    expect(pins.current.pinnedKeys).toEqual(["beta", "gamma", "alpha"]);
  });

  it("reapplies a pin once against the server order without duplicating the same issuer", async () => {
    const calls = serve(
      conflict(),
      list(stored(["gamma", "beta", "alpha"], 7)),
      Response.json(stored(["beta", "gamma", "alpha"], 8)),
    );
    const pins = openPins([stored(["alpha"], 4)]);
    expect(await mutate(pins, "pin")).toBe(true);
    expect(calls()).toEqual([
      ["PUT", route, body(["beta", "alpha"], 4)],
      ["GET", endpoint],
      ["PUT", route, body(["beta", "gamma", "alpha"], 7)],
    ]);
    expect(pins.current.pinnedKeys).toEqual(["beta", "gamma", "alpha"]);
    expect(pins.current.error).toBeNull();
  });

  it("keeps the reloaded order and reports the conflict when reapplying an unpin also conflicts", async () => {
    const calls = serve(conflict(), list(stored(["gamma", "beta", "alpha"], 7)), conflict());
    const pins = openPins([stored(["beta", "alpha"], 4)]);
    expect(await mutate(pins, "toggle")).toBe(false);
    expect(calls()).toEqual([
      ["PUT", route, body(["alpha"], 4)],
      ["GET", endpoint],
      ["PUT", route, body(["gamma", "alpha"], 7)],
    ]);
    expect(pins.current.pinnedKeys).toEqual(["gamma", "beta", "alpha"]);
    expect(pins.current.isPinned("beta")).toBe(true);
    expect(pins.current.pending).toBe(false);
    expect(pins.current.error).toMatch(/changed|conflict/i);
    act(() => {
      pins.current.clearError();
    });
    expect(pins.current.error).toBeNull();
  });

  it.each(["owner_budget_exceeded", "shared_budget_exceeded"])(
    "restores the previous order and shows the service message for %s without retrying",
    async (code) => {
      const message = "This watchlist budget is full.";
      let respond!: (response: Response) => void;
      const reply = new Promise<Response>((resolve) => {
        respond = resolve;
      });
      const calls = serve(reply);
      const pins = openPins([stored(["gamma", "alpha"], 4)]);
      let write: Promise<boolean> | undefined;
      act(() => {
        write = pins.current.pin("beta");
      });
      // Resolve the HTTP response in a separate act so the optimistic state commits first.
      expect(pins.current.pending).toBe(true);
      expect(pins.current.pinnedKeys).toEqual(["beta", "gamma", "alpha"]);
      await act(async () => {
        respond(problem(409, code, message));
        expect(await write).toBe(false);
      });
      expect(calls()).toEqual([["PUT", route, body(["beta", "gamma", "alpha"], 4)]]);
      expect(pins.current).toMatchObject({
        pinnedKeys: ["gamma", "alpha"],
        pending: false,
        error: message,
      });
    },
  );

  it.each([
    ["network", () => new TypeError("Failed to fetch")],
    ["HTTP 500", () => problem(500, "internal_error", "The watchlist store could not write.")],
  ] as const)("rolls back after a %s failure", async (_label, response) => {
    const calls = serve(response());
    const pins = openPins([stored(["gamma", "alpha"], 4)]);
    expect(await mutate(pins, "pin")).toBe(false);
    expect(calls()).toEqual([["PUT", route, body(["beta", "gamma", "alpha"], 4)]]);
    expect(pins.current.pinnedKeys).toEqual(["gamma", "alpha"]);
    expect(pins.current.pending).toBe(false);
    expect(pins.current.error).toMatch(/could not|failed to fetch/i);
  });

  it.each([
    [401, "unauthorized", "Sign in first."],
    [404, "not_available", "Watchlists are unavailable here."],
  ] as const)(
    "makes pins unavailable after HTTP %i and prevents further writes",
    async (status, code, message) => {
      const calls = serve(problem(status, code, message));
      const pins = openPins([stored(["alpha"], 4)]);
      expect(await mutate(pins, "pin")).toBe(false);
      expect(pins.current).toMatchObject({
        canPin: false,
        unavailable: true,
        pinnedKeys: ["alpha"],
        pending: false,
      });
      expect(pins.current.error).toMatch(/sign in|session|unauthori[sz]ed|unavailable|not found/i);
      expect(await mutate(pins, "unpin", "alpha")).toBe(false);
      expect(calls()).toEqual([["PUT", route, body(["beta", "alpha"], 4)]]);
    },
  );

  it("rejects a 2,001st issuer before making a request", async () => {
    const keys = Array.from({ length: 1000 }, (_, index) => index).flatMap((index) => [
      `a${String(index)}`,
      `b${String(index)}`,
    ]);
    const calls = serve();
    const pins = openPins([stored(keys, 4)]);
    expect(await mutate(pins, "pin")).toBe(false);
    expect(calls()).toEqual([]);
    expect(pins.current.pinnedKeys).toEqual(keys);
    expect(pins.current.error).toMatch(/2,?000/);
  });

  it("rejects a write above 65,536 UTF-8 bytes even when the character count fits", async () => {
    const keys = Array.from({ length: 138 }, (_, index) => `${"💬".repeat(117)}${String(index)}`);
    const key = "💬".repeat(120);
    const encoded = new TextEncoder();
    const before = JSON.stringify(body(keys, 4));
    const after = JSON.stringify(body([key, ...keys], 4));
    expect(encoded.encode(before).byteLength).toBeLessThan(65_536);
    expect(after.length).toBeLessThan(65_536);
    expect(encoded.encode(after).byteLength).toBeGreaterThan(65_536);
    const calls = serve();
    const pins = openPins([stored(keys, 4)]);
    expect(await mutate(pins, "pin", key)).toBe(false);
    expect(calls()).toEqual([]);
    expect(pins.current.pinnedKeys).toEqual(keys);
    expect(pins.current.error).toMatch(/65,?536|byte|too large/i);
  });

  it.each([{ readOnly: true }, { preview: true }])("refuses writes under %j", async (flags) => {
    const calls = serve();
    const pins = openPins([stored(["alpha"], 4)], flags);
    expect(pins.current.canPin).toBe(false);
    expect(await mutate(pins, "toggle", "alpha")).toBe(false);
    expect(calls()).toEqual([]);
  });
});

const alpha = "Alpha Foods";
const beta = "Beta Rail";
const library = (extras: Partial<LibraryReply> = {}) => {
  const issuers = [
    { id: "alpha-run", name: alpha, key: "alpha" },
    { id: "beta-run", name: beta, key: "beta" },
  ];
  return {
    catalogue: {
      real: issuers.map(({ id, name, key }) => ({
        id,
        name,
        issuer: key,
        title: "Full credit assessment",
        date: "2026-11-30",
        sector: "",
        period: "FY2026",
        metrics: {},
      })),
    },
    workspace: {
      runs: Object.fromEntries(
        issuers.map(({ id, key }) => [
          key,
          {
            folder: id,
            issuerKey: key,
            pathway: "credit_snapshot",
            publicationVerified: true,
            assessmentScope: "standard",
            publishedAt: "2026-12-01T09:00:00Z",
            lead: {
              module: "CP-2",
              output: `${id}/CP-2.md`,
              sha256: "a".repeat(64),
              line: 1,
              text: "Leverage is stable and liquidity is adequate.",
            },
          },
        ]),
      ),
    },
    rv: { desk: "configured", issuers: {} },
    ...extras,
  };
};

it("pins in the issuer name cell without expanding and makes the new list immediately usable in the Library filter", async () => {
  const calls = serve(
    Response.json(library()),
    list(),
    Response.json(stored(["alpha"], 1), { status: 201 }),
    Response.json(stored([], 2)),
  );
  render(<ReportLibrary />);
  const cell = await screen.findByRole("rowheader", { name: /Alpha Foods/ });
  expect(calls()).toEqual([
    ["GET", "/connected/library"],
    ["GET", "/connected/context"],
  ]);
  const originalWords = "▸Alpha Foods";
  expect(cell.textContent).toBe(originalWords);
  expect(screen.getByRole("rowheader", { name: /Beta Rail/ })).toBeVisible();
  const disclosure = within(cell).getByRole("button", { name: `Show runs of ${alpha}` });
  const pin = within(cell).getByRole("button", { name: `Pin ${alpha}` });
  expect(pin).toHaveAttribute("type", "button");
  expect(pin).toHaveAttribute("aria-pressed", "false");
  expect(pin.textContent).toBe("");
  fireEvent.click(pin);
  const unpin = await within(cell).findByRole("button", { name: `Pin ${alpha}`, pressed: true });
  expect(unpin).toHaveAttribute("aria-pressed", "true");
  expect(unpin.textContent).toBe("");
  expect(cell.textContent).toBe(originalWords);
  expect(disclosure).toHaveAttribute("aria-expanded", "false");

  fireEvent.click(await screen.findByRole("button", { name: /Watchlist/ }));
  fireEvent.click(await screen.findByRole("option", { name }));
  expect(screen.getByRole("rowheader", { name: /Alpha Foods/ })).toBeVisible();
  expect(screen.queryByRole("rowheader", { name: /Beta Rail/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: `Pin ${alpha}`, pressed: true }));
  await waitFor(() => expect(screen.getByText("No issuers match these filters.")).toBeVisible());
  expect(calls()).toEqual([
    ["GET", "/connected/library"],
    ["GET", "/connected/context"],
    ["GET", endpoint],
    ["POST", endpoint, body(["alpha"])],
    ["PUT", route, body([], 1)],
  ]);
});

it.each(["read-only", "preview"])("suppresses row pin controls in the %s Library", async (mode) => {
  const calls = serve(
    Response.json(
      library({
        watchlists: [stored(["alpha"], 4)],
        ...(mode === "preview" ? { preview: { reason: "Retained test record." } } : {}),
      }),
    ),
  );
  render(<ReportLibrary readOnly={mode === "read-only"} />);
  const cell = await screen.findByRole("rowheader", { name: /Alpha Foods/ });
  expect(cell.querySelector('button[aria-label^="Pin "]')).toBeNull();
  expect(calls()).toEqual([
    ["GET", "/connected/library"],
    ["GET", "/connected/context"],
  ]);
});
