import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { resetIqCapabilityForTests } from "./iq/api";
import { ReportLibrary } from "./LibraryIndex";
import type { LibraryReply } from "./libraryTable/adapter";
import { usePinnedIssuers } from "./usePinnedIssuers";

type Watchlist = NonNullable<LibraryReply["watchlists"]>[number];

const name = "Pinned issuers";
const endpoint = "/connected/watchlists";
const primary = list("primary", ["alpha", "common"], 3);
const duplicate = list("duplicate", ["beta", "common"], 2);

function list(id: string, items: string[], revision?: number): Watchlist {
  return { id, name, kind: "issuers", items, revision };
}

function serve(...replies: (Response | Promise<Response> | Error)[]) {
  const queued = [...replies];
  let contextServed = false;
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    // The Library reads the analyst-inputs capability (IQ off here) once per test: it
    // is cached by the module (reset before each test), so a second read in a test is unexpected.
    if (url === "/connected/context" && !contextServed) {
      contextServed = true;
      return Response.json({ iq_inputs: false });
    }
    const reply = queued.shift();
    if (!reply) throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
    if (reply instanceof Error) throw reply;
    return reply;
  });
  vi.stubGlobal("fetch", fetcher);
  const calls = () =>
    fetcher.mock.calls
      .filter(([url]) => url !== "/connected/context")
      .map(([url, init]) => [
        init?.method ?? "GET",
        url,
        ...(typeof init?.body === "string" ? [JSON.parse(init.body) as unknown] : []),
      ]);
  calls.contextCount = () =>
    fetcher.mock.calls.filter(([url]) => url === "/connected/context").length;
  return calls;
}

const collection = (...watchlists: Watchlist[]) => Response.json({ watchlists });
const post = (items: string[]) => [
  "POST",
  endpoint,
  { name, kind: "issuers", items, shared: false },
];

function problem(status: number, error: string, message: string) {
  return Response.json({ error, message }, { status });
}

function put(id: string, items: string[], revision: number) {
  return ["PUT", `${endpoint}/${id}`, { name, kind: "issuers", items, shared: false, revision }];
}

function openPins(watchlists: Watchlist[]) {
  return renderHook(() => usePinnedIssuers({ watchlists, preview: false, readOnly: false }));
}

function deferredReply() {
  let resolve!: (reply: Response) => void;
  const promise = new Promise<Response>((respond) => {
    resolve = respond;
  });
  return { promise, resolve };
}

beforeEach(resetIqCapabilityForTests);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

it("shows confirmed pins from every matching list in one Library filter option", () => {
  const calls = serve();
  const third = list("third", ["delta", "alpha"], 1);
  const otherLists: Watchlist[] = [
    { ...list("shared", ["shared"], 1), shared: true },
    { ...list("desk", ["desk"], 1), deskDefault: true },
    { ...list("preset", ["preset"], 1), preset: true },
    { ...list("instruments", ["instruments"], 1), kind: "instruments" },
    { ...list("other", ["other"], 1), name: "Other issuers" },
  ];
  const { result } = openPins([
    ...otherLists.slice(0, 1),
    { ...primary, issuerKeys: primary.items },
    ...otherLists.slice(1),
    duplicate,
    third,
  ]);
  const merged = ["alpha", "common", "beta", "delta"];
  expect(result.current.pinnedKeys).toEqual(merged);
  expect(result.current.isPinned("beta")).toBe(true);
  expect(result.current.watchlists?.map(({ id }) => id)).toEqual([
    "shared",
    "primary",
    "desk",
    "preset",
    "instruments",
    "other",
  ]);
  const option = result.current.watchlists?.find(({ id }) => id === primary.id);
  expect(option?.issuerKeys ?? option?.items).toEqual(merged);
  expect(calls()).toEqual([]);
});

it("saves the merged membership before removing duplicates and tolerates an already removed list", async () => {
  const saved = list("primary", ["new", "alpha", "common", "beta", "delta"], 4);
  const third = list("third", ["delta"], 1);
  const write = deferredReply();
  const calls = serve(
    write.promise,
    collection(saved, duplicate, third),
    problem(404, "not_found", "Watchlist not found."),
    Response.json({ deleted: "third" }),
  );
  const { result } = openPins([primary, duplicate, third]);

  let pending: Promise<boolean> | undefined;
  act(() => {
    pending = result.current.pin("new");
  });
  expect(calls()).toEqual([put("primary", saved.items, 3)]);
  await act(async () => {
    write.resolve(Response.json(saved));
    expect(await pending).toBe(true);
  });
  expect(calls()).toEqual([
    put("primary", saved.items, 3),
    ["GET", endpoint],
    ["DELETE", `${endpoint}/duplicate`],
    ["DELETE", `${endpoint}/third`],
  ]);
  expect(result.current.watchlists).toEqual([saved]);
  expect(result.current.error).toBeNull();
});

it.each(["missing revision", "revision conflict"])(
  "reapplies an unpin from a duplicate after loading the latest lists on %s",
  async (reason) => {
    const latest = list("replacement", ["gamma", "common"], 5);
    const dupLatest = list("duplicate", ["beta", "alpha", "delta"], 3);
    const saved = list("replacement", ["gamma", "common", "alpha", "delta"], 6);
    const tries =
      reason === "revision conflict"
        ? [problem(409, "revision_conflict", "Watchlist changed.")]
        : [];
    const calls = serve(
      ...tries,
      collection(latest, dupLatest),
      Response.json(saved),
      collection(saved, dupLatest),
      Response.json({ deleted: "duplicate" }),
    );
    const { result } = openPins([
      reason === "missing revision" ? { ...primary, revision: undefined } : primary,
      duplicate,
    ]);
    await act(async () => {
      expect(await result.current.toggle("beta")).toBe(true);
    });
    expect(calls()).toEqual([
      ...(tries.length ? [put("primary", ["alpha", "common"], 3)] : []),
      ["GET", endpoint],
      put("replacement", saved.items, 5),
      ["GET", endpoint],
      ["DELETE", `${endpoint}/duplicate`],
    ]);
    expect(result.current.pinnedKeys).toEqual(saved.items);
    expect(result.current.watchlists).toEqual([saved]);
  },
);

it("keeps a confirmed save when duplicate cleanup fails and tries every duplicate", async () => {
  const saved = list("primary", ["alpha", "common", "delta"], 4);
  const third = list("third", ["delta"], 1);
  const calls = serve(
    Response.json(saved),
    collection(saved, duplicate, third),
    problem(500, "internal_error", "Could not delete watchlist."),
    Response.json({ deleted: "third" }),
  );
  const { result } = openPins([primary, duplicate, third]);
  await act(async () => {
    expect(await result.current.unpin("beta")).toBe(true);
  });
  expect(calls()).toEqual([
    put("primary", saved.items, 3),
    ["GET", endpoint],
    ["DELETE", `${endpoint}/duplicate`],
    ["DELETE", `${endpoint}/third`],
  ]);
  expect(result.current.pinnedKeys).toEqual(saved.items);
  expect(result.current.watchlists).toEqual([saved]);
  expect(result.current.error).toMatch(/duplicate/i);
  expect(result.current.pending).toBe(false);
});

it("keeps action callbacks stable when the parent rerenders with the same collection", () => {
  const { result, rerender } = openPins([primary, duplicate]);
  const before = result.current;
  rerender();
  for (const action of ["isPinned", "pin", "unpin", "toggle", "clearError"] as const) {
    expect(result.current[action]).toBe(before[action]);
  }
});

function library() {
  const catalogue = ["Alpha Foods", "Beta Rail", "Gamma Oil"].map((issuerName) => {
    const issuer = issuerName.slice(0, issuerName.indexOf(" ")).toLowerCase();
    return {
      id: `${issuer}-run`,
      name: issuerName,
      issuer,
      title: "Full credit assessment",
      date: "2026-11-30",
      sector: "",
      period: "FY2026",
      metrics: {},
    };
  });
  return {
    catalogue: { real: catalogue },
    workspace: {
      runs: Object.fromEntries(
        catalogue.map(({ id, issuer }) => [
          issuer,
          {
            folder: id,
            issuerKey: issuer,
            pathway: "full_credit_assessment",
            publicationVerified: true,
            publishedAt: "2026-12-01T09:00:00Z",
          },
        ]),
      ),
    },
    rv: { desk: "configured", issuers: {} },
    watchlists: [primary, duplicate],
  };
}

it("preserves confirmed Library filter membership while an unpin is pending and after failure", async () => {
  const write = deferredReply();
  const calls = serve(Response.json(library()), write.promise);
  render(<ReportLibrary />);
  fireEvent.click(await screen.findByRole("button", { name: /Watchlist/ }));
  const option = await screen.findByRole("option", { name });
  fireEvent.click(option);

  expect(screen.getByRole("rowheader", { name: /Alpha Foods/ })).toBeVisible();
  expect(screen.getByRole("rowheader", { name: /Beta Rail/ })).toBeVisible();
  expect(screen.queryByRole("rowheader", { name: /Gamma Oil/ })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Pin Beta Rail", pressed: true }));
  const pending = screen.getByRole("button", { name: "Pin Beta Rail" });
  expect(pending).toHaveAttribute("aria-disabled", "true");
  expect(pending).toHaveAttribute("aria-pressed", "false");
  expect(screen.getByRole("rowheader", { name: /Beta Rail/ })).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
  fireEvent.click(pending);
  expect(calls()).toEqual([["GET", "/connected/library"], put("primary", ["alpha", "common"], 3)]);
  expect(calls.contextCount()).toBe(1);

  await act(async () => {
    write.resolve(problem(500, "internal_error", "The watchlist store could not write."));
    await write.promise;
  });
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The watchlist store could not write.",
  );
  expect(screen.getByRole("button", { name: "Pin Beta Rail", pressed: true })).toHaveAttribute(
    "aria-disabled",
    "false",
  );
  expect(screen.getByRole("rowheader", { name: /Alpha Foods/ })).toBeVisible();
  expect(screen.getByRole("rowheader", { name: /Beta Rail/ })).toBeVisible();
  expect(screen.queryByRole("rowheader", { name: /Gamma Oil/ })).toBeNull();
  expect(calls()).toEqual([["GET", "/connected/library"], put("primary", ["alpha", "common"], 3)]);
  expect(calls.contextCount()).toBe(1);
});

it("F1: re-reads before creating so two empty tabs create one list without a second POST", async () => {
  const l1 = list("L1", ["alpha"], 1);
  const l1b = list("L1", ["beta", "alpha"], 2);
  const calls = serve(
    collection(),
    Response.json(l1, { status: 201 }),
    collection(l1),
    Response.json(l1b),
  );
  const tabA = openPins([]);
  const tabB = openPins([]);
  await act(async () => {
    expect(await tabA.result.current.pin("alpha")).toBe(true);
  });
  await act(async () => {
    expect(await tabB.result.current.pin("beta")).toBe(true);
  });
  expect(calls()).toEqual([
    ["GET", endpoint],
    post(["alpha"]),
    ["GET", endpoint],
    put("L1", l1b.items, 1),
  ]);
  expect(tabA.result.current.pinnedKeys).toEqual(["alpha"]);
  expect(tabB.result.current.pinnedKeys).toEqual(["beta", "alpha"]);
});

it("F2: merges concurrent additions on a duplicate before deleting it, and aborts delete if merge fails", async () => {
  const l1Init = list("L1", ["alpha"], 1);
  const l2Init = list("L2", ["gamma"], 1);
  const l1Written = list("L1", ["beta", "alpha", "gamma"], 2);
  const l2Latest = list("L2", ["gamma", "delta"], 2);
  const l1Merged = list("L1", ["beta", "alpha", "gamma", "delta"], 3);
  const calls = serve(
    Response.json(l1Written),
    collection(l1Written, l2Latest),
    Response.json(l1Merged),
    Response.json({ deleted: "L2" }),
  );
  const ok = openPins([l1Init, l2Init]);
  await act(async () => {
    expect(await ok.result.current.pin("beta")).toBe(true);
  });
  expect(calls()).toEqual([
    put("L1", l1Written.items, 1),
    ["GET", endpoint],
    put("L1", l1Merged.items, 2),
    ["DELETE", `${endpoint}/L2`],
  ]);
  expect(ok.result.current.pinnedKeys).toEqual(l1Merged.items);
  expect(ok.result.current.error).toBeNull();

  const failCalls = serve(
    Response.json(l1Written),
    collection(l1Written, l2Latest),
    problem(500, "internal_error", "Could not merge."),
  );
  const fail = openPins([l1Init, l2Init]);
  await act(async () => {
    expect(await fail.result.current.pin("beta")).toBe(true);
  });
  expect(failCalls()).toEqual([
    put("L1", l1Written.items, 1),
    ["GET", endpoint],
    put("L1", l1Merged.items, 2),
  ]);
  expect(fail.result.current.watchlists).toEqual([
    { ...l1Written, items: l1Merged.items, issuerKeys: l1Merged.items },
  ]);
  expect(fail.result.current.pinnedKeys).toEqual(l1Merged.items);
  expect(fail.result.current.error).toMatch(/duplicate/i);
});

it("F3: recovers on 404 not_found without disabling pins, while 404 not_available still disables", async () => {
  const l1 = list("L1", ["alpha"], 1);
  const recreated = list("L2", ["beta"], 1);
  const notFound = () => problem(404, "not_found", "Watchlist not found.");
  const calls = serve(notFound(), collection(), Response.json(recreated, { status: 201 }));
  const pinTab = openPins([l1]);
  await act(async () => {
    expect(await pinTab.result.current.pin("beta")).toBe(true);
  });
  expect(calls()).toEqual([put("L1", ["beta", "alpha"], 1), ["GET", endpoint], post(["beta"])]);
  expect(pinTab.result.current.canPin).toBe(true);
  expect(pinTab.result.current.pinnedKeys).toEqual(["beta"]);

  const unpinCalls = serve(notFound(), collection());
  const unpinTab = openPins([l1]);
  await act(async () => {
    expect(await unpinTab.result.current.unpin("alpha")).toBe(true);
  });
  expect(unpinCalls()).toEqual([put("L1", [], 1), ["GET", endpoint]]);
  expect(unpinTab.result.current.canPin).toBe(true);
  expect(unpinTab.result.current.pinnedKeys).toEqual([]);

  serve(notFound(), collection(l1), notFound());
  const repeat = openPins([l1]);
  await act(async () => {
    expect(await repeat.result.current.pin("beta")).toBe(false);
  });
  expect(repeat.result.current.canPin).toBe(true);
  expect(repeat.result.current.error).toMatch(/no longer exists/i);

  serve(problem(404, "not_available", "Watchlists are unavailable here."));
  const disabled = openPins([l1]);
  await act(async () => {
    expect(await disabled.result.current.pin("beta")).toBe(false);
  });
  expect(disabled.result.current.canPin).toBe(false);
});

it("F5: replaces raw network failure text with a friendly restore message", async () => {
  serve(new TypeError("Failed to fetch"));
  const { result } = openPins([list("L1", ["alpha"], 1)]);
  await act(async () => {
    expect(await result.current.pin("beta")).toBe(false);
  });
  expect(result.current.pinnedKeys).toEqual(["alpha"]);
  expect(result.current.error).toBe("Pinned issuers could not be saved; previous order restored.");
  expect(result.current.error).not.toContain("Failed to fetch");
});

it("syncs saved pins when the parent watchlists prop reloads unless a save is pending", async () => {
  const initial = [list("L1", ["alpha"], 1)];
  const saved = list("L1", ["beta", "alpha"], 2);
  const reloaded = [list("L1", ["gamma"], 3)];
  const nextSaved = list("L1", ["delta", "gamma"], 4);
  const calls = serve(Response.json(saved), Response.json(nextSaved));
  const { result, rerender } = renderHook(
    ({ watchlists }: { watchlists: Watchlist[] }) =>
      usePinnedIssuers({ watchlists, preview: false, readOnly: false }),
    { initialProps: { watchlists: initial } },
  );

  await act(async () => {
    expect(await result.current.pin("beta")).toBe(true);
  });
  expect(result.current.pinnedKeys).toEqual(["beta", "alpha"]);

  rerender({ watchlists: reloaded });
  expect(result.current.pinnedKeys).toEqual(["gamma"]);

  await act(async () => {
    expect(await result.current.pin("delta")).toBe(true);
  });
  expect(calls()).toEqual([put("L1", ["beta", "alpha"], 1), put("L1", ["delta", "gamma"], 3)]);
  expect(result.current.pinnedKeys).toEqual(["delta", "gamma"]);

  const inFlight = deferredReply();
  serve(inFlight.promise);
  let pendingWrite: Promise<boolean> | undefined;
  act(() => {
    pendingWrite = result.current.pin("epsilon");
  });
  expect(result.current.pending).toBe(true);
  expect(result.current.pinnedKeys).toEqual(["epsilon", "delta", "gamma"]);
  rerender({ watchlists: [list("L1", ["stale"], 5)] });
  expect(result.current.pending).toBe(true);
  expect(result.current.pinnedKeys).toEqual(["epsilon", "delta", "gamma"]);
  await act(async () => {
    inFlight.resolve(Response.json(list("L1", ["epsilon", "delta", "gamma"], 5)));
    expect(await pendingWrite).toBe(true);
  });
  expect(result.current.pending).toBe(false);
  expect(result.current.pinnedKeys).toEqual(["epsilon", "delta", "gamma"]);
});

it("reconciles parent reload after a failed pending write", async () => {
  const initial = [list("L1", ["alpha"], 1)];
  const reloaded = [list("L1", ["reloaded"], 2)];
  const inFlight = deferredReply();
  serve(inFlight.promise);
  const { result, rerender } = renderHook(
    ({ watchlists }: { watchlists: Watchlist[] }) =>
      usePinnedIssuers({ watchlists, preview: false, readOnly: false }),
    { initialProps: { watchlists: initial } },
  );

  let pendingWrite: Promise<boolean> | undefined;
  act(() => {
    pendingWrite = result.current.pin("beta");
  });
  expect(result.current.pending).toBe(true);
  rerender({ watchlists: reloaded });
  expect(result.current.pinnedKeys).toEqual(["beta", "alpha"]);

  await act(async () => {
    inFlight.resolve(problem(500, "internal_error", "Down"));
    expect(await pendingWrite).toBe(false);
  });
  expect(result.current.pending).toBe(false);
  expect(result.current.pinnedKeys).toEqual(["reloaded"]);
  expect(result.current.error).toBeNull();
});

it("lets the Library alert dismiss a pin error even when unavailable hides all pin buttons", async () => {
  serve(
    Response.json(library()),
    problem(404, "not_available", "Watchlists are unavailable here."),
  );
  render(<ReportLibrary />);
  const pin = await screen.findByRole("button", { name: "Pin Alpha Foods" });
  fireEvent.click(pin);

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Pinned issuers are unavailable here.");
  expect(screen.queryByRole("button", { name: /^Pin / })).toBeNull();

  fireEvent.click(within(alert).getByRole("button", { name: "Dismiss" }));
  expect(screen.queryByRole("alert")).toBeNull();
});

it.each([
  [500, "internal_error", undefined, "Pinned issuers could not be saved; previous order restored."],
  [503, "service_busy", "Busy", "Pinned issuers could not be saved; previous order restored."],
  [401, "unauthorized", undefined, "Sign in to save pinned issuers."],
  [
    404,
    "not_available",
    "Watchlists are unavailable here.",
    "Pinned issuers are unavailable here.",
  ],
] as const)(
  "replaces leaked Coverage or generic watchlist messages on HTTP %i (%s)",
  async (status, code, message, expected) => {
    serve(Response.json(message ? { error: code, message } : { error: code }, { status }));
    const { result } = openPins([list("L1", ["alpha"], 1)]);
    await act(async () => {
      expect(await result.current.pin("beta")).toBe(false);
    });
    expect(result.current.error).toBe(expected);
    expect(result.current.error).not.toContain("Coverage");
  },
);
